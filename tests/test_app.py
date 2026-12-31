"""Tests on a fake /sys (no NAS, no root needed): python -m unittest discover tests"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="bcm-test-"))
B = TMP / "sys" / "block" / "bcache0" / "bcache"
B.mkdir(parents=True)
ENV = {"BCM_SYS_ROOT": str(TMP / "sys"), "BCM_DATA": str(TMP / "data"), "BCM_HOST_PROC": str(TMP / "none"),
       "BCM_USER": "admin", "BCM_PASSWORD": "test-password-123", "BCM_DEMO": "0", "BCM_READ_ONLY": "0"}
os.environ.update(ENV)
sys.path.insert(0, str(REPO))
import app  # noqa: E402

DEV = "bcache0"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def put(wp=10, running=1, dirty="600.0M"):
    for k, v in {"cache_mode": "writethrough [writeback] writearound none", "state": "dirty", "dirty_data": dirty,
                 "writeback_percent": wp, "writeback_running": running}.items():
        (B / k).write_text(f"{v}\n")


def sysfs():
    return app.to_int(app.rd(B / "writeback_percent")), app.to_int(app.rd(B / "writeback_running"))


def restart():
    """A new process: everything in memory is lost, /data and /sys stay."""
    for d in (app.JOBS, app.PAUSE_RESTORE, app.LAST_FLUSH, app.PREV_IN, app.SCHED_RETRY, app.SAVED, app.EVENTS):
        d.clear()
    app._state_written, app.STOPPING = None, False
    app.load_state()


def step(now=None):
    """One turn of monitor_loop."""
    now = now or time.time()
    with app.LOCK:
        d = app.read_device(DEV)
        job = app.JOBS.get(DEV)
        if job and job["status"] == "running":
            if d["dirty_bytes"] <= app.DONE_BYTES:
                app._settle(DEV, job)
                job.update(status="done", ended=now)
                app.LAST_FLUSH[DEV] = now
        else:
            app.schedule_tick(DEV, app.recover(DEV, d, now), now)
        app.save_state()


def origin():
    job = app.JOBS.get(DEV)
    return job["origin"] if job and job["status"] == "running" else None


class Base(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "data", ignore_errors=True)
        self.clock(12, 0)
        app.SCHED.cfg = {**app.Schedule.DEFAULT, "auto_threshold": False,
                         "days": [{"on": True, "start": "21:00", "end": "06:00"} for _ in range(7)]}
        restart()
        put()

    def clock(self, h, m, day=5):  # 5 January 2026 is a Monday
        app.SCHED.now = lambda: datetime(2026, 1, day, h, m)

    def cfg(self, **kw):
        app.SCHED.cfg.update(kw)

    def pause(self, wp=20):
        """Bring the device to a pause, starting from writeback_percent = wp."""
        put(wp=wp)
        step()
        (B / "dirty_data").write_text("1.0M\n")
        step()
        self.assertEqual(sysfs(), (0, 0))


class Stop(Base):
    def test_stop_while_paused(self):
        self.cfg(enabled=True, day_mode="interval")
        self.pause(wp=20)
        app.release()
        self.assertEqual(sysfs(), (20, 1))

    def test_stop_during_manual_flush(self):
        put(wp=20)
        app.start_flush(DEV)
        self.assertEqual(sysfs(), (0, 1))
        app.release()
        self.assertEqual(sysfs(), (20, 1))

    def test_stop_leaves_an_untouched_device_alone(self):
        put(wp=0, running=0)  # paused by hand, not by us
        step()
        app.release()
        self.assertEqual(sysfs(), (0, 0))

    def test_quick_restart_resumes_the_pause_without_flush(self):
        self.cfg(enabled=True, day_mode="interval")
        self.pause(wp=20)
        last = app.LAST_FLUSH[DEV]
        (B / "dirty_data").write_text("900.0M\n")
        app.release()
        restart()
        step()
        self.assertEqual((sysfs(), origin()), ((0, 0), None))
        self.assertEqual(app.PAUSE_RESTORE[DEV], 20)
        self.assertEqual(app.LAST_FLUSH[DEV], last)  # the hourly flush is not postponed
        step(last + 3601)
        self.assertEqual(origin(), "interval")

    def test_late_restart_flushes_first(self):
        self.cfg(enabled=True, day_mode="interval")
        self.pause()
        app.release()
        (B / "dirty_data").write_text("900.0M\n")
        restart()
        step(time.time() + 3600)
        self.assertEqual(origin(), "interval_start")

    def test_restart_above_the_threshold_flushes(self):
        self.cfg(enabled=True, day_mode="interval", max_dirty_gb=5)
        self.pause()
        app.release()
        (B / "dirty_data").write_text("6.0G\n")
        restart()
        step()
        self.assertEqual(sysfs(), (0, 1))

    def test_window_opened_during_the_restart(self):
        self.cfg(enabled=True, day_mode="interval")
        self.clock(20, 59)
        self.pause()
        (B / "dirty_data").write_text("900.0M\n")
        app.release()
        self.clock(21, 0)
        restart()
        step()
        self.assertEqual(origin(), "schedule_start")  # the night still starts from an empty cache

    def test_sigterm_end_to_end(self):
        """Real process, real signal: writeback must be back to normal when it exits."""
        self.cfg(enabled=True, day_mode="interval")
        app.write_json(app.SCHED_FILE, app.SCHED.cfg)
        put(wp=20, dirty="1.0M")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        code = ("import app, signal, threading, time\n"
                "def stop():\n"
                "    for _ in range(300):\n"
                "        time.sleep(0.1)\n"
                "        if app.PAUSE_RESTORE: break\n"
                "    print('PAUSED', app.rd(app.bdir('bcache0') / 'writeback_running'), flush=True)\n"
                "    signal.raise_signal(signal.SIGTERM)\n"
                "app.SAMPLE_SECONDS = 0.2\n"
                "threading.Thread(target=stop, daemon=True).start()\n"
                "app.main()\n")
        p = subprocess.run([sys.executable, "-c", code], cwd=REPO, env={**os.environ, "BCM_PORT": str(port)},
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("PAUSED 0", p.stdout)
        self.assertEqual(sysfs(), (20, 1))


class Crash(Base):
    """Killed without notice (kill -9, power): release() did not run."""

    def test_during_manual_flush(self):
        put(wp=20)
        app.start_flush(DEV)
        restart()
        step()
        self.assertEqual(sysfs(), (20, 1))

    def test_paused_then_quiet_hours_off(self):
        self.cfg(enabled=True, day_mode="interval")
        self.pause(wp=20)
        self.cfg(enabled=False)
        restart()
        step()
        self.assertEqual((origin(), app.JOBS[DEV]["restore"]), ("schedule_off", 20))

    def test_paused_keeps_the_chosen_value(self):
        self.cfg(enabled=True, day_mode="interval")
        self.pause(wp=20)
        app.set_writeback(DEV, 25)
        restart()
        step()
        self.assertEqual((sysfs(), app.PAUSE_RESTORE[DEV]), ((0, 0), 25))

    def test_nas_reboot_ignores_the_old_state(self):
        put(wp=20)
        app.start_flush(DEV)
        put(wp=10, running=1)  # UGOS defaults are back
        restart()
        step()
        self.assertEqual((sysfs(), origin()), ((10, 1), None))

    def test_damaged_state_file(self):
        for bad in ("{broken", "[]", '{"bcache0": 3}', '{"bcache0": {"restore": "x", "last_flush": "y"}}'):
            app.write_json(app.STATE_FILE, {})
            app.STATE_FILE.write_text(bad)
            restart()
            step()
            self.assertEqual(sysfs(), (10, 1))


class QuietHours(Base):
    def test_window(self):
        self.cfg(enabled=True)
        for h, m, inside in ((20, 59, False), (21, 0, True), (23, 59, True), (5, 59, True), (6, 0, False)):
            self.clock(h, m)
            self.assertEqual(app.SCHED.in_window(), inside, (h, m))

    def test_window_belongs_to_the_day_it_starts(self):
        self.cfg(enabled=True, same=False)
        app.SCHED.cfg["days"][0]["on"] = False  # no window on Monday evening
        self.clock(5, 0, day=5)
        self.assertTrue(app.SCHED.in_window())   # Monday 05:00: Sunday's window
        self.clock(22, 0, day=5)
        self.assertFalse(app.SCHED.in_window())
        self.clock(5, 0, day=6)
        self.assertFalse(app.SCHED.in_window())

    def test_full_night(self):
        self.cfg(enabled=True, max_dirty_gb=5)
        step()
        self.assertEqual((sysfs(), origin()), ((10, 1), None))
        self.clock(21, 0)
        step()
        self.assertEqual(origin(), "schedule_start")
        (B / "dirty_data").write_text("1.0M\n")
        step()
        self.assertEqual(sysfs(), (0, 0))
        (B / "dirty_data").write_text("5.0G\n")
        step()
        self.assertEqual((sysfs(), origin()), ((0, 1), "safety"))
        (B / "dirty_data").write_text("1.0M\n")
        step()
        self.assertEqual(sysfs(), (0, 0))
        self.clock(6, 0)
        step()
        self.assertEqual(origin(), "schedule_end")
        step()
        self.assertEqual(sysfs(), (10, 1))

    def test_automatic_threshold(self):
        for gib, gb in ((400, 50), (128, 16), (1, 1)):
            self.assertEqual(app.recommended_gb(gib * 1024**3), gb)


class Web(Base):
    def test_negative_content_length(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with socket.create_connection(srv.server_address, timeout=5) as s:
                s.sendall(b"POST /api/login HTTP/1.1\r\nHost: x\r\nX-BCM: 1\r\nContent-Length: -1\r\n\r\n")
                self.assertIn(b" 400 ", s.recv(100))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_damaged_credentials_lock_the_door(self):
        for bad in ("", "{broken", "[]", '{"salt": "", "hash": "", "iter": 1}'):
            app.write_json(app.CRED_FILE, {})
            app.CRED_FILE.write_text(bad)
            auth = app.Auth()
            self.assertEqual(auth.source, "damaged")
            self.assertFalse(auth.verify("admin", ENV["BCM_PASSWORD"]))

    def test_stored_password(self):
        auth = app.Auth()
        self.assertTrue(auth.verify("admin", ENV["BCM_PASSWORD"]))
        auth.change(ENV["BCM_PASSWORD"], "another-password-1")
        again = app.Auth()
        self.assertEqual(again.source, "file")
        self.assertTrue(again.verify("admin", "another-password-1"))
        self.assertFalse(again.verify("admin", ENV["BCM_PASSWORD"]))


class Messages(unittest.TestCase):
    def test_every_message_has_both_languages(self):
        for key, pair in app.MSG.items():
            self.assertEqual(len(pair), 2, key)


if __name__ == "__main__":
    unittest.main()
