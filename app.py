#!/usr/bin/env python3
"""bcache monitor - a small web UI to watch and flush the SSD cache (bcache) of a UGREEN NAS (UGOS Pro).

No dependencies: Python standard library only. User interface in English and French.

Environment variables:
  BCM_PORT                       HTTP port (8090)
  BCM_SYS_ROOT                   sysfs root (/sys)
  BCM_READ_ONLY=1                disable every action (flush, settings, quiet hours)
  BCM_USER / BCM_PASSWORD        INITIAL user / password. Once the password is changed in the UI,
                                 /data/credentials.json (hashed) takes precedence.
                                 Without both, a password is generated and printed in the logs.
  BCM_DATA                       persistent data folder (/data)
  BCM_DEFAULT_WRITEBACK_PERCENT  value restored when the current one is already 0 (10)
  BCM_FLUSH_DONE                 a flush is considered finished below this dirty_data size (16M: new writes
                                 keep arriving, the cache is almost never exactly empty)
  BCM_HOST_PROC                  host /proc entry used with "pid: host" (/proc/1)
  BCM_DEMO=1                     simulate two bcache devices (to try it without a NAS)
  BCM_DEMO_DEGRADED=1            with BCM_DEMO: simulate a failed cache SSD

Quiet hours (set in the UI, stored in /data/schedule.json): during the window, writeback from the SSD to
the hard drives is paused (writeback_running=0) after a fast flush, so the drives stop seeking every few
seconds; immediate flush if dirty data reaches a safety threshold; flush then back to normal at the end.

If the RAID of the cache SSDs is degraded, dirty data has no second copy any more: quiet hours are suspended
and the cache is kept as empty as possible until the RAID is healthy again.

When the container stops, writeback goes back to normal, because nobody watches the safety threshold any more.
Notifications (optional, set in the UI, stored in /data/notify.json): email, Discord or any webhook (Home
Assistant), for the few events that need attention.

/data/state.json remembers what was changed, so the next start can pick up where it left off.
"""
import base64
import collections
import hashlib
import hmac
import json
import os
import queue
import random
import re
import secrets
import signal
import smtplib
import socket
import ssl
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "1.5.0"
UNITS = {"": 1, "k": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4, "P": 1024**5}


def parse_size(s):
    """Convert a bcache size ('12.3G', '512', '4.0k') to bytes."""
    m = re.match(r"^\s*(-?[\d.]+)\s*([kKMGTP]?)", s or "")
    if not m:
        return None
    unit = "k" if m.group(2) == "K" else m.group(2)
    return int(float(m.group(1)) * UNITS[unit])


def hprint(n):
    """Inverse of parse_size, in bcache format."""
    for u in ("P", "T", "G", "M", "k"):
        if n >= UNITS[u]:
            return f"{n / UNITS[u]:.1f}{u}"
    return str(int(n))


PORT = int(os.environ.get("BCM_PORT", "8090"))
DEMO = os.environ.get("BCM_DEMO", "0") == "1"
READ_ONLY = os.environ.get("BCM_READ_ONLY", "0") == "1"
USER = os.environ.get("BCM_USER", "admin")
PASSWORD = os.environ.get("BCM_PASSWORD", "")
DEFAULT_WP = int(os.environ.get("BCM_DEFAULT_WRITEBACK_PERCENT", "10"))
MAX_WP = 40  # the kernel clamps writeback_percent to bch_cutoff_writeback (40 by default)
DONE_BYTES = parse_size(os.environ.get("BCM_FLUSH_DONE", "16M")) or 0
SAMPLE_SECONDS = 5
HISTORY_POINTS = 360  # 30 min at 5 s
STATIC = Path(__file__).resolve().parent / "static"
STATIC_FILES = {"/i18n.js": "application/javascript; charset=utf-8"}
STATS = ["stats_five_minute", "stats_hour", "stats_day", "stats_total"]
STAT_KEYS = ["cache_hits", "cache_misses", "cache_hit_ratio", "cache_bypass_hits", "cache_bypass_misses"]
DEV_RE = re.compile(r"^bcache\d+$")

SYS_ROOT = Path(os.environ.get("BCM_SYS_ROOT", "/sys"))


