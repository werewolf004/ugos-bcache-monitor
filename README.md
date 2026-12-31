# bcache monitor for UGREEN NAS (UGOS Pro)

🇬🇧 English · [🇫🇷 Français](README.fr.md)

A small web interface to **monitor** the SSD cache (bcache) of a UGREEN NAS, **flush it cleanly**, and set
**quiet hours** so the hard drives stop seeking every few seconds at night.

![Device page](docs/screenshot-device.jpg)

- Cache state, dirty data, writeback rate, hit ratio (5 min / 1 h / 24 h / total), bypass.
- Dirty data chart over the last 30 minutes.
- **Flush cache**: sets `writeback_percent` to 0, watches `dirty_data`, then restores the previous value.
- **Quiet hours**: pauses writeback to the hard drives at set times (see below).
- **Cache SSD failure protection**: if an SSD of the RAID 1 cache fails, quiet hours are suspended and the cache is kept empty.
- **Hard drive activity**: writes, reads and syncs per minute and per drive, and whether they come from this volume.
- **Notifications** (email, Discord, Home Assistant or any webhook) for the few events that need attention.
- `writeback_percent` setting (1 to 40, the kernel limit).
- noatime check of the volumes, and a built-in documentation page with copyable commands to check and undo every change.
- Web sign-in page (works with password managers), English and French interface.
- JSON API (`GET /api/status`) usable from Home Assistant.

Python standard library only, no dependency.

## Requirements

- **A UGREEN NAS of the DXP series** running UGOS Pro. Only tested on a **DXP6800 Pro** (RAID5 of 5 HDDs,
  NVMe SSD cache in RAID 1). Other models are untested.
- **An SSD cache in read-write mode** (writeback), created in the UGOS Storage Manager. The flush and quiet
  hours only make sense in that mode: a read-only cache never holds data waiting to be written to the drives.
- Docker (UGOS Docker app or Portainer) and SSH access for the optional commands of the Documentation page.

> **Unofficial project**, not affiliated with UGREEN. It writes to `/sys/block/bcache*/bcache/` only, never
> changes the cache configuration itself, and nothing it does survives a reboot. Use at your own risk.

## Why the drives keep seeking: quiet hours

When the SSD cache is in read-write (writeback) mode, bcache copies dirty data to the hard drives at its
**minimum rate** (about 4 KB/s) whenever there is any: one small write every 2-3 seconds. On a RAID5, each
small write means reading and rewriting parity, so **every drive seeks** — the regular scratching noise.

![Quiet hours](docs/screenshot-quiet.jpg)

The **Quiet hours** page pauses that writeback at the times you choose:
- **start**: fast flush (a few minutes of noise), then `writeback_running=0` (keeping `writeback_percent=0`
  so bcache drains within seconds the batch of keys it already holds in memory);
- **during the window**: if dirty data reaches the safety threshold, immediate flush, then paused again
  (automatic threshold by default: 12.5% of the SSD cache, i.e. 50 GB for a 400 GB cache; a manual value can be set);
- **end**: fast flush, then back to the previous `writeback_percent`.

During the day, writeback can either run normally or stay paused too, with a short flush every N hours
(1 to 24): the drives then only work a few seconds per interval instead of seeking every 2-3 seconds.
The window can be the same every day, or set day by day (a day can be switched off). A window that
ends after midnight belongs to the day it starts: Friday 21:00 → 06:00 runs until Saturday morning.

Measured on a 5-drive RAID5: with the cache flushed and writeback paused, the drives go from several writes
per second to a few per minute. Settings are stored in `data/schedule.json`. The state is read back from
`/sys` every 5 s, so after a restart of the container or of the NAS the schedule puts itself back in the right
state. When the container is stopped or updated, it first puts writeback back to normal, since nothing would watch
the safety threshold any more; if it starts again within 15 minutes, the pause resumes without a flush. Only a
brutal stop (`docker kill`, crash) can leave writeback paused: start the container again, or see the
Documentation page to restore it by hand. While paused, dirty data only exists on the SSD cache: use a mirrored (RAID 1) cache.

## If a cache SSD fails

