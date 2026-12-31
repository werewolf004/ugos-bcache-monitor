"""Tests on a fake /sys (no NAS, no root needed): python -m unittest discover tests"""
import base64
import email
import email.policy
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import socketserver
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
RAID = {}  # what the tests want the cache RAID to be
real_cache_raid = app.cache_raid
app.cache_raid = lambda name: {**real_cache_raid(name), **RAID}


def link(target, path):
    """Symlink, or a junction on Windows (no special right needed)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(path))
    else:
        path.symlink_to(target, target_is_directory=True)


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
    app.PROTECTED.clear()
    app.ACTIVITY.clear()
    app.RAID_LAST.clear()
    for d in (app.JOBS, app.PAUSE_RESTORE, app.LAST_FLUSH, app.PREV_IN, app.SCHED_RETRY, app.SAVED, app.EVENTS):
        d.clear()
    app._state_written, app.STOPPING = None, False
    app.NOTIFY = app.Notify()
    app.load_state()
    app.load_events()


def step(now=None):
    """One turn of monitor_loop."""
    now = now or time.time()
    with app.LOCK:
        d = app.read_device(DEV)
        d["raid"] = {**d["raid"], **RAID}
        app.watch_raid(DEV, d)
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
        RAID.clear()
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


class CacheRaid(Base):
    """A cache SSD is missing: no pause, cache kept empty, then everything back once repaired."""

    def fail(self):
        RAID.update(state="degraded", md="md2", level="raid1", disks=2, missing=1)

    def repair(self):
        RAID.update(state="ok", missing=0)

    def failed_during_pause(self):
        self.cfg(enabled=True, day_mode="interval")
        self.pause(wp=20)
        (B / "dirty_data").write_text("900.0M\n")
        self.fail()
        step()
        self.assertEqual((sysfs(), origin()), ((0, 1), "degraded"))
        (B / "dirty_data").write_text("1.0M\n")
        step()
        self.assertEqual((sysfs(), app.JOBS[DEV]["then"]), ((0, 1), "protect"))

    def test_failure_then_repair(self):
        self.failed_during_pause()
        (B / "dirty_data").write_text("60.0G\n")
        step()
        self.assertEqual((sysfs(), origin()), ((0, 1), None))  # stays protected, never paused
        self.assertEqual(app.SCHED.status("en")["paused"], {})
        self.assertEqual(app.SCHED.status("en")["protected"], {DEV: 20})
        self.repair()
        step()
        self.assertEqual(sysfs(), (20, 1))
        step()
        self.assertEqual(origin(), "interval_start")  # the schedule applies again
        self.assertEqual([e[2] for e in app.EVENTS if "raid" in e[2]], ["ev_raid_bad", "ev_raid_ok"])

    def test_unreadable_state_keeps_the_protection(self):
        self.failed_during_pause()
        RAID.update(state="unknown")
        step()
        self.assertEqual(sysfs(), (0, 1))
        self.assertIn(DEV, app.PROTECTED)

    def test_quiet_hours_off_during_the_failure(self):
        self.failed_during_pause()
        self.cfg(enabled=False)
        step()
        self.assertEqual((sysfs(), app.PAUSE_RESTORE), ((20, 1), {}))

    def test_nothing_is_changed_when_quiet_hours_are_off(self):
        self.fail()
        step()
        self.assertEqual((sysfs(), origin()), ((10, 1), None))

    def test_stop_and_restart_during_the_failure(self):
        self.failed_during_pause()
        app.release()
        self.assertEqual(sysfs(), (20, 1))
        restart()
        step()
        self.assertEqual((sysfs(), origin()), ((0, 1), "degraded"))
        self.assertEqual(app.JOBS[DEV]["restore"], 20)

    def test_crash_during_the_failure(self):
        self.failed_during_pause()
        restart()
        step()
        step()
        self.assertEqual((sysfs(), app.JOBS[DEV]["restore"]), ((0, 1), 20))

    def test_value_changed_during_the_failure(self):
        self.failed_during_pause()
        self.assertEqual(app.set_writeback(DEV, 25), "raid")
        self.repair()
        step()
        self.assertEqual(sysfs(), (25, 1))


class Log(Base):
    def test_survives_a_restart(self):
        self.cfg(enabled=True, day_mode="interval")
        self.pause()
        before = app.SCHED.status("fr")["events"]
        self.assertTrue(before)
        restart()
        self.assertEqual(app.SCHED.status("fr")["events"], before)

    def test_damaged_entries_are_dropped(self):
        good = [1.0, DEV, "ev_resumed", {}]
        app.write_json(app.EVENTS_FILE, [good, 3, [1], [1, DEV, "ev_unknown", {}], [1, DEV, "ev_stop", {}],
                                         ["x", DEV, "ev_resumed", {}], [1, DEV, "ev_stop", {"wp": {"$k": "nope"}}]])
        restart()
        self.assertEqual(list(app.EVENTS), [good])
        for bad in ("{broken", "{}", "3"):
            app.EVENTS_FILE.write_text(bad)
            restart()
            self.assertEqual(list(app.EVENTS), [])


class Notifications(Base):
    @classmethod
    def setUpClass(cls):
        cls.got, cls.code = [], 200

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                cls.got.append((self.path, dict(self.headers), body.decode()))
                self.send_response(cls.code)
                if cls.code == 302:
                    self.send_header("Location", "/elsewhere")
                self.end_headers()

            def log_message(self, *args):
                pass
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        super().setUp()
        type(self).code = 200
        self.got.clear()

    def flush_queue(self):
        while not app.NOTIFY.queue.empty():
            app.NOTIFY.send(*app.NOTIFY.queue.get())

    MAIL = {"type": "email", "host": "127.0.0.1", "port": "25", "security": "none", "user": "me@example.com",
            "password": "pass word", "from": "", "to": "a@example.com; b@example.com"}

    def smtp(self, **kw):
        """Small SMTP server for one test. Returns what it receives and its port."""
        got = {"auth": [], "rcpt": [], "data": ""}

        class Smtp(socketserver.StreamRequestHandler):
            def handle(self):
                say = lambda s: self.wfile.write(s.encode() + b"\r\n")
                say("220 test")
                for raw in self.rfile:
                    line = raw.decode(errors="replace").strip()
                    cmd = line[:4].upper()
                    if cmd == "EHLO":
                        say("250-test\r\n250 AUTH PLAIN")
                    elif cmd == "AUTH":
                        got["auth"].append(base64.b64decode(line.split()[2]).decode().split("\0")[1:])
                        say(kw.get("auth", "235 ok"))
                    elif cmd == "RCPT":
                        got["rcpt"].append(line)
                        say(kw.get("rcpt", "250 ok"))
                    elif cmd == "DATA":
                        say("354 go")
                        for part in self.rfile:
                            if part == b".\r\n":
                                break
                            got["data"] += part.decode()
                        say("250 ok")
                    elif cmd == "QUIT":
                        return say("221 bye")
                    else:
                        say("250 ok")
        srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Smtp)
        srv.handle_error = lambda *_: None  # the client hangs up on purpose in some tests
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return got, str(srv.server_address[1])

    def test_email(self):
        got, port = self.smtp()
        app.NOTIFY.update({**self.MAIL, "port": port}, "fr")
        app.log_event(DEV, "ev_raid_bad", md="md2", n=2, ok=1)
        self.flush_queue()
        self.assertIsNone(app.NOTIFY.last["error"])
        self.assertEqual(got["auth"], [["me@example.com", "pass word"]])
        self.assertEqual(len(got["rcpt"]), 2)
        msg = email.message_from_string(got["data"], policy=email.policy.default)
        self.assertEqual((msg["From"], msg["To"]), ("me@example.com", "a@example.com, b@example.com"))
        self.assertIn("dégradé (md2 : 1 sur 2)", msg.get_content())

    def test_email_without_sign_in(self):
        got, port = self.smtp()
        app.NOTIFY.update({**self.MAIL, "port": port, "user": "", "from": "nas@example.com"}, "en")
        app.NOTIFY.test()
        self.assertEqual((got["auth"], app.NOTIFY.cfg["password"]), ([], ""))

    def test_email_errors(self):
        for kw, change, text in (({"auth": "535 no"}, {}, "password refused"), ({"rcpt": "550 no"}, {}, "recipient"),
                                 ({}, {"security": "starttls"}, "does not offer"), ({}, {"security": "ssl"}, "encryption")):
            got, port = self.smtp(**kw)
            app.NOTIFY.update({**self.MAIL, "port": port, **change}, "en")
            with self.assertRaises(app.AppError):
                app.NOTIFY.test()
            self.assertIn(text, app.NOTIFY.last["error"])
            self.assertNotIn("pass word", json.dumps(app.NOTIFY.status()))
            self.assertEqual(got["data"], "")
            if change:
                self.assertEqual(got["auth"], [])  # the password never leaves without the encryption asked for

    def test_email_settings(self):
        for change, key in (({"host": "bad host"}, "nt_bad_host"), ({"host": "a\r\nb"}, "nt_bad_host"),
                            ({"port": "0"}, "nt_bad_port"), ({"port": "70000"}, "nt_bad_port"),
                            ({"port": "x"}, "nt_bad_port"), ({"security": "x"}, "bad_request"),
                            ({"port": 25}, "bad_request"), ({"password": ""}, "nt_need_password"),
                            ({"password": "mot de passé"}, "nt_bad_login"), ({"user": "bob"}, "nt_bad_from"),
                            ({"to": ""}, "nt_bad_to"), ({"to": "a@x.com\r\nBcc: b"}, "nt_bad_to")):
            with self.assertRaises(app.AppError) as e:
                app.NOTIFY.update({**self.MAIL, **change}, "en")
            self.assertEqual(e.exception.ref()["$k"], key, change)

    def test_the_saved_password_stays_with_its_server(self):
        save = lambda **kw: app.NOTIFY.update({**self.MAIL, "security": "starttls", "password": "", **kw}, "en")
        save(password="secret")
        save(to="c@example.com")
        restart()
        self.assertEqual(app.NOTIFY.cfg["password"], "secret")
        save(security="ssl", port="465")
        self.assertEqual(app.NOTIFY.cfg["password"], "secret")
        for change in ({"host": "other.example"}, {"user": "you@example.com"}, {"security": "none"}):
            with self.assertRaises(app.AppError):
                save(**change)

    def test_webhook(self):
        app.NOTIFY.update({"type": "webhook", "url": self.url + "/api/webhook/abc"}, "en")
        app.log_event(DEV, "ev_raid_ok", md="md2")
        self.flush_queue()
        msg = json.loads(self.got[0][2])
        self.assertEqual((msg["device"], msg["event"], msg["level"]), (DEV, "raid_ok", "info"))

    def test_discord_message(self):
        cfg = {"type": "discord", "url": "https://discord.com/api/webhooks/123/abc-DEF_1", "token": "", "lang": "en"}
        app.Notify.check(cfg)
        req = app.NOTIFY.request(cfg, DEV, "ev_raid_bad", "@everyone text", 0)
        self.assertEqual(json.loads(req.data)["allowed_mentions"], {"parse": []})

    def test_only_what_needs_attention(self):
        app.NOTIFY.update({"type": "webhook", "url": self.url}, "en")
        self.cfg(enabled=True, day_mode="interval", max_dirty_gb=5)
        self.pause()
        self.assertTrue(app.NOTIFY.queue.empty())       # normal flush and pause: nothing
        for _ in range(3):
            (B / "dirty_data").write_text("6.0G\n")
            step()
            (B / "dirty_data").write_text("1.0M\n")
            step()
        self.flush_queue()
        self.assertEqual([json.loads(g[2])["event"] for g in self.got], ["safety"])  # once an hour at most

    def test_the_same_failure_is_not_announced_at_every_start(self):
        app.NOTIFY.update({"type": "webhook", "url": self.url}, "en")
        RAID.update(state="degraded", md="md2", level="raid1", disks=2, missing=1)
        step()
        self.assertEqual(app.NOTIFY.queue.qsize(), 1)
        restart()
        step()
        self.assertEqual(app.NOTIFY.queue.qsize(), 0)
        RAID.update(state="ok", missing=0)
        restart()
        step()
        self.assertEqual(app.NOTIFY.queue.get()[1], "ev_raid_ok")

    def test_errors_and_retries(self):
        app.NOTIFY.update({"type": "webhook", "url": self.url + "/secret-id"}, "en")
        app.NOTIFY.RETRIES = (0, 0, 0)
        type(self).code = 500
        threading.Thread(target=app.NOTIFY.loop, daemon=True).start()
        app.log_event(DEV, "ev_raid_ok", md="md2")
        end = time.time() + 10
        while len(self.got) < 3 and time.time() < end:
            time.sleep(0.05)
        time.sleep(0.2)
        self.assertEqual(len(self.got), 3)
        self.assertEqual(app.NOTIFY.last["error"], "HTTP 500")
        with self.assertRaises(app.AppError):
            app.NOTIFY.test()

    def test_redirects_are_not_followed(self):
        app.NOTIFY.update({"type": "webhook", "url": self.url + "/a"}, "en")
        type(self).code = 302
        self.assertEqual(app.NOTIFY.send(DEV, "test", "nt_test", {}, 0), "HTTP 302")
        self.assertEqual(len(self.got), 1)

    def test_dead_server_is_reported_without_the_address(self):
        app.NOTIFY.update({"type": "webhook", "url": "http://127.0.0.1:1/secret-id"}, "en")
        err = app.NOTIFY.send(DEV, "test", "nt_test", {}, 0)
        self.assertTrue(err)
        self.assertNotIn("secret-id", err + json.dumps(app.NOTIFY.status()))

    def test_addresses(self):
        for kind, url, ok in (("discord", "https://discord.com/api/webhooks/1/a", True), ("discord", "https://x/y", False),
                              ("webhook", "ftp://x/y", False), ("webhook", "file:///etc/passwd", False),
                              ("webhook", "http://x/a\r\nb", False), ("webhook", "http://x:99999/", False),
                              ("discord", "https://example.com/api/webhooks/1/a", False),
                              ("discord", "https://discord.com.evil.org/api/webhooks/1/a", False),
                              ("sms", "https://x/", False), ("webhook", 3, False)):
            try:
                app.NOTIFY.update({"type": kind, "url": url}, "en")
                self.assertTrue(ok, url)
            except app.AppError:
                self.assertFalse(ok, url)

    def test_empty_fields_keep_the_saved_ones(self):
        app.NOTIFY.update({"type": "webhook", "url": self.url + "/t"}, "en")
        app.NOTIFY.update({"type": "webhook", "url": ""}, "en")
        self.assertEqual(app.NOTIFY.cfg["url"], self.url + "/t")
        app.NOTIFY.update({"type": "webhook", "url": "https://other.example/t"}, "en")
        restart()
        self.assertEqual(app.NOTIFY.cfg["url"], "https://other.example/t")

    def test_damaged_settings(self):
        for bad in ("{broken", "[]", '{"type": "webhook", "url": 3}', '{"type": "email"}'):
            app.NOTIFY_FILE.write_text(bad) if app.NOTIFY_FILE.parent.exists() else app.write_json(app.NOTIFY_FILE, [])
            self.assertEqual(app.Notify().cfg["type"], "off")


class Topology(unittest.TestCase):
    """The layout of a UGREEN NAS: partitions -> md -> LVM -> bcache, metadata of the volume on the SSDs."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="bcm-topo-"))
        dev, block = cls.root / "devices", cls.root / "block"

        def disk(name, rotational, part):
            d = dev / name
            (d / "queue").mkdir(parents=True)
            (d / "queue" / "rotational").write_text(f"{rotational}\n")
            (d / part).mkdir()
            (d / part / "partition").write_text("2\n")
            return d / part

        def virtual(name, below, **md):
            d = dev / name
            d.mkdir(parents=True)
            for b in below:
                link(b, d / "slaves" / b.name)
            if md:
                (d / "md").mkdir()
                for k, v in md.items():
                    (d / "md" / k).write_text(f"{v}\n")
            return d
        hdds = [disk(f"sd{x}", 1, f"sd{x}2") for x in "abcde"]
        ssds = [disk(f"nvme{i}n1", 0, f"nvme{i}n1p2") for i in (0, 1)]
        md1 = virtual("md1", hdds, level="raid5", raid_disks=5, degraded=0, sync_action="idle")
        cls.md2 = virtual("md2", ssds, level="raid1", raid_disks=2, degraded=0, sync_action="idle")
        dm0, dm1, dm2 = virtual("dm-0", [cls.md2]), virtual("dm-1", [cls.md2]), virtual("dm-2", [md1])
        dm3 = virtual("dm-3", [dm0, dm2])
        (dm3 / "bcache").mkdir()
        (dm1 / "bcache").mkdir()
        cset = dev / "cset"
        cset.mkdir()
        link(dm1 / "bcache", cset / "cache0")
        link(cset, dm3 / "bcache" / "cache")
        link(dm3 / "bcache", block / "bcache0" / "bcache")
        cls.dev, cls.old, app.SYS_ROOT = dev, app.SYS_ROOT, cls.root

    @classmethod
    def tearDownClass(cls):
        app.SYS_ROOT = cls.old
        shutil.rmtree(cls.root, ignore_errors=True)

    def setUp(self):
        RAID.clear()
        app.ACTIVITY.clear()

    def md(self, **kw):
        for k, v in kw.items():
            (self.md2 / "md" / k).write_text(f"{v}\n")

    def test_raid_health(self):
        base = {"level": "raid1", "raid_disks": 2, "degraded": 0, "sync_action": "idle"}
        for change, state, rebuild in (({}, "ok", False), ({"degraded": 1}, "degraded", False),
                                       ({"degraded": 1, "sync_action": "recover"}, "degraded", True),
                                       ({"sync_action": "check"}, "ok", False), ({"raid_disks": 1}, "none", False),
                                       ({"level": "raid0"}, "none", False), ({"degraded": ""}, "unknown", False)):
            self.md(**{**base, **change})
            r = app.cache_raid(DEV)
            self.assertEqual((r["state"], r["md"], r["rebuild"]), (state, "md2", rebuild), change)
        self.md(**base)

    def stat(self, name, reads, writes, flushes):
        f = [0] * 17
        f[0], f[4], f[15] = reads, writes, flushes
        (self.dev / name / "stat").write_text(" ".join(map(str, f)) + "\n")

    def test_activity_counts_only_the_hard_drives(self):
        for t, k in ((1000, 0), (1030, 1)):
            for x in "abcde":
                self.stat(f"sd{x}", 100 + 5 * k, 200 + 50 * k, 7 * k)
            for i in (0, 1):
                self.stat(f"nvme{i}n1", 10**6 * k, 10**6 * k, 0)
            self.stat("dm-3", 3 * k, 12 * k, k)
            app.sample_activity(DEV, t)
        a = app.activity(DEV)
        self.assertEqual([d["name"] for d in a["disks"]], ["sda", "sdb", "sdc", "sdd", "sde"])
        self.assertEqual((a["writes"], a["reads"], a["flushes"], a["seconds"]), (100, 10, 14, 30))
        self.assertEqual(a["volume"], {"reads": 6, "writes": 24, "flushes": 2})

    def test_activity_survives_odd_counters(self):
        for x in "abcde":
            self.stat(f"sd{x}", 100, 200, 0)
        app.sample_activity(DEV, 1000)
        self.assertIsNone(app.activity(DEV))            # one sample is not enough
        for x in "abcde":
            self.stat(f"sd{x}", 0, 0, 0)                # counters went back to 0
        app.sample_activity(DEV, 1005)
        self.assertIsNone(app.activity(DEV))
        app.sample_activity(DEV, 900)                   # clock set back
        self.assertEqual(len(app.ACTIVITY[DEV]), 1)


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

    def test_health_follows_the_monitoring(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}/api/health"
        try:
            app.LAST_TURN = time.monotonic()
            self.assertEqual(urllib.request.urlopen(url, timeout=5).status, 200)
            app.LAST_TURN -= 61
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(url, timeout=5)
            self.assertEqual(e.exception.code, 503)
            e.exception.close()
        finally:
            app.LAST_TURN = time.monotonic()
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