# ---------------------------------------------------------------- messages (fr / en)
MSG = {
    "read_only": ("Mode lecture seule (BCM_READ_ONLY=1).", "Read-only mode (BCM_READ_ONLY=1)."),
    "write_failed": ("Écriture impossible dans {attr} ({err}). Le conteneur doit être lancé en mode privilégié.",
                     "Cannot write {attr} ({err}). The container must run in privileged mode."),
    "flush_running": ("Un vidage est déjà en cours sur ce volume.", "A flush is already running on this device."),
    "no_flush": ("Aucun vidage en cours sur ce volume.", "No flush is running on this device."),
    "wp_range": ("writeback_percent doit être un entier entre 1 et {max} (limite du noyau).",
                 "writeback_percent must be an integer between 1 and {max} (kernel limit)."),
    "cancel_first": ("Annulez d'abord le vidage en cours.", "Cancel the running flush first."),
    "too_many_fails": ("Trop d'échecs de connexion, réessayez dans 5 minutes.",
                       "Too many failed sign-ins, try again in 5 minutes."),
    "session_expired": ("Session expirée, reconnectez-vous.", "Session expired, please sign in again."),
    "bad_login": ("Identifiant ou mot de passe incorrect.", "Wrong username or password."),
    "csrf": ("En-tête X-BCM manquant.", "Missing X-BCM header."),
    "bad_json": ("JSON invalide.", "Invalid JSON."),
    "bad_request": ("Requête invalide.", "Invalid request."),
    "not_found": ("Introuvable.", "Not found."),
    "unknown_device": ("Volume bcache inconnu.", "Unknown bcache device."),
    "auth_disabled": ("Authentification désactivée (mode démo sans mot de passe).",
                      "Authentication is disabled (demo mode without a password)."),
    "wrong_current": ("Mot de passe actuel incorrect.", "Current password is wrong."),
    "pw_too_short": ("Le nouveau mot de passe doit faire au moins {n} caractères.",
                     "The new password must be at least {n} characters long."),
    "pw_same": ("Le nouveau mot de passe doit être différent de l'actuel.",
                "The new password must differ from the current one."),
    "data_not_writable": ("Impossible d'écrire dans /data : ajoutez le volume /data au conteneur.",
                          "Cannot write to /data: add the /data volume to the container."),
    "pw_changed": ("Mot de passe modifié. Les autres sessions ont été déconnectées.",
                   "Password changed. Other sessions have been signed out."),
    "bad_time": ("Heure invalide : format HH:MM attendu.", "Invalid time: HH:MM expected."),
    "bad_threshold": ("Le seuil de sécurité doit être un entier entre 1 et 10000 Go.",
                      "The safety threshold must be an integer between 1 and 10000 GB."),
    "same_times": ("L'heure de début et l'heure de fin doivent être différentes.",
                   "Start and end times must be different."),
    "same_times_day": ("{day} : l'heure de début et l'heure de fin doivent être différentes.",
                       "{day}: start and end times must be different."),
    "thr_gb": ("{gb} Go", "{gb} GB"),
    "day_normal": ("", ""),
    "day_interval": (", journée : vidage toutes les {h} h", ", daytime: flush every {h} h"),
    "bad_interval": ("L'intervalle doit être un nombre entier d'heures entre 1 et 24.",
                     "The interval must be a whole number of hours between 1 and 24."),
    "orig_interval": ("Vidage périodique", "Periodic flush"),
    "orig_interval_start": ("Pause de journée", "Daytime pause"),
    "ev_done_interval": ("Cache vidé en {s} s ; recopie en pause, prochain vidage dans {h} h.",
                         "Cache flushed in {s} s; writeback paused, next flush in {h} h."),
    "thr_auto": ("auto (12,5 % du cache)", "auto (12.5% of the cache)"),
    "day0": ("Lundi", "Monday"), "day1": ("Mardi", "Tuesday"), "day2": ("Mercredi", "Wednesday"),
    "day3": ("Jeudi", "Thursday"), "day4": ("Vendredi", "Friday"), "day5": ("Samedi", "Saturday"),
    "day6": ("Dimanche", "Sunday"),
    "sched_ro": ("Mode lecture seule (BCM_READ_ONLY=1) : la plage silencieuse est indisponible.",
                 "Read-only mode (BCM_READ_ONLY=1): quiet hours are unavailable."),
    "sched_on": ("Plage silencieuse activée : {start} → {end}{day}.", "Quiet hours enabled: {start} → {end}{day}."),
    "sched_on_week": ("Plage silencieuse activée, horaires par jour{day}.", "Quiet hours enabled, per-day times{day}."),
    "sched_off": ("Plage silencieuse désactivée.", "Quiet hours disabled."),
    "flush_started": ("Vidage lancé sur {dev} (restauration à {wp} % à la fin).",
                      "Flush started on {dev} (writeback_percent back to {wp}% when done)."),
    "flush_started_pause": ("Vidage lancé sur {dev} (puis pause : plage silencieuse).",
                            "Flush started on {dev} (then paused: quiet hours)."),
    "cancel_pause": ("Vidage annulé, recopie en pause (plage silencieuse).",
                     "Flush cancelled, writeback paused (quiet hours)."),
    "cancel_restore": ("Vidage annulé, writeback_percent remis à {wp}.",
                       "Flush cancelled, writeback_percent back to {wp}."),
    "wp_set": ("writeback_percent réglé à {v} sur {dev}.", "writeback_percent set to {v} on {dev}."),
    "wp_later": ("writeback_percent {v} sera appliqué à la fin de la pause (plage silencieuse).",
                 "writeback_percent {v} will be applied when the pause ends (quiet hours)."),
    "flush_started_protect": ("Vidage lancé sur {dev}. Un SSD du cache manque : le cache sera ensuite gardé vide.",
                              "Flush started on {dev}. A cache SSD is missing: the cache will then be kept empty."),
    "cancel_protect": ("Un SSD du cache manque : les données continuent d'être recopiées sur les disques.",
                       "A cache SSD is missing: data keeps being copied to the drives."),
    "wp_later_raid": ("writeback_percent {v} sera appliqué quand le RAID des SSD du cache sera réparé.",
                      "writeback_percent {v} will be applied once the RAID of the cache SSDs is repaired."),
    # quiet hours log
    "orig_degraded": ("SSD du cache en panne", "Cache SSD failure"),
    "ev_raid_bad": ("RAID des SSD du cache dégradé ({md} : {ok} sur {n}) : les données en attente n'ont plus de copie.",
                    "RAID of the cache SSDs degraded ({md}: {ok} of {n}): dirty data has no second copy."),
    "ev_raid_ok": ("RAID des SSD du cache réparé ({md}).", "RAID of the cache SSDs repaired ({md})."),
    "ev_done_protect": ("Cache vidé en {s} s ; il est gardé vide tant qu'un SSD manque.",
                        "Cache flushed in {s} s; it is kept empty while an SSD is missing."),
    "orig_manual": ("Vidage manuel", "Manual flush"),
    "orig_schedule_start": ("Début de la plage silencieuse", "Quiet hours start"),
    "orig_schedule_end": ("Fin de la plage silencieuse", "Quiet hours end"),
    "orig_safety": ("Seuil de sécurité atteint", "Safety threshold reached"),
    "orig_schedule_off": ("Plage silencieuse désactivée", "Quiet hours disabled"),
    "ev_flush_start": ("{origin} : vidage lancé ({size} en attente).", "{origin}: flush started ({size} dirty)."),
    "ev_done_pause": ("Cache vidé en {s} s ; recopie en pause jusqu'à {end}.",
                      "Cache flushed in {s} s; writeback paused until {end}."),
    "ev_done_normal": ("Cache vidé en {s} s ; fonctionnement normal (writeback_percent {wp} %).",
                       "Cache flushed in {s} s; back to normal (writeback_percent {wp}%)."),
    "ev_flush_error": ("Le vidage a échoué : {err}", "The flush failed: {err}"),
    "ev_flush_long": ("Le vidage dure depuis plus de {h} h et n'est pas terminé ({size} en attente).",
                      "The flush has been running for more than {h} h and is not finished ({size} dirty)."),
    # notifications
    "nt_saved": ("Notifications enregistrées.", "Notifications saved."),
    "nt_off": ("Notifications désactivées.", "Notifications disabled."),
    "nt_not_set": ("Enregistrez d'abord vos réglages.", "Save your settings first."),
    "nt_bad_url": ("Adresse invalide : elle doit commencer par http:// ou https://.",
                   "Invalid address: it must start with http:// or https://."),
    "nt_bad_host": ("Serveur SMTP invalide (exemple : smtp.exemple.com).", "Invalid SMTP server (example: smtp.example.com)."),
    "nt_bad_port": ("Port invalide (1 à 65535).", "Invalid port (1 to 65535)."),
    "nt_bad_from": ("Adresse de l'expéditeur invalide.", "Invalid sender address."),
    "nt_bad_to": ("Adresse du destinataire invalide.", "Invalid recipient address."),
    "nt_bad_login": ("Utilisateur ou mot de passe invalide : les accents ne sont pas acceptés.",
                     "Invalid user name or password: accented characters are not accepted."),
    "nt_need_password": ("Saisissez le mot de passe de ce compte.", "Enter the password of this account."),
    "nt_err_auth": ("utilisateur ou mot de passe refusé par le serveur", "user name or password refused by the server"),
    "nt_err_to": ("destinataire refusé par le serveur", "recipient refused by the server"),
    "nt_err_from": ("expéditeur refusé par le serveur", "sender refused by the server"),
    "nt_err_support": ("le serveur ne propose pas ce chiffrement ou cette connexion",
                       "the server does not offer this encryption or sign-in"),
    "nt_err_cert": ("certificat du serveur refusé ({why})", "server certificate rejected ({why})"),
    "nt_err_tls": ("échec du chiffrement : vérifiez le port et le type (SSL/TLS ou STARTTLS)",
                   "encryption failed: check the port and the type (SSL/TLS or STARTTLS)"),
    "nt_err_closed": ("connexion coupée par le serveur : vérifiez le port et le chiffrement",
                      "connection closed by the server: check the port and the encryption"),
    "nt_err_timeout": ("le serveur ne répond pas : vérifiez l'adresse, le port et le chiffrement",
                       "no answer from the server: check the address, the port and the encryption"),
    "nt_err_dns": ("serveur introuvable : vérifiez son nom", "server not found: check its name"),
    "nt_err_refused": ("connexion refusée : vérifiez l'adresse et le port", "connection refused: check the address and the port"),
    "nt_bad_discord": ("Adresse Discord invalide : elle doit commencer par https://discord.com/api/webhooks/.",
                       "Invalid Discord address: it must start with https://discord.com/api/webhooks/."),
    "nt_test": ("Test réussi : les notifications fonctionnent.", "Test: notifications are working."),
    "nt_sent": ("Notification de test envoyée.", "Test notification sent."),
    "nt_failed": ("Envoi impossible : {err}", "Could not send: {err}"),
    "ev_sched_err": ("Plage silencieuse : action impossible ({err}). Nouvel essai dans 5 min.",
                     "Quiet hours: action failed ({err}). Retrying in 5 min."),
    "ev_recovered": ("Vidage interrompu par un arrêt du conteneur : writeback_percent remis à {wp} %.",
                     "Flush interrupted by a container stop: writeback_percent back to {wp}%."),
    "ev_resumed": ("Conteneur redémarré : la pause reprend, sans vidage.",
                   "Container restarted: the pause resumes, without a flush."),
    "ev_stop": ("Arrêt du conteneur : recopie remise en fonctionnement normal (writeback_percent {wp} %).",
                "Container stopping: writeback back to normal (writeback_percent {wp}%)."),
    "ev_sched_on": ("Plage silencieuse activée ({start} → {end}, seuil {gb}{day}).",
                    "Quiet hours enabled ({start} → {end}, threshold {gb}{day})."),
    "ev_sched_off": ("Plage silencieuse désactivée ({start} → {end}, seuil {gb}{day}).",
                     "Quiet hours disabled ({start} → {end}, threshold {gb}{day})."),
    "ev_sched_on_week": ("Plage silencieuse activée (horaires par jour, seuil {gb}{day}).",
                         "Quiet hours enabled (per-day times, threshold {gb}{day})."),
    "ev_sched_off_week": ("Plage silencieuse désactivée (horaires par jour, seuil {gb}{day}).",
                          "Quiet hours disabled (per-day times, threshold {gb}{day})."),
}


def tr(lang, key, kw=None):
    """Translate a message. Values given as {"$k": key, "$kw": {...}} are translated too (nested messages)."""
    fr, en = MSG[key]
    args = {}
    for k, v in (kw or {}).items():
        args[k] = tr(lang, v["$k"], v.get("$kw")) if isinstance(v, dict) and "$k" in v else v
    return (fr if lang == "fr" else en).format(**args)


class AppError(Exception):
    """Error shown to the user: a message key, its parameters and an HTTP status."""

    def __init__(self, key, status=409, **kw):
        super().__init__(MSG[key][1].format(**kw))
        self.key, self.kw, self.status = key, kw, status

    def ref(self):
        return {"$k": self.key, "$kw": self.kw}


def rd(p):
    try:
        return p.read_text().strip()
    except OSError:
        return None


def to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def bracket(v):
    """'writethrough [writeback] writearound none' -> 'writeback'."""
    if not v:
        return v
    m = re.search(r"\[([\w-]+)\]", v)
    return m.group(1) if m else v


def bdir(name):
    return SYS_ROOT / "block" / name / "bcache"


def list_devices():
    base = SYS_ROOT / "block"
    if not base.is_dir():
        return []
    names = [p.name for p in base.iterdir() if DEV_RE.match(p.name) and (p / "bcache").is_dir()]
    return sorted(names, key=lambda n: int(n[6:]))


def block_size(d):
    s = rd(d / "size")
    return int(s) * 512 if s and s.isdigit() else None


# ---------------------------------------------------------------- drives behind a volume
REDUNDANT = ("raid1", "raid10", "raid5", "raid4", "raid6")


def topology(d):
    """Walk down from a block device (LVM -> md -> partitions). Returns its md arrays and its physical disks,
    as {name: sysfs folder}."""
    mds, disks, todo, seen = {}, {}, [d], set()
    while todo:
        d = todo.pop()
        try:
            d = d.resolve()
            if (d / "partition").exists():
                d = d.parent
            if d.name in seen:
                continue
            seen.add(d.name)
            below = list((d / "slaves").iterdir()) if (d / "slaves").is_dir() else []
        except OSError:
            continue
        if (d / "md").is_dir():
            mds[d.name] = d
        if below:
            todo += below
        elif not (d / "md").is_dir():
            disks[d.name] = d
    return mds, disks


def cache_raid(name):
    """Health of the RAID that holds the SSD cache. state: "ok" (every copy is there), "degraded" (an SSD is
    missing, or its replacement is still being rebuilt), "none" (a single copy by design) or "unknown"."""
    if DEMO and SIM:
        return SIM.raid(name)
    res = {"state": "unknown", "md": None, "level": None, "disks": None, "missing": None, "rebuild": False}
    try:
        cache = (bdir(name) / "cache" / "cache0").resolve(strict=True).parent
    except OSError:
        return res
    mds, disks = topology(cache)
    if not mds:
        return {**res, "state": "none"} if disks else res
    found = []
    for n, d in mds.items():
        level, total, missing = rd(d / "md" / "level"), to_int(rd(d / "md" / "raid_disks")), to_int(rd(d / "md" / "degraded"))
        if not level or total is None:
            state = "unknown"
        elif level not in REDUNDANT or total < 2:
            state = "none"
        else:
            state = "unknown" if missing is None else "degraded" if missing > 0 else "ok"
        found.append({"state": state, "md": n, "level": level, "disks": total, "missing": missing,
                      "rebuild": rd(d / "md" / "sync_action") == "recover"})
    return min(found, key=lambda f: ("degraded", "none", "unknown", "ok").index(f["state"]))