While data waits on the SSD cache, its only second copy is the other SSD of the RAID 1. The health of that RAID is
read every 5 s from `/sys/block/md*/md/`. When an SSD is missing, or while its replacement is being rebuilt:
- the interface shows a red alert, and the event is logged;
- **with quiet hours enabled**, the cache is flushed at once, the pause is refused, and `writeback_percent` stays at 0
  so that new data reaches the drives as soon as possible (expect more drive noise);
- **with quiet hours disabled**, nothing is changed: use the “Flush cache” button;
- once the RAID is healthy again, the schedule and the previous `writeback_percent` come back by themselves.

A cache with a single SSD gets a warning, but quiet hours stay available. This tool does not replace the alerts of the
UGOS Storage Manager, and it does not watch the RAID of the hard drives.

## Notifications

Set them in the **Notifications** page: choose a service, fill in its settings, save, then **Send a test**.

| Service | Settings |
|---|---|
| Email | your SMTP server, port, encryption (SSL/TLS, STARTTLS or none), user name, password, sender, recipient(s) |
| Discord | the URL of a channel webhook |
| Webhook | any `http(s)` address: receives a JSON POST with `title`, `message`, `device`, `event`, `level`, `time` |

A message is sent when a cache SSD is missing (then when the RAID is repaired), when the safety threshold is reached
(once an hour at most), when a flush fails or is still running after 2 hours, and when quiet hours cannot be applied
(once every 6 hours at most). Normal flushes send nothing.

For Home Assistant, the page shows an automation to copy. The settings are stored in `data/notify.json`. The SMTP password
is kept there **in clear text** (the application must be able to read it), so protect this folder and prefer an app
password: Gmail, Outlook and iCloud often require one anyway. It is never displayed again. If the container or the NAS is stopped, no message can be sent.

## Installation

### Option A: ready-made image (simplest)

Create a project (UGOS Docker → Project, or a Portainer stack) with this compose file. Only a `data` folder is
needed on the NAS (here `/volume1/docker/bcache-monitor/data`):

```yaml
services:
  bcache-monitor:
    image: ghcr.io/werewolf004/ugos-bcache-monitor:latest
    container_name: bcache-monitor
    restart: unless-stopped
    privileged: true
    pid: host
    ports:
      - "8090:8090"
    volumes:
      - /volume1/docker/bcache-monitor/data:/data
    environment:
      BCM_PASSWORD: "change-me"   # initial password for "admin", change it in the UI (Security)
      TZ: "Europe/Paris"          # your time zone
```

To update: pull the image again and recreate the container (UGOS or Portainer: redeploy the project and pull
the image; SSH: `sudo docker compose pull && sudo docker compose up -d`). Pin a version (`:1.2.0`) instead of `latest` if you
prefer to update by hand. Images are published for amd64 and arm64.

### Option B: from the source files

1. Copy this folder to the NAS, e.g. `/volume1/docker/bcache-monitor`.
2. **Change `BCM_PASSWORD`** in `docker-compose.yml`, and set `TZ` to your time zone.
3. Deploy it:
   - UGOS: Docker → Project → Create → pick this folder (the `docker-compose.yml` is detected) → Deploy;
   - Portainer: Stacks → Add stack, paste `docker-compose.yml` and replace `./` with the absolute folder path;
   - SSH: `cd /volume1/docker/bcache-monitor && sudo docker compose up -d`.
   No build is needed: the compose file runs `python:3.12-alpine` with `app.py` and `static/` mounted.
   The `Dockerfile` builds a standalone image if you prefer.
4. Open `http://NAS-IP:8090`, sign in as `admin`, then change the password in **Security**.

### Required privileges
- `privileged: true`: writing to `/sys` (flush, `writeback_percent`, quiet hours).
- `pid: host`: reading the host's mounts, services and time zone (noatime check, quiet hours clock).

**Read-only version**: remove `privileged: true` and set `BCM_READ_ONLY: "1"`; the container then only reads `/sys`.

**Keep it on your local network.** Never expose it to the Internet; use a VPN for remote access.