def io_counters(name):
    """Requests completed since boot, as (reads, writes, flushes): {disk: ...} for the hard drives behind the
    volume, and the same for the volume itself (what goes through bcache)."""
    if DEMO and SIM:
        return SIM.counters(name)

    def stat(d):
        f = (rd(d / "stat") or "").split()
        return (int(f[0]), int(f[4]), int(f[15]) if len(f) > 15 else 0) if len(f) > 4 else None
    try:
        backing = bdir(name).resolve(strict=True).parent
    except OSError:
        return {}, None
    if backing.name == name:
        return {}, None
    hdds = {n: stat(d) for n, d in topology(backing)[1].items() if rd(d / "queue" / "rotational") == "1"}
    return {n: c for n, c in sorted(hdds.items()) if c}, stat(backing)


ACTIVITY = {}  # device -> samples (time, hard drive counters, volume counters) of the last minute


def sample_activity(name, now):
    q = ACTIVITY.setdefault(name, collections.deque())
    if q and not 0 <= now - q[-1][0] < 60:  # clock change, or a gap (NAS asleep): start again
        q.clear()
    q.append((now, *io_counters(name)))
    while now - q[0][0] > 60 + SAMPLE_SECONDS / 2:
        q.popleft()


def activity(name):
    """Hard drive activity, in requests per minute, averaged over the last minute. None if unknown."""
    q = list(ACTIVITY.get(name) or ())
    if len(q) < 2:
        return None
    (t0, d0, v0), (t1, d1, v1) = q[0], q[-1]

    def rate(a, b):
        if not a or not b or any(y < x for x, y in zip(a, b)):
            return None
        return dict(zip(("reads", "writes", "flushes"), (round((y - x) * 60 / (t1 - t0), 1) for x, y in zip(a, b))))
    disks = [{"name": n, **x} for n in d1 if (x := rate(d0.get(n), d1[n]))]
    if t1 <= t0 or not disks:
        return None
    avg = {k: round(sum(x[k] for x in disks) / len(disks), 1) for k in ("reads", "writes", "flushes")}
    return {**avg, "disks": disks, "volume": rate(v0, v1), "seconds": round(t1 - t0)}


def device_info(name):
    b = bdir(name)
    info = {"name": name, "size": block_size(SYS_ROOT / "block" / name),
            "backing": None, "backing_size": None, "cache_dev": None, "cache_size": None,
            "cache_available_percent": None}
    try:
        backing = b.resolve().parent
        if backing.name != name:
            info["backing"], info["backing_size"] = backing.name, block_size(backing)
        cache = b / "cache"
        if cache.exists():
            cs = cache.resolve()
            info["cache_available_percent"] = to_int(rd(cs / "cache_available_percent"))
            c0 = cs / "cache0"
            if c0.exists():
                cd = c0.resolve().parent
                info["cache_dev"], info["cache_size"] = cd.name, block_size(cd)
    except OSError:
        pass
    if DEMO and SIM:
        info.update(SIM.meta[name])
    return info


def read_device(name):
    b = bdir(name)
    d = device_info(name)
    mode_raw = rd(b / "cache_mode")
    dirty_raw = rd(b / "dirty_data")
    d.update(
        state=rd(b / "state"),
        cache_mode=bracket(mode_raw),
        dirty_raw=dirty_raw,
        dirty_bytes=parse_size(dirty_raw),
        writeback_percent=to_int(rd(b / "writeback_percent")),
        writeback_rate=rd(b / "writeback_rate"),
        writeback_running=rd(b / "writeback_running"),
        sequential_cutoff=rd(b / "sequential_cutoff"),
        label=rd(b / "label"),
    )
    stats = {}
    for s in STATS:
        sd = b / s
        row = {k: to_int(rd(sd / k)) for k in STAT_KEYS}
        row["bypassed"] = rd(sd / "bypassed")
        stats[s] = row
    d["stats"] = stats
    d["raid"] = cache_raid(name)
    return d


# ---------------------------------------------------------------- host system state
# With "pid: host", /proc/1 is the host's init: its mounts and files are readable from there.
HOST_PROC = Path(os.environ.get("BCM_HOST_PROC", "/proc/1"))
NOATIME_UNIT = "volume1-noatime.service"


def atime_mode(opts):
    for o in ("noatime", "strictatime", "relatime"):
        if o in opts:
            return o
    return "relatime"  # kernel default


def host_system():
    if DEMO and SIM:
        return SIM.system()
    res = {"visible": False, "mounts": [], "noatime_service": None, "md_bitmaps": [], "error": None}
    for tb in sorted((SYS_ROOT / "block").glob("md*/md/bitmap/time_base")):
        res["md_bitmaps"].append({"md": tb.parts[-4], "time_base": rd(tb)})
    try:
        lines = (HOST_PROC / "mounts").read_text().splitlines()
    except OSError as e:
        res["error"] = e.strerror
        return res
    for line in lines:
        f = line.split()
        if len(f) >= 4 and re.match(r"^/dev/bcache\d+$", f[0]):
            opts = f[3].split(",")
            res["mounts"].append({"device": f[0][5:], "mountpoint": f[1].replace("\\040", " "),
                                  "fstype": f[2], "atime": atime_mode(opts), "options": f[3]})
    res["visible"] = bool(res["mounts"])
    if res["visible"]:
        etc = HOST_PROC / "root" / "etc" / "systemd" / "system"
        try:
            res["noatime_service"] = {
                "installed": (etc / NOATIME_UNIT).is_file(),
                # absolute symlink: test the link itself, not its target (which is not in our namespace)
                "enabled": (etc / "multi-user.target.wants" / NOATIME_UNIT).is_symlink(),
            }
        except OSError:
            pass
    return res


def write_json(path, obj, durable=False):
    """Atomic write. durable=True also waits for the disk: kept for rare writes, because bcache passes every
    sync on to the hard drives."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj))
        if durable:
            f.flush()
            os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def write_attr(name, attr, value):
    if READ_ONLY:
        raise AppError("read_only")
    try:
        (bdir(name) / attr).write_text(f"{value}\n")
    except OSError as e:
        raise AppError("write_failed", attr=attr, err=e.strerror) from e


# ---------------------------------------------------------------- flush and quiet hours
LOCK = threading.Lock()
JOBS = {}
HISTORY = {}
PAUSE_RESTORE = {}  # device paused by quiet hours -> writeback_percent to restore at the end
EVENTS = collections.deque(maxlen=100)
EVENTS_LOCK = threading.Lock()
LONG_FLUSH = 2 * 3600  # a flush takes minutes: beyond that, something keeps it from ending
SCHED_RETRY = {}  # device -> time of the last failure (wait 5 min before retrying)
LAST_FLUSH = {}   # device -> end of the last flush (daytime "interval" mode counts from there)
PREV_IN = {}      # device -> were we in the quiet hours window at the previous tick
PROTECTED = set() # devices kept flushed because a cache SSD is missing (value to restore: PAUSE_RESTORE)
RAID_LAST = {}    # device -> last known state of the RAID of its cache
SAVED = {}        # state left by the previous run, per device, until recover() has dealt with it
RESUME_SECONDS = 900  # restarted within this time: the pause resumes without a flush
_state_written = None


def load_state():
    """State of the previous run. A missing or damaged file only means there is nothing to recover."""
    try:
        raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        for name, v in raw.items():
            wp, last = to_int(v.get("restore")), v.get("last_flush")
            if DEV_RE.match(name):
                if v.get("raid") in ("ok", "degraded", "none"):  # do not announce the same failure at every start
                    RAID_LAST[name] = v["raid"]
                SAVED[name] = {"restore": wp if wp and 1 <= wp <= MAX_WP else None,
                               "last_flush": float(last) if last else None,
                               "stopped": float(v.get("stopped") or 0), "in_window": v.get("in_window") is True}
    except (OSError, ValueError, TypeError, AttributeError):
        pass


def save_state(extra=None):
    """Call with LOCK. Remembers what must be put back, so that a restart does not lose it. extra: devices
    about to be changed, or being released by a stop."""
    global _state_written
    state = {k: dict(v) for k, v in SAVED.items()}  # not recovered yet: keep
    for name, t in LAST_FLUSH.items():
        state.setdefault(name, {})["last_flush"] = t
    for name, raid in RAID_LAST.items():
        state.setdefault(name, {})["raid"] = raid
    for name, job in JOBS.items():
        if job["status"] in ("running", "error"):
            state.setdefault(name, {})["restore"] = job["restore"]
    for name, wp in PAUSE_RESTORE.items():
        state.setdefault(name, {})["restore"] = wp
    for name, v in (extra or {}).items():
        state.setdefault(name, {}).update(v)
    if state == _state_written:
        return
    try:
        write_json(STATE_FILE, state)
        _state_written = state
    except OSError:
        pass  # without /data, the state only lives in memory


def log_event(name, key, **kw):
    """Add an event to the log (kept in /data) and send the notification it may deserve. Does not wait."""
    with EVENTS_LOCK:
        EVENTS.append([time.time(), name, key, kw])
        try:
            write_json(EVENTS_FILE, list(EVENTS))
        except OSError:
            pass  # without /data, the log only lives in memory
    NOTIFY.event(name, key, kw)
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {name}: {tr('en', key, kw)}", flush=True)


def load_events():
    """Log of the previous runs. Each entry must be displayable: a wrong one would break every page."""
    try:
        raw = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for e in raw if isinstance(raw, list) else []:
        try:
            t, name, key, kw = e
            tr("fr", key, kw), tr("en", key, kw)
            EVENTS.append([float(t), str(name), key, kw])
        except Exception:  # noqa: BLE001 - damaged, or written by another version
            continue


def degraded(name, d=None):
    """Is an SSD of the cache missing? If the state cannot be read any more, the last known one counts."""
    state = (d["raid"] if d else cache_raid(name))["state"]
    return (RAID_LAST.get(name) if state == "unknown" else state) == "degraded"


def after_flush(name, d=None):
    """What comes once the cache is empty: "pause", "normal", or "protect" (cache kept empty)."""
    if SCHED.cfg["enabled"] and degraded(name, d):
        return "protect"
    return "pause" if SCHED.wants_pause() else "normal"


def watch_raid(name, d):
    """Log the changes of health of the cache RAID."""
    raid = d["raid"]
    before, state = RAID_LAST.get(name), raid["state"]
    if state == "unknown":
        return
    RAID_LAST[name] = state
    if state == "degraded" and before != "degraded":
        log_event(name, "ev_raid_bad", md=raid["md"], n=raid["disks"], ok=raid["disks"] - raid["missing"])
    elif state == "ok" and before == "degraded":
        log_event(name, "ev_raid_ok", md=raid["md"])


def _start_flush(name, origin):
    """Call with LOCK. A flush also restarts writeback if quiet hours had stopped it."""
    job = JOBS.get(name)
    if job and job["status"] == "running":
        raise AppError("flush_running")
    d = read_device(name)
    wp = d["writeback_percent"]
    left = (SAVED.get(name) or {}).get("restore")
    restore = wp if wp and wp > 0 else PAUSE_RESTORE.get(name) or left or DEFAULT_WP
    save_state({name: {"restore": restore}})  # before touching /sys: a crash right after can still be undone
    write_attr(name, "writeback_percent", 0)
    if d["writeback_running"] == "0":
        write_attr(name, "writeback_running", 1)
    PAUSE_RESTORE.pop(name, None)
    PROTECTED.discard(name)
    SAVED.pop(name, None)
    JOBS[name] = {"status": "running", "started": time.time(), "ended": None, "origin": origin,
                  "start_bytes": d["dirty_bytes"] or 0, "last_bytes": d["dirty_bytes"] or 0,
                  "restore": restore, "error": None, "then": None}
    if origin != "manual":
        log_event(name, "ev_flush_start", origin={"$k": "orig_" + origin}, size=hprint(d["dirty_bytes"] or 0))
    return restore


def _settle(name, job):
    """End (or cancellation) of a flush, with LOCK: pause during quiet hours, otherwise back to normal.
    While paused, writeback_percent stays at 0: bcache then drains within seconds the batch of keys it
    already holds in memory (at 10 % it would trickle them for tens of minutes - the seeking noise)."""
    then = after_flush(name)
    if then == "protect":  # writeback_percent stays at 0 and writeback runs: new data leaves the SSD at once
        PAUSE_RESTORE[name] = job["restore"]
        PROTECTED.add(name)
    elif then == "pause":
        write_attr(name, "writeback_running", 0)
        PAUSE_RESTORE[name] = job["restore"]
    else:
        write_attr(name, "writeback_percent", job["restore"])
    job["then"] = then


def start_flush(name, origin="manual"):
    with LOCK:
        return _start_flush(name, origin)


def cancel_flush(name):
    with LOCK:
        job = JOBS.get(name)
        if not job or job["status"] != "running":
            raise AppError("no_flush")
        _settle(name, job)
        job.update(status="cancelled", ended=time.time())
        LAST_FLUSH[name] = job["ended"]
        save_state()
        return dict(job)


def set_writeback(name, value):
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= MAX_WP:
        raise AppError("wp_range", max=MAX_WP)
    with LOCK:
        job = JOBS.get(name)
        if job and job["status"] == "running":
            raise AppError("cancel_first")
        if name in PAUSE_RESTORE:  # paused: applied at the end of quiet hours
            PAUSE_RESTORE[name] = value
            save_state()
            return "raid" if name in PROTECTED else "later"
        write_attr(name, "writeback_percent", value)
        return "now"


def recover(name, d, now):
    """First look at a device after a start, with LOCK: undo or resume what the previous run left behind.
    Returns the device state, read again if it was changed."""
    old = SAVED.get(name)
    if old is None or READ_ONLY or (JOBS.get(name) or {}).get("status") == "running":
        return d
    if now - SCHED_RETRY.get(name, 0) < 300:
        return d
    wp, paused = d["writeback_percent"], d["writeback_running"] == "0"
    dirty, restore = d["dirty_bytes"], old["restore"]
    try:
        if old["last_flush"]:
            LAST_FLUSH[name] = min(old["last_flush"], now)
        if paused:  # killed during a pause: schedule_tick decides what comes next
            if restore:
                PAUSE_RESTORE[name] = restore
        elif wp == 0 and restore:  # killed during a flush
            if after_flush(name, d) == "pause":
                PAUSE_RESTORE[name] = restore  # schedule_tick starts the flush again, then pauses
            else:
                write_attr(name, "writeback_percent", restore)
                log_event(name, "ev_recovered", wp=restore)
        elif (wp and 0 <= now - old["stopped"] < RESUME_SECONDS and after_flush(name, d) == "pause"
              and dirty is not None and dirty < SCHED.threshold_gb(d) * UNITS["G"]):
            # clean stop during a pause, a moment ago (update, restart): no need to wake the drives with a flush
            PAUSE_RESTORE[name] = wp
            save_state({name: {"restore": wp}})
            write_attr(name, "writeback_running", 0)
            write_attr(name, "writeback_percent", 0)
            PREV_IN[name] = old["in_window"]  # the window opened meanwhile: schedule_tick does its opening flush
            log_event(name, "ev_resumed")
        SAVED.pop(name, None)
        save_state()
    except AppError as e:
        SCHED_RETRY[name] = now
        log_event(name, "ev_sched_err", err=e.ref())
    return read_device(name)


def release():
    """The container stops: put writeback back to normal on every device we had paused or were flushing.
    Otherwise it would stay paused with nobody watching the safety threshold."""
    global STOPPING
    with LOCK:
        STOPPING = True
        todo = {n: (j["restore"], False) for n, j in JOBS.items() if j["status"] in ("running", "error")}
        todo.update({n: (wp, n not in PROTECTED) for n, wp in PAUSE_RESTORE.items()})
        left, inw = {}, SCHED.in_window()
        for name, (wp, was_paused) in todo.items():
            try:
                write_attr(name, "writeback_percent", wp)
                write_attr(name, "writeback_running", 1)
                log_event(name, "ev_stop", wp=wp)
                if was_paused:
                    left[name] = {"stopped": time.time(), "in_window": inw}
            except AppError as e:
                print(f"{name}: {e}", flush=True)
        save_state(left)


STOPPING = False


def schedule_tick(name, d, now):
    """Quiet hours, called every 5 s with LOCK. The state is read back from /sys every time, so after a
    restart of the container (or of the NAS) the schedule puts itself back in the right state.
    Night (window): paused, flush only at the safety threshold. Day: normal operation, or, in "interval"
    mode, paused too with a flush every interval_h hours. Entering the window always starts from an empty
    cache."""
    job = JOBS.get(name)
    if job and job["status"] == "running":
        return
    if now - SCHED_RETRY.get(name, 0) < 300:
        return
    paused = d["writeback_running"] == "0"
    dirty = d["dirty_bytes"]
    cfg = SCHED.cfg
    inw = SCHED.in_window()
    entering = inw and PREV_IN.get(name) is False
    PREV_IN[name] = inw
    try:
        if name in PROTECTED:
            if not cfg["enabled"] or not degraded(name, d):  # repaired: the next turn applies the schedule again
                write_attr(name, "writeback_percent", PAUSE_RESTORE.get(name, DEFAULT_WP))
                PROTECTED.discard(name)
                PAUSE_RESTORE.pop(name, None)
        elif cfg["enabled"] and degraded(name, d):
            _start_flush(name, "degraded")
        elif not cfg["enabled"]:
            if paused and name in PAUSE_RESTORE:
                _start_flush(name, "schedule_off")
        elif SCHED.wants_pause():
            if paused and name not in PAUSE_RESTORE:  # pause found again after a container restart
                wp = d["writeback_percent"]
                PAUSE_RESTORE[name] = wp if wp and wp > 0 else DEFAULT_WP
            LAST_FLUSH.setdefault(name, now)
            if not paused:
                _start_flush(name, "schedule_start" if inw else "interval_start")
            elif dirty is not None and dirty >= SCHED.threshold_gb(d) * UNITS["G"]:
                _start_flush(name, "safety")
            elif entering:  # night starts: flush what the day left, so the night starts at 0
                if dirty is not None and dirty > DONE_BYTES:
                    _start_flush(name, "schedule_start")
            elif not inw and now - LAST_FLUSH[name] >= cfg["interval_h"] * 3600:
                if dirty is not None and dirty > DONE_BYTES:
                    _start_flush(name, "interval")
                else:
                    LAST_FLUSH[name] = now  # nothing to write: just restart the count
        elif paused:
            _start_flush(name, "schedule_end")
    except AppError as e:
        SCHED_RETRY[name] = now
        log_event(name, "ev_sched_err", err=e.ref())


LAST_TURN = time.monotonic()  # end of the last turn of monitor_loop


def monitor_ok():
    """Is the monitoring alive? Without it, nothing watches the safety threshold."""
    return time.monotonic() - LAST_TURN < 60


def monitor_loop():
    global LAST_TURN
    while True:
        now = time.time()
        try:
            names = list_devices()
        except OSError as e:
            print(f"cannot list the devices: {e!r}", flush=True)
            names = []
        for name in names:
            try:
                d = read_device(name)
            except Exception:  # noqa: BLE001 - keep monitoring whatever happens
                continue
            hist = HISTORY.setdefault(name, [])
            tot = d["stats"]["stats_total"]
            try:
                sample_activity(name, now)
                hdd = activity(name) or {}
            except Exception as e:  # noqa: BLE001 - only a display, must not stop the monitoring
                hdd = {}
                print(f"{name}: cannot read the drive activity: {e!r}", flush=True)
            hist.append([int(now), d["dirty_bytes"], tot["cache_hits"], tot["cache_misses"],
                         hdd.get("writes"), hdd.get("reads")])
            del hist[:-HISTORY_POINTS]
            with LOCK:
                if STOPPING:
                    return
                watch_raid(name, d)
                job = JOBS.get(name)
                if job and job["status"] == "running":
                    job["last_bytes"] = d["dirty_bytes"]
                    done = d["state"] == "clean" or (d["dirty_bytes"] is not None and d["dirty_bytes"] <= DONE_BYTES)
                    if done:
                        try:
                            _settle(name, job)
                            job.update(status="done", ended=now)
                            LAST_FLUSH[name] = now
                            if job["origin"] != "manual" or job["then"] != "normal":
                                dur = int(now - job["started"])
                                if job["then"] == "protect":
                                    log_event(name, "ev_done_protect", s=dur)
                                elif job["then"] == "pause" and SCHED.in_window():
                                    log_event(name, "ev_done_pause", s=dur, end=SCHED.current_end() or "?")
                                elif job["then"] == "pause":
                                    log_event(name, "ev_done_interval", s=dur, h=SCHED.cfg["interval_h"])
                                else:
                                    log_event(name, "ev_done_normal", s=dur, wp=job["restore"])
                        except AppError as e:
                            job.update(status="error", ended=now, error=e.ref())
                            SCHED_RETRY[name] = now
                            log_event(name, "ev_flush_error", err=e.ref())
                        save_state()
                    elif now - job["started"] > LONG_FLUSH and not job.get("long"):
                        job["long"] = True
                        log_event(name, "ev_flush_long", h=LONG_FLUSH // 3600, size=hprint(d["dirty_bytes"] or 0))
                    continue
                try:
                    schedule_tick(name, recover(name, d, now), now)
                    save_state()
                except Exception as e:  # noqa: BLE001 - this thread watches the safety threshold: it must survive
                    print(f"{name}: unexpected error in quiet hours: {e!r}", flush=True)
        LAST_TURN = time.monotonic()
        time.sleep(SAMPLE_SECONDS)


# ---------------------------------------------------------------- simulation (BCM_DEMO=1)
class Simulator:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="bcm-demo-"))
        G = UNITS["G"]
        self.meta = {
            "bcache0": {"backing": "md0", "backing_size": 36 * 1000**4, "cache_dev": "nvme0n1p1",
                        "cache_size": 1000**4, "cache_available_percent": 71, "size": 36 * 1000**4},
            "bcache1": {"backing": "md1", "backing_size": 8 * 1000**4, "cache_dev": "nvme1n1p1",
                        "cache_size": 500 * 1000**3, "cache_available_percent": 88, "size": 8 * 1000**4},
        }
        self.dev = {"bcache0": {"dirty": 37.4 * G, "hits": 18_420_331, "misses": 2_903_117, "cap": 60 * G},
                    "bcache1": {"dirty": 0.0, "hits": 1_204_552, "misses": 611_090, "cap": 4 * G}}
        self.degraded = os.environ.get("BCM_DEMO_DEGRADED", "0") == "1"
        self.io = {n: {f"sd{x}": [90_000, 400_000, 9_000] for x in disks} for n, disks in
                   (("bcache0", "abcde"), ("bcache1", "fg"))}
        self.vol = {n: [70_000, 200_000, 9_000] for n in self.dev}
        for name in self.dev:
            b = self.root / "block" / name / "bcache"
            for s in STATS:
                (b / s).mkdir(parents=True)
            self.w(b, "cache_mode", "writethrough [writeback] writearound none")
            self.w(b, "writeback_percent", "10")
            self.w(b, "writeback_running", "1")
            self.w(b, "sequential_cutoff", "4.0M")
            self.w(b, "label", "")
            self.tick(name)
        threading.Thread(target=self.loop, daemon=True).start()

    @staticmethod
    def w(b, f, v):
        (b / f).write_text(f"{v}\n")

    def tick(self, name):
        b = self.root / "block" / name / "bcache"
        s = self.dev[name]
        wp = to_int(rd(b / "writeback_percent")) or 0
        running = rd(b / "writeback_running") != "0"
        if wp == 0 and running:
            s["dirty"] = max(0.0, s["dirty"] - random.uniform(300, 420) * UNITS["M"])
            rate = "380.0M"
        else:
            if name == "bcache0":
                s["dirty"] = min(s["cap"], s["dirty"] + random.uniform(0, 60) * UNITS["M"])
            rate = ("4.0k" if s["dirty"] else "0") if running else "0"
        # requests on the hard drives in 2 s: flush, trickle of small writes, or almost nothing while paused
        flush, trickle = wp == 0 and running and s["dirty"] > 0, running and s["dirty"] > 0
        for c in self.io[name].values():
            c[1] += random.randint(900, 1100) if flush else random.randint(6, 10) if trickle else random.random() < 0.12
            c[0] += random.randint(300, 400) if flush else random.randint(2, 4) if trickle else random.random() < 0.05
            c[2] += random.random() < 0.4
        self.vol[name][1] += 2000 if flush else 1 if trickle else 0
        s["hits"] += random.randint(900, 2400)
        s["misses"] += random.randint(60, 420)
        self.w(b, "dirty_data", hprint(s["dirty"]))
        self.w(b, "writeback_rate", rate)
        self.w(b, "state", "dirty" if s["dirty"] > 0 else "clean")
        tot = s["hits"] + s["misses"]
        for st, div, jitter in (("stats_five_minute", 4000, 6), ("stats_hour", 120, 3),
                                ("stats_day", 8, 1), ("stats_total", 1, 0)):
            h, m = s["hits"] // div, s["misses"] // div
            ratio = round(100 * s["hits"] / tot) + random.randint(-jitter, jitter) if tot else 0
            vals = {"cache_hits": h, "cache_misses": m, "cache_hit_ratio": max(0, min(100, ratio)),
                    "cache_bypass_hits": h // 40, "cache_bypass_misses": m // 9, "bypassed": hprint(h * 9000)}
            for k, v in vals.items():
                self.w(b / st, k, v)

    def raid(self, name):
        bad = self.degraded and name == "bcache0"
        return {"state": "degraded" if bad else "ok", "md": "md2" if name == "bcache0" else "md3", "level": "raid1",
                "disks": 2, "missing": int(bad), "rebuild": False}

    def counters(self, name):
        return {n: tuple(c) for n, c in self.io[name].items()}, tuple(self.vol[name])

    @staticmethod
    def system():
        return {"visible": True, "error": None,
                "mounts": [{"device": "bcache0", "mountpoint": "/volume1", "fstype": "btrfs", "atime": "noatime",
                            "options": "rw,noatime,ssd,discard=async,space_cache=v2,subvol=/"},
                           {"device": "bcache0", "mountpoint": "/home", "fstype": "btrfs", "atime": "relatime",
                            "options": "rw,relatime,ssd,discard=async,space_cache=v2,subvol=/@home"}],
                "noatime_service": {"installed": True, "enabled": True},
                "md_bitmaps": [{"md": "md1", "time_base": "5"}, {"md": "md2", "time_base": "5"}]}

    def loop(self):
        while True:
            time.sleep(2)
            for name in self.dev:
                self.tick(name)


SIM = None
if DEMO:
    SIM = Simulator()
    SYS_ROOT = SIM.root


# ---------------------------------------------------------------- authentication
DATA = Path(os.environ.get("BCM_DATA", str(SIM.root / "data") if DEMO else "/data"))
CRED_FILE = DATA / "credentials.json"
SESSIONS_FILE = DATA / "sessions.json"
STATE_FILE = DATA / "state.json"
EVENTS_FILE = DATA / "events.json"
NOTIFY_FILE = DATA / "notify.json"
PBKDF2_ITER = 240_000
MIN_PW_LEN = 10
MAX_FAILS, FAIL_WINDOW = 5, 300  # 5 failures within 5 min -> blocked for 5 min


def hash_pw(pw, salt=None, iters=PBKDF2_ITER):
    salt = salt or os.urandom(16)
    return {"salt": salt.hex(), "iter": iters,
            "hash": hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, iters).hex()}


SESSION_COOKIE = "bcm_session"
SESSION_TTL = 12 * 3600       # browser session (sliding expiry)
REMEMBER_TTL = 30 * 86400     # "Keep me signed in"


class Auth:
    """Password hashed with PBKDF2 in /data/credentials.json.
    Priority: file > BCM_PASSWORD (initial password) > password generated on first start.
    Sign-in through a web page + session cookie; HTTP Basic is still accepted for the API (Home Assistant)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.ok_cache = set()  # hashes of Authorization headers already verified
        self.fails = {}
        self.sessions = self._load_sessions()
        self.enabled = True
        self.source = None  # "file" | "env" | "generated"
        self.cred = None
        if CRED_FILE.is_file():
            self.cred, self.source = self._load_cred(), "file"
            if self.cred is None:
                # Never fall back to BCM_PASSWORD here: it may be the old one, or the example of the README.
                self.cred, self.source = hash_pw(secrets.token_urlsafe(32)), "damaged"
                print("=" * 64 + f"\nWARNING: {CRED_FILE} is damaged or unreadable: nobody can sign in.\n"
                      "Quiet hours keep working. Delete this file and restart the container to go back to\n"
                      "BCM_PASSWORD.\n" + "=" * 64, flush=True)
        elif PASSWORD:
            self.cred, self.source = hash_pw(PASSWORD), "env"
        elif DEMO:
            self.enabled = False
        else:
            pw = secrets.token_urlsafe(12)
            self.cred, self.source = hash_pw(pw), "generated"
            saved = self._save(self.cred)
            print("=" * 64 + f"\nFirst start: generated password for '{USER}': {pw}\n"
                  + ("It is stored (hashed) in /data. " if saved else "WARNING: /data is not writable, "
                     "it will change on every restart. ")
                  + "Change it in the UI (Security).\n" + "=" * 64, flush=True)
        self.user = self.cred.get("user", USER) if self.cred else USER

    @staticmethod
    def _load_cred():
        """Stored password, or None if the file is damaged."""
        try:
            c = json.loads(CRED_FILE.read_text())
            if (bytes.fromhex(c["salt"]) and len(bytes.fromhex(c["hash"])) == 32 and isinstance(c["iter"], int)
                    and c["iter"] > 0 and isinstance(c.get("user", ""), str)):
                return c
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def _save(self, cred):
        try:
            write_json(CRED_FILE, cred, durable=True)
            return True
        except OSError:
            return False

    def check_pw(self, pw):
        c = self.cred
        h = hash_pw(pw, bytes.fromhex(c["salt"]), c["iter"])["hash"]
        return hmac.compare_digest(h, c["hash"])

    def verify(self, user, pw):
        if not isinstance(user, str) or not isinstance(pw, str) or len(pw) > 1024:
            return False
        ok_user = hmac.compare_digest(user.encode(), self.user.encode())
        return self.check_pw(pw) and ok_user  # always compute the hash (constant time)

    # -- brute-force protection
    def blocked(self, ip):
        now = time.time()
        with self.lock:
            f = [t for t in self.fails.get(ip, []) if now - t < FAIL_WINDOW]
            self.fails[ip] = f
            return len(f) >= MAX_FAILS

    def record(self, ip, ok):
        with self.lock:
            if ok:
                self.fails.pop(ip, None)
            else:
                self.fails.setdefault(ip, []).append(time.time())

    # -- sessions (key = SHA-256 of the token; stored in /data so they survive a restart)
    @staticmethod
    def _sid(tok):
        return hashlib.sha256(tok.encode()).hexdigest()

    def _load_sessions(self):
        try:
            raw = json.loads(SESSIONS_FILE.read_text())
            now = time.time()
            return {k: {"exp": float(v["exp"]), "ttl": int(v["ttl"]), "saved": now}
                    for k, v in raw.items() if float(v["exp"]) > now}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}

    def _save_sessions(self):
        """Call with self.lock."""
        try:
            write_json(SESSIONS_FILE, {k: {"exp": v["exp"], "ttl": v["ttl"]} for k, v in self.sessions.items()})
        except OSError:
            pass  # without /data, sessions only live in memory

    def new_session(self, remember):
        tok, ttl, now = secrets.token_urlsafe(32), (REMEMBER_TTL if remember else SESSION_TTL), time.time()
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v["exp"] > now}
            self.sessions[self._sid(tok)] = {"exp": now + ttl, "ttl": ttl, "saved": now}
            self._save_sessions()
        return tok

    def session_ok(self, tok):
        if not tok or len(tok) > 200:
            return False
        sid = self._sid(tok)
        with self.lock:
            s = self.sessions.get(sid)
            if not s:
                return False
            now = time.time()
            if s["exp"] < now:
                del self.sessions[sid]
                self._save_sessions()
                return False
            s["exp"] = now + s["ttl"]  # sliding expiry, written to disk at most once an hour
            if now - s["saved"] > 3600:
                s["saved"] = now
                self._save_sessions()
            return True

    def end_session(self, tok):
        with self.lock:
            if self.sessions.pop(self._sid(tok or ""), None):
                self._save_sessions()

    # -- HTTP Basic (API)
    def check_basic(self, header, ip):
        key = hashlib.sha256(header.encode()).hexdigest()
        if key in self.ok_cache:
            return True
        if not header.startswith("Basic "):
            return False
        try:
            user, _, pw = base64.b64decode(header[6:]).decode().partition(":")
        except ValueError:
            return False
        ok = self.verify(user, pw)
        self.record(ip, ok)
        if ok:
            with self.lock:
                self.ok_cache.add(key)
        return ok

    def change(self, current, new, keep_token=None):
        if not self.enabled:
            raise AppError("auth_disabled")
        if not isinstance(current, str) or not isinstance(new, str):
            raise AppError("bad_request", 400)
        if not self.check_pw(current):
            raise AppError("wrong_current")
        if len(new) < MIN_PW_LEN:
            raise AppError("pw_too_short", n=MIN_PW_LEN)
        if new == current:
            raise AppError("pw_same")
        cred = hash_pw(new)
        cred["user"] = self.user
        if not self._save(cred):
            raise AppError("data_not_writable")
        with self.lock:
            self.cred, self.source = cred, "file"
            self.ok_cache.clear()
            # sign out every other session, keep the current user's one
            keep = self._sid(keep_token) if keep_token else None
            self.sessions = {k: v for k, v in self.sessions.items() if k == keep}
            self._save_sessions()