## Sign-in and password
- Web sign-in page (`/login`); session cookie (HttpOnly, SameSite=Lax): 12 h sliding, or 30 days with
  “Keep me signed in”. Sessions are stored (hashed) in `data/sessions.json` and survive a restart.
- `BCM_PASSWORD` is only the **initial** password. The one set in **Security** is stored hashed
  (PBKDF2-SHA256) in `data/credentials.json` and takes precedence.
- Without `BCM_PASSWORD` or a stored password, one is generated on first start and printed in the container logs.
- 5 failed sign-ins within 5 minutes block the IP address for 5 minutes.
- Lost password: delete `data/credentials.json` and restart the container. Same if that file is damaged: nobody can
  sign in until it is deleted (the logs say so), but quiet hours keep working.
- The API also accepts HTTP Basic (for Home Assistant). POST requests need the `X-BCM: 1` header (CSRF protection).

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `BCM_PASSWORD` | — | initial password |
| `BCM_USER` | `admin` | user name |
| `BCM_PORT` | `8090` | HTTP port |
| `BCM_READ_ONLY` | `0` | `1` disables every action |
| `BCM_DEFAULT_WRITEBACK_PERCENT` | `10` | value restored after a flush if the current one was already 0 |
| `BCM_FLUSH_DONE` | `16M` | a flush is finished below this amount of dirty data (new writes keep arriving) |
| `BCM_DATA` | `/data` | persistent data folder |
| `TZ` | — | time zone used by quiet hours (otherwise the NAS's, through `pid: host`) |
| `BCM_DEMO` | `0` | `1` simulates two bcache devices |
| `BCM_DEMO_DEGRADED` | `0` | with `BCM_DEMO`: `1` simulates a failed cache SSD |

## Try it without a NAS (demo mode)
```
BCM_DEMO=1 python app.py          # Linux / macOS
$env:BCM_DEMO=1; python app.py    # Windows PowerShell
```
Then open http://localhost:8090. Two bcache devices are simulated, without authentication.

## Home Assistant
```yaml
rest:
  - resource: http://NAS-IP:8090/api/status
    username: admin
    password: !secret bcm_password
    authentication: basic
    scan_interval: 30
    sensor:
      - name: "SSD cache dirty data"
        value_template: "{{ (value_json.devices[0].dirty_bytes / 1073741824) | round(2) }}"
        unit_of_measurement: "GiB"
      - name: "SSD cache hit ratio 1h"
        value_template: "{{ value_json.devices[0].stats.stats_hour.cache_hit_ratio }}"
        unit_of_measurement: "%"
      - name: "SSD cache state"
        value_template: "{{ value_json.devices[0].state }}"
      - name: "SSD cache RAID"          # ok, degraded, none or unknown: use it for an alert
        value_template: "{{ value_json.devices[0].raid.state }}"
      - name: "Hard drive writes"
        value_template: "{{ (value_json.devices[0].hdd or {}).writes | default(0) }}"
        unit_of_measurement: "/min"

rest_command:
  flush_ssd_cache:
    url: http://NAS-IP:8090/api/flush
    method: POST
    username: admin
    password: !secret bcm_password
    headers:
      X-BCM: "1"
    content_type: "application/json"
    payload: '{"device": "bcache0"}'
```
Handy before shutting the NAS down: call `rest_command.flush_ssd_cache`, then wait for `state == clean`.

## Good to know
- The event log (last 100 events) is kept in `data/events.json` and survives a restart.
- Docker shows the container as `unhealthy` if the page does not answer **or** if the monitoring has been stuck for a
  minute. Docker does not restart it by itself: restart it by hand.
- Values written to `/sys` are lost on reboot: UGOS applies its own again.
- Never remove or disable the cache other than through the UGOS Storage Manager.
- The built-in **Documentation** page lists every change this tool can make, how to check it and how to undo it.

## Tests
`python -m unittest discover tests` checks quiet hours, stops, restarts and sign-in on a fake `/sys` (no NAS needed).

## Translations
Texts live in `static/i18n.js` (interface) and in the `MSG` table of `app.py` (server messages).
To add a language, copy the `en` blocks and translate them.

## License
[MIT](LICENSE)