AUTH = Auth()


# ---------------------------------------------------------------- quiet hours
SCHED_FILE = DATA / "schedule.json"
SAFETY_RATIO = 0.125  # automatic safety threshold: 1/8 of the SSD cache (50 GB for a 400 GB cache)


def recommended_gb(cache_size):
    """Recommended safety threshold (GB) for a cache of cache_size bytes, or None if the size is unknown."""
    return max(1, round(cache_size * SAFETY_RATIO / UNITS["G"])) if cache_size else None


HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def load_tz():
    """Time zone for quiet hours. The alpine image has no time zone database: try Python's, then the
    host's (visible thanks to pid: host), otherwise the container's local time."""
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        return None, time.strftime("%Z") or "local"
    name = os.environ.get("TZ", "").lstrip(":")
    if name:
        try:
            return ZoneInfo(name), name
        except Exception:  # noqa: BLE001
            pass
    cands = [(HOST_PROC / "root/usr/share/zoneinfo" / name, name)] if name else []
    cands += [(HOST_PROC / "root/etc/localtime", "host"), (Path("/etc/localtime"), "localtime")]
    for p, label in cands:
        try:
            with open(p, "rb") as f:
                return ZoneInfo.from_file(f, key=label), label
        except (OSError, ValueError):
            continue
    return None, time.strftime("%Z") or "local"


class Schedule:
    """Quiet hours. Either the same window every day ("same"), or one window per weekday ("days", Monday
    first, each one can be switched off). A window that crosses midnight belongs to the day it starts:
    Friday 21:00 -> 06:00 runs from Friday evening to Saturday morning."""
    DEFAULT = {"enabled": False, "same": True, "start": "21:00", "end": "06:00", "days": None, "auto_threshold": True, "max_dirty_gb": 50,
               "day_mode": "normal", "interval_h": 1}

    def __init__(self):
        self.cfg = dict(self.DEFAULT)
        try:
            saved = json.loads(SCHED_FILE.read_text())
            self.cfg.update({k: saved[k] for k in self.DEFAULT if k in saved})
        except (OSError, ValueError):
            pass
        if not self._days_ok(self.cfg["days"]):  # first start, or file from 1.0.0 (same window every day)
            self.cfg["days"] = [{"on": True, "start": self.cfg["start"], "end": self.cfg["end"]} for _ in range(7)]
        self.tz, self.tz_name = load_tz()

    @staticmethod
    def _days_ok(days):
        return (isinstance(days, list) and len(days) == 7 and all(
            isinstance(d, dict) and isinstance(d.get("on"), bool)
            and all(isinstance(d.get(k), str) and HHMM_RE.match(d[k]) for k in ("start", "end")) for d in days))

    def now(self):
        return datetime.now(self.tz) if self.tz else datetime.now().astimezone()

    def day(self, wd, cfg=None):
        """(on, start, end) of the window that starts on weekday wd (0 = Monday)."""
        c = cfg or self.cfg
        if c["same"]:
            return True, c["start"], c["end"]
        d = c["days"][wd]
        return d["on"], d["start"], d["end"]

    def current_end(self):
        """End time (HH:MM) of the window we are in, or None outside quiet hours."""
        n = self.now()
        m, wd = n.hour * 60 + n.minute, n.weekday()
        mins = lambda x: int(x[:2]) * 60 + int(x[3:])
        on, st, en = self.day(wd)
        if on:
            s, e = mins(st), mins(en)
            if (s <= m < e) if s < e else m >= s:
                return en
        on, st, en = self.day((wd - 1) % 7)  # yesterday's window, if it runs past midnight
        if on:
            s, e = mins(st), mins(en)
            if s > e and m < e:
                return en
        return None

    def in_window(self):
        return self.current_end() is not None

    def wants_pause(self):
        """Writeback paused: during the window, and all day long in "interval" mode."""
        return self.cfg["enabled"] and (self.in_window() or self.cfg["day_mode"] == "interval")

    def update(self, body):
        cfg = dict(self.cfg)
        for k in ("enabled", "same", "auto_threshold"):
            if k in body:
                if not isinstance(body[k], bool):
                    raise AppError("bad_request", 400)
                cfg[k] = body[k]
        for k in ("start", "end"):
            if k in body:
                if not isinstance(body[k], str) or not HHMM_RE.match(body[k]):
                    raise AppError("bad_time")
                cfg[k] = body[k]
        if "days" in body:
            days = body["days"]
            if not isinstance(days, list) or len(days) != 7 or not all(isinstance(d, dict) for d in days):
                raise AppError("bad_request", 400)
            if not all(isinstance(d.get("on"), bool) for d in days):
                raise AppError("bad_request", 400)
            if not all(isinstance(d.get(k), str) and HHMM_RE.match(d[k]) for d in days for k in ("start", "end")):
                raise AppError("bad_time")
            cfg["days"] = [{"on": d["on"], "start": d["start"], "end": d["end"]} for d in days]
        if "day_mode" in body:
            if body["day_mode"] not in ("normal", "interval"):
                raise AppError("bad_request", 400)
            cfg["day_mode"] = body["day_mode"]
        if "interval_h" in body:
            v = body["interval_h"]
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 24:
                raise AppError("bad_interval")
            cfg["interval_h"] = v
        if "max_dirty_gb" in body:
            v = body["max_dirty_gb"]
            if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 10000:
                raise AppError("bad_threshold")
            cfg["max_dirty_gb"] = v
        if cfg["same"] and cfg["start"] == cfg["end"]:
            raise AppError("same_times")
        if not cfg["same"]:
            for wd, d in enumerate(cfg["days"]):
                if d["on"] and d["start"] == d["end"]:
                    raise AppError("same_times_day", day={"$k": f"day{wd}"})
        if cfg["enabled"] and READ_ONLY:
            raise AppError("sched_ro")
        try:
            write_json(SCHED_FILE, cfg)
        except OSError as e:
            raise AppError("data_not_writable") from e
        with LOCK:
            changed = cfg != self.cfg
            self.cfg = cfg
            SCHED_RETRY.clear()
        if changed:
            key, kw = self.describe("ev_sched_on" if cfg["enabled"] else "ev_sched_off")
            log_event("schedule", key, **kw)

    def threshold_gb(self, d):
        """Safety threshold (GB) of one device: 1/8 of its cache in automatic mode, else the manual value."""
        if self.cfg["auto_threshold"]:
            return recommended_gb(d.get("cache_size")) or self.cfg["max_dirty_gb"]
        return self.cfg["max_dirty_gb"]

    def thresholds(self):
        return {d["name"]: self.threshold_gb(d) for d in (device_info(n) for n in list_devices())}

    def describe(self, key):
        """(message key, kwargs) describing the settings: same window every day, or per weekday."""
        c = self.cfg
        gb = {"$k": "thr_auto"} if c["auto_threshold"] else {"$k": "thr_gb", "$kw": {"gb": c["max_dirty_gb"]}}
        day = {"$k": "day_interval", "$kw": {"h": c["interval_h"]}} if c["day_mode"] == "interval" else {"$k": "day_normal"}
        if c["same"]:
            return key, {"start": c["start"], "end": c["end"], "gb": gb, "day": day}
        return key + "_week", {"gb": gb, "day": day}

    def status(self, lang):
        with LOCK:
            paused = {k: v for k, v in PAUSE_RESTORE.items() if k not in PROTECTED}
            protected = {k: v for k, v in PAUSE_RESTORE.items() if k in PROTECTED}
        with EVENTS_LOCK:
            events = list(EVENTS)
        n = self.now()
        on, st, en = self.day(n.weekday())
        return {**self.cfg, "now": n.strftime("%H:%M"), "weekday": n.weekday(), "tz": self.tz_name,
                "in_window": self.in_window(), "until": self.current_end(),
                "today": {"on": on, "start": st, "end": en}, "paused": paused, "protected": protected,
                "thresholds": self.thresholds(), "safety_ratio": SAFETY_RATIO,
                "next_flush": {k: LAST_FLUSH[k] + self.cfg["interval_h"] * 3600 for k in paused
                               if k in LAST_FLUSH and self.cfg["day_mode"] == "interval"},
                "events": [[t, n_, tr(lang, k, kw)] for t, n_, k, kw in reversed(events)]}


SCHED = Schedule()


# ---------------------------------------------------------------- notifications
class NoRedirect(urllib.request.HTTPRedirectHandler):
    """The address holds a secret and is used as given: never follow it somewhere else."""

    def redirect_request(self, *args):
        return None


class Notify:
    """Sends the events that need attention by email, to Discord or to a JSON webhook, from its own thread: a slow or
    dead server must never delay the monitoring."""
    DEFAULT = {"type": "off", "url": "", "lang": "en", "host": "", "port": "", "security": "", "user": "",
               "password": "", "from": "", "to": ""}
    SMTP = ("host", "port", "security", "user", "password", "from", "to")
    TYPES = ("off", "email", "discord", "webhook")
    ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9.-]{1,253}")
    LEVELS = {"ev_raid_bad": "critical", "ev_flush_error": "critical", "ev_flush_long": "warning",
              "ev_sched_err": "warning", "ev_safety": "warning", "ev_raid_ok": "info"}
    COOLDOWN = {"ev_sched_err": 6 * 3600, "ev_safety": 3600}  # may repeat: at most one message per period
    RETRIES = (0, 30, 300)  # seconds to wait before each attempt

    def __init__(self):
        self.cfg = dict(self.DEFAULT)
        self.queue = queue.Queue(maxsize=50)
        self.sent = {}    # (device, event) -> time of the last message
        self.last = None  # result of the last message: {"time", "ok", "error"}
        self.opener = urllib.request.build_opener(NoRedirect)
        try:
            saved = json.loads(NOTIFY_FILE.read_text(encoding="utf-8"))
            cfg = {k: saved.get(k, v) for k, v in self.DEFAULT.items()}
            if cfg["type"] != "off":
                self.check(cfg)
            self.cfg = cfg
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError, AppError):
            print(f"WARNING: {NOTIFY_FILE} is damaged: notifications are disabled.", flush=True)

    @classmethod
    def check(cls, cfg):
        if cfg["type"] not in cls.TYPES or not all(isinstance(v, str) for v in cfg.values()):
            raise AppError("bad_request", 400)
        if cfg["type"] == "email":
            return cls.check_smtp(cfg)
        url = cfg["url"]
        try:
            u = urllib.parse.urlsplit(url)
            ok = u.scheme in ("http", "https") and u.hostname and (u.port is None or u.port > 0) and not u.username
        except ValueError:
            ok = False
        if not ok or len(url) > 1000 or not re.fullmatch(r"[!-~]+", url):
            raise AppError("nt_bad_url")
        if cfg["type"] == "discord" and not re.match(
                r"https://(?:[a-z]+\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/[\w-]+", url):
            raise AppError("nt_bad_discord")

    @classmethod
    def check_smtp(cls, cfg):
        if cfg["security"] not in ("ssl", "starttls", "none"):
            raise AppError("bad_request", 400)
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", cfg["host"]):
            raise AppError("nt_bad_host")
        if not re.fullmatch(r"[0-9]{1,5}", cfg["port"]) or not 0 < int(cfg["port"]) < 65536:
            raise AppError("nt_bad_port")
        if not re.fullmatch(r"[ -~]{0,300}", cfg["user"]) or not re.fullmatch(r"[ -~]{0,300}", cfg["password"]):
            raise AppError("nt_bad_login")
        if cfg["user"] and not cfg["password"]:
            raise AppError("nt_need_password")
        if not cls.ADDRESS.fullmatch(cfg["from"]):
            raise AppError("nt_bad_from")
        to = cfg["to"].split(", ")
        if len(to) > 10 or not all(cls.ADDRESS.fullmatch(a) for a in to):
            raise AppError("nt_bad_to")

    def update(self, body, lang):
        kind, old = body.get("type"), self.cfg
        new = {k: body.get(k, "") for k in ("url", *self.SMTP)}
        if kind not in self.TYPES or not all(isinstance(v, str) for v in new.values()):
            raise AppError("bad_request", 400)
        new = {k: v if k == "password" else v.strip() for k, v in new.items()}
        cfg = {**self.DEFAULT, "type": kind, "lang": lang}
        if kind == "email":
            cfg.update({k: new[k] for k in self.SMTP})
            cfg["to"] = ", ".join(a for a in re.split(r"[\s,;]+", cfg["to"]) if a)
            if not cfg["from"]:
                cfg["from"] = cfg["user"]
            if not cfg["user"]:
                cfg["password"] = ""
            elif not cfg["password"] and (cfg["host"], cfg["user"]) == (old["host"], old["user"]) and (
                    cfg["security"] in (old["security"], "ssl", "starttls")):
                # left empty: keep the saved one, but never send it to another server or stop encrypting it
                cfg["password"] = old["password"]
        elif kind != "off":
            cfg["url"] = new["url"] or (old["url"] if kind == old["type"] else "")
        if kind != "off":
            self.check(cfg)
        try:
            write_json(NOTIFY_FILE, cfg)
        except OSError as e:
            raise AppError("data_not_writable") from e
        if cfg != old:
            self.last = None
        self.cfg = cfg

    def event(self, name, key, kw):
        """Called for every event of the log, possibly with LOCK: only puts the message in the queue."""
        if key == "ev_flush_start" and (kw.get("origin") or {}).get("$k") == "orig_safety":
            kind = "ev_safety"
        else:
            kind = key
        if self.cfg["type"] == "off" or kind not in self.LEVELS:
            return
        now = time.time()
        if 0 <= now - self.sent.get((name, kind), 0) < self.COOLDOWN.get(kind, 0):
            return
        self.sent[name, kind] = now
        try:
            self.queue.put_nowait((name, kind, key, kw, now))
        except queue.Full:
            print("notifications: queue full, message dropped", flush=True)

    def request(self, cfg, name, kind, text, when):
        level, title = self.LEVELS.get(kind, "info"), f"bcache monitor - {name}"
        headers = {"User-Agent": f"bcache-monitor/{VERSION}"}
        headers["Content-Type"] = "application/json"
        if cfg["type"] == "discord":
            icon = {"critical": "\N{POLICE CARS REVOLVING LIGHT}", "warning": "\N{WARNING SIGN}"}.get(level, "\N{WHITE HEAVY CHECK MARK}")
            obj = {"content": f"{icon} **{title}**\n{text}", "allowed_mentions": {"parse": []}}
        else:
            obj = {"title": title, "message": text, "device": name, "event": kind.removeprefix("ev_"),
                   "level": level, "time": int(when)}
        return urllib.request.Request(cfg["url"], data=json.dumps(obj).encode(), headers=headers, method="POST")

    @staticmethod
    def send_mail(cfg, name, text, when):
        msg = EmailMessage()
        msg["Subject"] = f"bcache monitor - {name} - {text}"[:150]
        msg["From"], msg["To"] = cfg["from"], cfg["to"]
        msg["Date"] = formatdate(when, localtime=True)
        msg["Message-ID"] = make_msgid(domain=cfg["from"].rpartition("@")[2])
        msg["Auto-Submitted"] = "auto-generated"
        msg.set_content(f"{text}\n\n-- \nbcache monitor {VERSION} - {name}\n")
        where = {"host": cfg["host"], "port": int(cfg["port"]), "timeout": 15}
        if cfg["security"] == "ssl":
            smtp = smtplib.SMTP_SSL(**where, context=ssl.create_default_context())
        else:
            smtp = smtplib.SMTP(**where)
        with smtp:
            if cfg["security"] == "starttls":  # raises if the server does not offer it: never falls back to clear text
                smtp.starttls(context=ssl.create_default_context())
            if cfg["user"]:
                smtp.login(cfg["user"], cfg["password"])
            refused = smtp.send_message(msg)
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)

    @staticmethod
    def explain(e):
        """Error of send_mail -> (message key, arguments), or None. From the most precise class to the widest."""
        for cls, key in ((smtplib.SMTPAuthenticationError, "auth"), (smtplib.SMTPRecipientsRefused, "to"),
                         (smtplib.SMTPSenderRefused, "from"), (smtplib.SMTPNotSupportedError, "support"),
                         (ssl.SSLCertVerificationError, "cert"), (ssl.SSLError, "tls"),
                         (smtplib.SMTPServerDisconnected, "closed"), (ConnectionResetError, "closed"),
                         (TimeoutError, "timeout"), (socket.gaierror, "dns"), (ConnectionRefusedError, "refused")):
            if isinstance(e, cls):
                return "nt_err_" + key, {"why": e.verify_message} if key == "cert" else {}
        return None

    def send(self, name, kind, key, kw, when):
        """One attempt. Returns None, or a short error that never contains the address (it holds a secret)."""
        cfg, err = self.cfg, None
        try:
            text = tr(cfg["lang"], key, kw)
            if cfg["type"] == "email":
                self.send_mail(cfg, name, text, when)
            else:
                with self.opener.open(self.request(cfg, name, kind, text, when), timeout=10):
                    pass
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}"
            e.close()
        except urllib.error.URLError as e:
            err = getattr(e.reason, "strerror", None) or type(e.reason).__name__
        except Exception as e:  # noqa: BLE001 - whatever the server answers, the thread goes on
            known = self.explain(e)
            if known:
                err = tr(cfg["lang"], *known)
            else:
                err = f"SMTP {e.smtp_code}" if isinstance(e, smtplib.SMTPResponseException) else type(e).__name__
        self.last = {"time": time.time(), "ok": err is None, "error": err}
        if err:
            print(f"notifications: could not send ({err})", flush=True)
        return err

    def loop(self):
        while True:
            item = self.queue.get()
            for wait in self.RETRIES:
                time.sleep(wait)
                if self.cfg["type"] == "off" or not self.send(*item):
                    break

    def test(self):
        if self.cfg["type"] == "off":
            raise AppError("nt_not_set")
        err = self.send("test", "test", "nt_test", {}, time.time())
        if err:
            raise AppError("nt_failed", 502, err=err)

    def status(self):
        """For the page: never the password or a webhook address, only the server it points to."""
        c = self.cfg
        out = {"type": c["type"], "host": c["host"] or urllib.parse.urlsplit(c["url"]).hostname, "last": self.last}
        if c["type"] == "email":
            out["smtp"] = {k: c[k] for k in self.SMTP if k != "password"}
            out["smtp"]["has_password"] = bool(c["password"])
        return out


NOTIFY = Notify()


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = f"bcache-monitor/{VERSION}"
    timeout = 30    # seconds: a silent client must not hold a thread forever
    command = None  # not set yet when a client times out before sending its request

    def log_message(self, fmt, *args):
        if self.command == "POST":
            super().log_message(fmt, *args)

    # -- helpers
    @property
    def lang(self):
        """UI language: X-BCM-Lang header sent by the page, otherwise the browser's Accept-Language."""
        v = (self.headers.get("X-BCM-Lang") or self.headers.get("Accept-Language") or "").strip().lower()
        return "fr" if v.startswith("fr") else "en"

    def send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def msg(self, code, key, **kw):
        return self.send(code, {"message" if code < 400 else "error": tr(self.lang, key, kw)})

    def fail(self, e):
        return self.send(e.status, {"error": tr(self.lang, e.key, e.kw)})

    def redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def cookie(self, name):
        # Parsed by hand: http.cookies.SimpleCookie drops the WHOLE header as soon as one cookie contains
        # unusual characters, and the browser also sends the cookies of other apps on the same host
        # (UGOS, Portainer... - same IP, other port).
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v.strip().strip('"')
        return None

    def session_cookie(self, tok, max_age):
        parts = [f"{SESSION_COOKIE}={tok}", "Path=/", "HttpOnly", "SameSite=Lax"]
        if max_age is not None:
            parts.append(f"Max-Age={max_age}")
        if self.headers.get("X-Forwarded-Proto", "").lower() == "https":
            parts.append("Secure")
        return "; ".join(parts)

    def logged_in(self):
        return not AUTH.enabled or AUTH.session_ok(self.cookie(SESSION_COOKIE))

    def authorized(self, api=True):
        """True if authorized; otherwise the response (401 JSON, 429 or redirect to the sign-in page) is sent."""
        if self.logged_in():
            return True
        hdr = self.headers.get("Authorization", "")
        if api and hdr:  # API access with HTTP Basic (Home Assistant...), no browser popup
            ip = self.client_address[0]
            if AUTH.blocked(ip):
                self.msg(429, "too_many_fails")
                return False
            if AUTH.check_basic(hdr, ip):
                return True
        if api:
            self.send(401, {"error": tr(self.lang, "session_expired"), "login": "login"})
        else:
            self.redirect("login")
        return False

    def job_view(self, job):
        j = dict(job)
        if isinstance(j.get("error"), dict):
            j["error"] = tr(self.lang, j["error"]["$k"], j["error"].get("$kw"))
        return j

    # -- routes
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/health":  # no authentication, for the Docker HEALTHCHECK
            return self.send(200 if monitor_ok() else 503, {"ok": monitor_ok()})
        if path in STATIC_FILES:
            return self.send(200, (STATIC / path[1:]).read_bytes(), STATIC_FILES[path])
        if path == "/login":
            if self.logged_in():
                return self.redirect("./")
            return self.send(200, (STATIC / "login.html").read_bytes(), "text/html; charset=utf-8")
        if path in ("/", "/index.html"):
            if not self.authorized(api=False):
                return None
            return self.send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/status":
            if not self.authorized():
                return None
            devices = []
            for n in list_devices():
                try:
                    d = read_device(n)
                    d["hdd"], d["after_flush"] = activity(n), after_flush(n, d)
                    devices.append(d)
                except Exception as e:  # noqa: BLE001
                    devices.append({"name": n, "error": str(e)})
            with LOCK:
                jobs = {k: self.job_view(v) for k, v in JOBS.items()}
            return self.send(200, {"version": VERSION, "time": time.time(), "demo": DEMO, "read_only": READ_ONLY,
                                   "default_writeback_percent": DEFAULT_WP, "max_writeback_percent": MAX_WP,
                                   "devices": devices, "jobs": jobs, "history": HISTORY,
                                   "system": host_system(), "schedule": SCHED.status(self.lang),
                                   "notify": NOTIFY.status(), "monitor_ok": monitor_ok(),
                                   "flush_done_bytes": DONE_BYTES,
                                   "auth": {"enabled": AUTH.enabled, "user": AUTH.user, "source": AUTH.source,
                                            "min_length": MIN_PW_LEN}})
        self.msg(404, "not_found")

    def do_POST(self):
        # CSRF protection: a form from another site cannot set this header (the Lax cookie is still sent when opening the page from a link).
        if self.headers.get("X-BCM") != "1":
            return self.msg(403, "csrf")
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 4096)
            if length < 0:  # read(-1) would wait for the client to hang up
                raise ValueError
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, json.JSONDecodeError):
            return self.msg(400, "bad_json")

        if self.path == "/api/login":
            if not AUTH.enabled:
                return self.send(200, {"ok": True})
            ip = self.client_address[0]
            if AUTH.blocked(ip):
                return self.msg(429, "too_many_fails")
            ok = AUTH.verify(body.get("username"), body.get("password"))
            AUTH.record(ip, ok)
            if not ok:
                return self.msg(401, "bad_login")
            remember = body.get("remember") is True
            tok = AUTH.new_session(remember)
            return self.send(200, {"ok": True}, headers={
                "Set-Cookie": self.session_cookie(tok, REMEMBER_TTL if remember else None)})

        if self.path == "/api/logout":
            AUTH.end_session(self.cookie(SESSION_COOKIE))
            return self.send(200, {"ok": True}, headers={"Set-Cookie": self.session_cookie("", 0)})

        if not self.authorized():
            return None

        try:
            if self.path == "/api/password":
                AUTH.change(body.get("current"), body.get("new"), keep_token=self.cookie(SESSION_COOKIE))
                return self.msg(200, "pw_changed")
            if self.path == "/api/schedule":
                SCHED.update(body)
                if not SCHED.cfg["enabled"]:
                    return self.msg(200, "sched_off")
                key, kw = SCHED.describe("sched_on")
                return self.msg(200, key, **kw)
            if self.path == "/api/notify":
                NOTIFY.update(body, self.lang)
                return self.msg(200, "nt_off" if NOTIFY.cfg["type"] == "off" else "nt_saved")
            if self.path == "/api/notify/test":
                NOTIFY.test()
                return self.msg(200, "nt_sent")
            name = body.get("device", "")
            if not isinstance(name, str) or not DEV_RE.match(name) or name not in list_devices():
                return self.msg(400, "unknown_device")
            if self.path == "/api/flush":
                r = start_flush(name)
                then = after_flush(name)
                return self.msg(200, "flush_started" if then == "normal" else "flush_started_" + then, dev=name, wp=r)
            if self.path == "/api/cancel":
                job = cancel_flush(name)
                return self.msg(200, "cancel_restore" if job["then"] == "normal" else "cancel_" + job["then"],
                                wp=job["restore"])
            if self.path == "/api/writeback":
                v = body.get("value")
                when = set_writeback(name, v)
                return self.msg(200, {"now": "wp_set", "later": "wp_later", "raid": "wp_later_raid"}[when], v=v, dev=name)
        except AppError as e:
            return self.fail(e)
        self.msg(404, "not_found")


def on_stop(signum, frame):
    """docker stop / restart / update (SIGTERM): leave serve_forever, then release() runs in main()."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    sys.exit(0)


def main():
    load_state()
    load_events()
    signal.signal(signal.SIGTERM, on_stop)
    signal.signal(signal.SIGINT, on_stop)
    try:
        run()
    finally:
        release()


def run():
    global LAST_TURN
    LAST_TURN = time.monotonic()
    threading.Thread(target=NOTIFY.loop, daemon=True).start()
    threading.Thread(target=monitor_loop, daemon=True).start()
    mode = "DEMO" if DEMO else ("read-only" if READ_ONLY else "read/write")
    print(f"bcache monitor {VERSION} on port {PORT} ({mode}), sysfs={SYS_ROOT}, devices={list_devices()}", flush=True)
    if AUTH.enabled:
        print(f"Authentication: user '{AUTH.user}', password from: {AUTH.source}", flush=True)
    else:
        print("Demo mode without a password: authentication disabled.", flush=True)
    c = SCHED.cfg
    times = f"{c['start']} -> {c['end']}" if c["same"] else "per-day times"
    print(f"Quiet hours: {'enabled' if c['enabled'] else 'disabled'} ({times}, "
          f"threshold {'auto ' + str(SCHED.thresholds()) if c['auto_threshold'] else str(c['max_dirty_gb']) + ' GB'}), time zone {SCHED.tz_name}, now {SCHED.now():%H:%M}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
