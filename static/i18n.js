/* bcache monitor - user interface texts (English / Français).
   To add a language: copy the "en" block, translate it, and add the code to LANGS. */
"use strict";

const LANGS = {en: "English", fr: "Français"};

const I18N = {
en: {
  locale: "en-US", dec: ".", units: ["B","KiB","MiB","GiB","TiB","PiB"], dunits: ["B","kB","MB","GB","TB"], pct: "{v}%",
  app_title: "SSD Cache", login_title: "Sign in - SSD Cache", page_title: "SSD Cache - bcache monitor",
  connected: "Connected", disconnected: "Disconnected", logout: "Sign out", logout_title: "Sign out",
  demo: "Demo", read_only: "Read-only", side_volumes: "Cached volumes", loading: "Loading…",
  net_error: "Network error", err_status: "Error {s}", server_down: "Server unreachable.",
  // sign-in page
  login_sub: "Sign in to continue", login_user: "Username", login_pw: "Password",
  login_remember: "Keep me signed in for 30 days", login_btn: "Sign in",
  // navigation
  nav_quiet: "Quiet hours", nav_security: "Security", nav_docs: "Documentation",
  sub_disabled: "Disabled", sub_paused: "Paused until {end}", sub_window: "{start} → {end}",
  sub_pw_change: "Change it", sub_pw: "Password", sub_check: "Check", sub_docs: "Guide & settings",
  sub_flushing: "Flushing…", sub_paused_dev: "Paused (quiet hours)",
  st_clean: "Clean", st_dirty: "Dirty data", st_inconsistent: "Inconsistent", st_nocache: "No cache", st_unknown: "Unknown",
  mode_writeback: "Read-write (writeback)", mode_writethrough: "Read-only (writethrough)",
  mode_writearound: "Writearound", mode_none: "Disabled",
  // security
  sec_title: "Security", sec_sub: "Access to this interface",
  src_file: "set in this interface", src_env: "initial password from the stack (BCM_PASSWORD)", src_generated: "generated on first start", src_damaged: "damaged file (see the container logs)",
  sec_warn: "The current password is the <b>{src}</b>. Replace it with your own.",
  account: "Account", user: "User", pw_source: "Password source", auth_off: "Authentication disabled (demo)",
  change_pw: "Change password", cur_pw: "Current password", new_pw: "New password", confirm_pw: "Confirm",
  pw_help: "At least {n} characters. The password is stored hashed (PBKDF2) in /data and replaces the one from the stack. Other open sessions will be signed out.",
  save: "Save", min_chars: "At least {n} characters", pw_mismatch: "The confirmation does not match",
  // system checks
  hidden_mounts: "Host mounts are not visible{err}. Add <code>pid: host</code> to the container's stack (see Documentation).",
  mount: "Mount {mp}", svc: "Persistent noatime service", svc_ok: "Installed and enabled",
  svc_disabled: "Installed but disabled", svc_absent: "Not installed", unknown: "Unknown", bitmap: "RAID bitmap {md} · time_base",
  relatime_note: "With <b>relatime</b>, reading a file can rewrite its access time: extra metadata writes that end up on the drives. ",
  relatime_docs: "To switch to noatime: section 1 below (“Install”).", relatime_link: "How to switch to noatime is explained in the Documentation.",
  sys_title: "System optimizations", copy: "Copy", copied: "Copied ✓", copy_fail: "Failed",
  // quiet hours
  q_title: "Quiet hours", q_sub: "Pause writeback from the cache to the hard drives at set times",
  q_settings: "Settings", q_enable: "Enable quiet hours", q_start: "Start", q_end: "End", q_threshold: "Safety threshold (GB)",
  q_ro: "Unavailable in read-only mode.", q_state: "Status", live: "live",
  q_now: "NAS time", q_window: "Window", q_in: "Active", q_out: "Outside window",
  q_flushing: "Flushing", q_paused: "Writeback paused", q_stopped: "Writeback stopped (not by the schedule)", q_normal: "Normal operation",
  q_dirty: "Dirty data on the SSD", q_limit: " / threshold {gb} GB", q_log: "Log", q_nolog: "No events yet.",
  q_how: "How it works", q_invalid: "Invalid threshold",
  q_same: "Same window every day", q_day: "Day", q_bad_time: "Invalid time",
  q_week_hint: "A window that ends after midnight belongs to the day it starts: Friday 21:00 → 06:00 runs until Saturday morning. Untick a day to keep normal operation that night.",
  sub_today_off: "Off today",
  by: "by", license: "MIT license",
  q_daytime: "During the day (outside quiet hours)", q_day_normal: "Normal operation (bcache writes back drop by drop: regular seeking)",
  q_day_interval: "Writeback paused, flush every", q_hours: "hour(s)", q_bad_interval: "Invalid interval (1 to 24 hours)",
  q_day_hint: "Paused all day too: the drives stay quiet, except for a short flush at each interval (and at the safety threshold). The night always starts with an empty cache.",
  q_out_interval: "Daytime: flush every {h} h", q_next: "next flush ~{at}", sub_interval: "Paused · flush every {h} h",
  paused_alert_interval: "<b>Writeback paused</b> (daytime: flush every {h} h, next around {at}): the hard drives stay idle, writes accumulate on the SSD. Immediate flush if they reach {gb} GB.",
  q_auto: "Automatic safety threshold (recommended)",
  q_reco: "Recommended: {gb} GB, i.e. {pct}% of the SSD cache ({size}).",
  q_reco_warn: "Higher than the recommended {gb} GB: the cache could fill up with data waiting to be written before the safety flush starts, and writes would then slow down.",
  q_reco_unknown: "Cache size unknown: no recommendation.",
  q_reco_each: "Each volume uses the threshold of its own cache (GB): {list}.",
  day0: "Monday", day1: "Tuesday", day2: "Wednesday", day3: "Thursday", day4: "Friday", day5: "Saturday", day6: "Sunday",
  q_how_html: `<p>Outside quiet hours, bcache copies dirty data to the drives drop by drop (a few KB/s): one small write every 2-3 seconds, which a RAID5 turns into head movements on every drive. That is the regular seeking noise.</p>
      <ul>
        <li><b>At the start</b>: fast cache flush (a few minutes of noise), then writeback is paused. New writes stay on the SSD.</li>
        <li><b>During the window</b>: if dirty data reaches the safety threshold, immediate flush, then paused again. In automatic mode, the threshold is 12.5% of the SSD cache (50 GB for a 400 GB cache).</li>
        <li><b>At the end</b>: fast flush, then back to normal operation.</li>
        <li>The window can be the same every day, or set day by day (a day can also be switched off).</li>
        <li><b>During the day</b>: normal operation, or writeback paused too with a short flush every N hours. Either way, each night starts with an empty cache.</li>
        <li>After a restart of the container or of the NAS, the schedule puts itself back in the right state (after a short stop, under 15 minutes, the pause resumes without a flush). The “Flush cache” button still works during the window.</li>
      </ul>
      <p>While paused, dirty data only exists on the SSD cache (as usual, but for longer): use a mirrored (RAID 1) cache. Settings are stored in <code>/data/schedule.json</code>.</p>`,
  // notifications
  nav_notify: "Notifications", sub_n_fail: "Sending failed", sub_n_off: "Disabled",
  n_title: "Notifications", n_sub: "Be warned when the cache needs attention, without opening this page", n_state: "Current state",
  n_service: "Service", n_server: "Server", n_last: "Last message", n_ok: "Sent",
  n_t_off: "None", n_t_email: "Email (SMTP)", n_t_discord: "Discord", n_t_webhook: "Webhook (Home Assistant…)",
  n_url: "Address", n_keep: "Leave empty to keep the saved one", n_need_url: "Enter an address", n_test: "Send a test",
  n_host: "SMTP server", n_security: "Encryption", n_sec_ssl: "SSL/TLS (port 465)", n_sec_starttls: "STARTTLS (port 587)", n_sec_none: "None (port 25)",
  n_port: "Port", n_user: "User name", n_pass: "Password", n_from: "Sender", n_from_ph: "Empty: the user name", n_to: "Recipient",
  n_help_email: "Several recipients: separate them with commas. Gmail, Outlook or iCloud often require an “app password”, created in the settings of your account, instead of the usual one. Leave the user name empty if your server does not ask for a sign-in.",
  n_clear: "Without encryption, the password and the messages can be read on the network. Keep this for a server on your own network.",
  n_help_discord: "In Discord: channel settings → Integrations → Webhooks → New webhook → Copy webhook URL.",
  n_help_webhook: "The message is sent as JSON (POST) with these fields: title, message, device, event, level (info, warning, critical) and time.",
  n_ha: "Example of a Home Assistant automation. The address is then http://HOME-ASSISTANT-IP:8123/api/webhook/ followed by your webhook_id.",
  n_when: "When a message is sent",
  n_when_html: `<ul>
        <li><b>A cache SSD is missing</b>, then when the RAID is repaired.</li>
        <li><b>The safety threshold is reached</b> (at most one message per hour).</li>
        <li><b>A flush fails</b>, or is still running after 2 hours.</li>
        <li><b>Quiet hours cannot be applied</b> (at most one message every 6 hours).</li>
      </ul>
      <p>Normal flushes send nothing. If the server does not answer, two more attempts follow, after 30 seconds and then 5 minutes.</p>
      <p>The settings are stored in <code>/data/notify.json</code>. The password has to be readable by the application, so it is not hashed: protect this folder and prefer an app password. It is never shown again here, nor is the address of a webhook. If the container itself is stopped, no message can be sent.</p>`,
  monitor_alert: "<b>The monitoring is stuck</b>: nothing watches the safety threshold any more. Restart the container.",
  // cache RAID and hard drive activity
  t_raid: "Cache SSDs", raid_ok: "Healthy", raid_degraded: "Degraded", raid_none: "No copy", raid_count: "{ok} of {n}", sub_raid: "Cache SSD failure",
  raid_alert: "<b>A cache SSD of {dev} is missing</b> (RAID {md}: {ok} of {n}): data waiting to be written to the drives has no second copy any more. Check the SSDs in the UGOS Storage Manager.",
  raid_rebuild: "Rebuild in progress.",
  raid_protect: "Quiet hours are suspended and the cache is kept as empty as possible until the RAID is repaired: more drive noise is normal.",
  raid_flush_now: "Flush the cache now to secure this data.",
  raid_none_alert: "<b>The SSD cache has a single copy</b> (no mirror): if the SSD fails, data waiting to be written to the drives is lost. A pause makes that data wait longer.",
  q_protected: "Suspended: cache SSD missing", then_protect: "then the cache is kept empty (an SSD is missing)", last_protect: " — cache kept empty (an SSD is missing)",
  flush_help_protect: "The flush writes everything to the drives at full speed, then the cache is kept empty while an SSD is missing.",
  m_cancel_protect: "Data already written stays written. The rest keeps being copied, because a cache SSD is missing.",
  t_hdd: "Hard drive writes", t_hdd_sub: "per minute and per drive", per_min: "/min",
  c_hdd: "Hard drive activity · last 30 minutes", c_hdd_sub: "writes per minute and per drive, 1 min average", chart_hdd_label: "Hard drive writes per minute over time",
  th_disk: "Drive", th_writes: "Writes/min", th_reads: "Reads/min", th_flushes: "Syncs/min", h_volume: "This volume (through bcache)",
  h_flush: "<b>Flush running</b>: this activity is normal and will stop at the end.",
  h_quiet: "<b>The drives are almost idle.</b>",
  h_other: "<b>The drives are working, but not for this volume</b>: UGOS system, another volume, or a RAID check.",
  h_direct: "<b>Writeback is paused, the activity comes from somewhere else</b>: files read outside the cache, or large writes sent straight to the drives.",
  h_trickle: "<b>Writeback is running</b>: bcache copies dirty data drop by drop, on top of the apps that use the drives.",
  h_access: "<b>Apps are using the drives</b>: files read outside the cache, or large writes sent straight to them.",
  h_note: "One write on a RAID5 volume means several reads and writes on the drives. Syncs write no data, but every drive receives them.",
  h_unknown: "Hard drives of this volume not found.",
  orig_manual: "Manual flush", orig_schedule_start: "Quiet hours start", orig_schedule_end: "Quiet hours end",
  orig_safety: "Safety threshold reached", orig_schedule_off: "Quiet hours disabled", orig_degraded: "Cache SSD failure", orig_interval: "Periodic flush", orig_interval_start: "Daytime pause",
  // device page
  disks: "Drives", cache: "cache",
  paused_alert: "<b>Writeback paused</b> (quiet hours until {end}): the hard drives stay idle, writes accumulate on the SSD. Immediate flush if they reach {gb} GB.",
  settings_btn: "Settings",
  wp0_alert: "<b>writeback_percent is 0</b> outside a flush: the cache constantly copies to the drives and barely absorbs writes anymore.",
  restore_btn: "Set back to {wp}%",
  mode_alert: "<b>The cache is not in read-write mode — {mode}</b>: this tool is designed and tested for a read-write (writeback) SSD cache on a UGREEN DXP NAS. Flush and quiet hours have no effect in this mode.",
  inconsistent_alert: "<b>Inconsistent state</b>: check the cache in the UGOS Storage Manager before doing anything.",
  flushing: "Flush running", remaining: "— {cur} left out of {start}", cancel: "Cancel",
  then_pause: "then writeback paused (quiet hours)", then_restore: "writeback_percent will be set back to {wp}%",
  since: "since {d}", rate: "rate {r}", eta: "estimated end in {d}",
  last_done: "Last flush finished", last_cancelled: "Last flush cancelled", last_error: "Last flush failed",
  last_line: "{lbl}{why} at {t} (took {d})", last_pause: " — writeback paused (quiet hours)", last_restore: " — writeback_percent set back to {wp}%",
  nothing: "No dirty data", dirty_line: "{size} waiting to be written to the drives",
  flush_help_pause: "The flush writes everything to the drives at full speed, then writeback is paused again.",
  flush_help: "The flush sets writeback_percent to 0 until the cache is almost empty, then restores the current value.",
  flush_btn: "Flush cache",
  t_dirty: "Dirty data", t_hit5: "Hit ratio · 5 min", t_hit_sub: "1 h: {h} · 24 h: {d}", t_hittot: "Hit ratio · total",
  t_hits: "{n} hits", t_rate: "Writeback rate", t_wp_sub: "dirty data threshold", t_avail: "Cache available",
  c_flush: "Cache flush", c_chart: "Dirty data · last 30 minutes", c_chart_sub: "sampled every 5 s",
  c_stats: "Cache statistics", c_stats_sub: "bypass = requests sent straight to the drives (e.g. sequential reads)",
  th_period: "Period", th_ratio: "Hit ratio", th_hits: "Hits", th_misses: "Misses", th_bhits: "Bypass hits",
  th_bmisses: "Bypass misses", th_bypassed: "Bypassed volume",
  p_5m: "5 minutes", p_1h: "1 hour", p_24h: "24 hours", p_total: "Since boot",
  c_params: "Settings", k_mode: "Cache mode", k_running: "Writeback running", yes: "Yes", no: "No",
  k_seq: "Sequential cutoff", k_size: "Volume size", apply: "Apply",
  wp_paused_note: "While paused, writeback_percent stays at 0 on the NAS. The value above will be applied at the end of quiet hours.",
  wp_help: "<b>writeback_percent</b>: share of the cache (in %) that may hold dirty data before bcache speeds up writing it back to the drives. Higher = the SSD absorbs more writes and the drives work less, but more data only exists on the SSD. 10% is a good compromise; 40% is the maximum accepted by the kernel.",
  reboot_note: "Settings made here do not survive a NAS reboot: UGOS applies its own configuration again.",
  dev_error: "Read error: {e}", no_dev: "<b>No bcache device found.</b><br><span class=\"small\">Check that /sys is visible in the container and that the SSD cache is enabled in UGOS.</span>",
  collecting: "Collecting data…", chart_label: "Dirty data over time",
  // dialogs
  m_flush_title: "Flush the cache of {dev}?",
  m_flush_1: "<b>{size}</b> of data will be copied from the SSD to the hard drives.",
  m_flush_2: "writeback_percent is set to 0 during the operation, {after}. The drives will be busier, but the NAS stays usable.",
  m_after_pause: "then writeback is paused again (quiet hours)", m_after_restore: "then automatically goes back to <b>{wp}%</b>",
  m_cancel_title: "Cancel the flush?", m_cancel_pause: "Data already written stays written. Writeback is paused right away (quiet hours).",
  m_cancel_restore: "Data already written stays written. writeback_percent goes back to {wp}%.", m_cancel_btn: "Cancel flush",
  wp_range: "Value between 1 and 40",
  // documentation
  d_title: "Documentation", d_sub: "What this tool can change on the NAS, how to check it and how to undo it",
  d_state: "Current state",
},

fr: {
  locale: "fr-FR", dec: ",", units: ["o","Ko","Mo","Go","To","Po"], dunits: ["o","Ko","Mo","Go","To"], pct: "{v} %",
  app_title: "Cache SSD", login_title: "Connexion - Cache SSD", page_title: "Cache SSD - bcache monitor",
  connected: "Connecté", disconnected: "Déconnecté", logout: "Déconnexion", logout_title: "Se déconnecter",
  demo: "Démo", read_only: "Lecture seule", side_volumes: "Volumes en cache", loading: "Chargement…",
  net_error: "Erreur réseau", err_status: "Erreur {s}", server_down: "Serveur injoignable.",
  login_sub: "Connectez-vous pour continuer", login_user: "Utilisateur", login_pw: "Mot de passe",
  login_remember: "Rester connecté 30 jours", login_btn: "Se connecter",
  nav_quiet: "Plage silencieuse", nav_security: "Sécurité", nav_docs: "Documentation",
  sub_disabled: "Désactivée", sub_paused: "En pause jusqu'à {end}", sub_window: "{start} → {end}",
  sub_pw_change: "À changer", sub_pw: "Mot de passe", sub_check: "À vérifier", sub_docs: "Guide et réglages",
  sub_flushing: "Vidage en cours…", sub_paused_dev: "En pause (silence)",
  st_clean: "Propre", st_dirty: "Données en attente", st_inconsistent: "Incohérent", st_nocache: "Sans cache", st_unknown: "Inconnu",
  mode_writeback: "Lecture-écriture (writeback)", mode_writethrough: "Lecture seule (writethrough)",
  mode_writearound: "Writearound", mode_none: "Désactivé",
  sec_title: "Sécurité", sec_sub: "Accès à l'interface",
  src_file: "défini dans l'interface", src_env: "mot de passe initial du stack (BCM_PASSWORD)", src_generated: "généré au premier démarrage", src_damaged: "fichier abîmé (voir les journaux du conteneur)",
  sec_warn: "Le mot de passe actuel est le <b>{src}</b>. Remplacez-le par le vôtre.",
  account: "Compte", user: "Utilisateur", pw_source: "Origine du mot de passe", auth_off: "Authentification désactivée (démo)",
  change_pw: "Changer le mot de passe", cur_pw: "Mot de passe actuel", new_pw: "Nouveau mot de passe", confirm_pw: "Confirmation",
  pw_help: "Au moins {n} caractères. Le mot de passe est stocké haché (PBKDF2) dans /data ; il remplace celui du stack. Les autres sessions ouvertes seront déconnectées.",
  save: "Enregistrer", min_chars: "Au moins {n} caractères", pw_mismatch: "La confirmation ne correspond pas",
  hidden_mounts: "Montages de l'hôte non visibles{err}. Ajoutez <code>pid: host</code> au stack du conteneur (voir Documentation).",
  mount: "Montage {mp}", svc: "Service noatime permanent", svc_ok: "Installé et activé",
  svc_disabled: "Installé mais désactivé", svc_absent: "Non installé", unknown: "Inconnu", bitmap: "Bitmap RAID {md} · time_base",
  relatime_note: "En <b>relatime</b>, lire un fichier peut réécrire sa date d'accès : des écritures de métadonnées en plus, qui finissent sur les disques. ",
  relatime_docs: "Pour passer en noatime : section 1 ci-dessous (« Installer »).", relatime_link: "La procédure pour passer en noatime est dans la Documentation.",
  sys_title: "Optimisations du système", copy: "Copier", copied: "Copié ✓", copy_fail: "Échec",
  q_title: "Plage silencieuse", q_sub: "Mettre en pause la recopie du cache vers les disques durs à certaines heures",
  q_settings: "Réglages", q_enable: "Activer la plage silencieuse", q_start: "Début", q_end: "Fin", q_threshold: "Seuil de sécurité (Go)",
  q_ro: "Indisponible en mode lecture seule.", q_state: "État", live: "mis à jour en direct",
  q_now: "Heure du NAS", q_window: "Plage", q_in: "En cours", q_out: "Hors plage",
  q_flushing: "Vidage en cours", q_paused: "Recopie en pause", q_stopped: "Recopie arrêtée (hors planning)", q_normal: "Fonctionnement normal",
  q_dirty: "En attente sur le SSD", q_limit: " / seuil {gb} Go", q_log: "Journal", q_nolog: "Aucun évènement pour l'instant.",
  q_how: "Comment ça marche", q_invalid: "Seuil invalide",
  q_same: "Même plage tous les jours", q_day: "Jour", q_bad_time: "Heure invalide",
  q_week_hint: "Une plage qui finit après minuit appartient au jour où elle commence : vendredi 21:00 → 06:00 dure jusqu'au samedi matin. Décochez un jour pour garder le fonctionnement normal cette nuit-là.",
  sub_today_off: "Pas de plage aujourd'hui",
  by: "par", license: "licence MIT",
  q_daytime: "En journée (hors plage silencieuse)", q_day_normal: "Fonctionnement normal (bcache recopie au compte-gouttes : grattage régulier)",
  q_day_interval: "Recopie en pause, vidage toutes les", q_hours: "heure(s)", q_bad_interval: "Intervalle invalide (1 à 24 heures)",
  q_day_hint: "La journée aussi est en pause : les disques restent au repos, sauf un court vidage à chaque intervalle (et au seuil de sécurité). La nuit commence toujours avec un cache vide.",
  q_out_interval: "Journée : vidage toutes les {h} h", q_next: "prochain vidage vers {at}", sub_interval: "En pause · vidage toutes les {h} h",
  paused_alert_interval: "<b>Recopie en pause</b> (journée : vidage toutes les {h} h, prochain vers {at}) : les disques durs restent au repos, les écritures s'accumulent sur le SSD. Vidage immédiat si elles atteignent {gb} Go.",
  q_auto: "Seuil de sécurité automatique (conseillé)",
  q_reco: "Conseillé : {gb} Go, soit {pct} % du cache SSD ({size}).",
  q_reco_warn: "Plus haut que les {gb} Go conseillés : le cache risque de se remplir de données en attente avant le vidage de sécurité, et les écritures ralentiraient.",
  q_reco_unknown: "Taille du cache inconnue : pas de conseil.",
  q_reco_each: "Chaque volume utilise le seuil de son propre cache (Go) : {list}.",
  day0: "Lundi", day1: "Mardi", day2: "Mercredi", day3: "Jeudi", day4: "Vendredi", day5: "Samedi", day6: "Dimanche",
  q_how_html: `<p>Hors plage, bcache recopie les données en attente au compte-gouttes (quelques Ko/s) : une petite écriture toutes les 2 à 3 secondes, qu'un RAID5 transforme en mouvements de têtes sur tous les disques. C'est le grattage régulier.</p>
      <ul>
        <li><b>Au début de la plage</b> : vidage rapide du cache (quelques minutes de bruit), puis pause de la recopie. Les nouvelles écritures restent sur le SSD.</li>
        <li><b>Pendant la plage</b> : si les données en attente atteignent le seuil de sécurité, vidage immédiat, puis nouvelle pause. En mode automatique, le seuil vaut 12,5 % du cache SSD (50 Go pour un cache de 400 Go).</li>
        <li><b>À la fin de la plage</b> : vidage rapide, puis retour au fonctionnement normal.</li>
        <li>La plage peut être la même tous les jours, ou réglée jour par jour (un jour peut aussi être désactivé).</li>
        <li><b>En journée</b> : fonctionnement normal, ou recopie aussi en pause avec un court vidage toutes les N heures. Dans les deux cas, chaque nuit commence avec un cache vide.</li>
        <li>Après un redémarrage du conteneur ou du NAS, le planning se remet de lui-même dans le bon état (après un arrêt court, moins de 15 minutes, la pause reprend sans vidage). Le bouton « Vider le cache » reste utilisable pendant la plage.</li>
      </ul>
      <p>Pendant la pause, les données en attente n'existent que sur le cache SSD (comme en temps normal, mais plus longtemps) : utilisez un cache en miroir (RAID 1). Le réglage est enregistré dans <code>/data/schedule.json</code>.</p>`,
  // notifications
  nav_notify: "Notifications", sub_n_fail: "Échec d'envoi", sub_n_off: "Désactivées",
  n_title: "Notifications", n_sub: "Être prévenu quand le cache demande votre attention, sans ouvrir cette page", n_state: "État actuel",
  n_service: "Service", n_server: "Serveur", n_last: "Dernier message", n_ok: "Envoyé",
  n_t_off: "Aucun", n_t_email: "Email (SMTP)", n_t_discord: "Discord", n_t_webhook: "Webhook (Home Assistant…)",
  n_url: "Adresse", n_keep: "Laisser vide pour garder l'actuel", n_need_url: "Saisissez une adresse", n_test: "Envoyer un test",
  n_host: "Serveur SMTP", n_security: "Chiffrement", n_sec_ssl: "SSL/TLS (port 465)", n_sec_starttls: "STARTTLS (port 587)", n_sec_none: "Aucun (port 25)",
  n_port: "Port", n_user: "Utilisateur", n_pass: "Mot de passe", n_from: "Expéditeur", n_from_ph: "Vide : l'utilisateur", n_to: "Destinataire",
  n_help_email: "Plusieurs destinataires : séparez-les par des virgules. Gmail, Outlook ou iCloud demandent souvent un « mot de passe d'application », créé dans les réglages de votre compte, à la place du mot de passe habituel. Laissez l'utilisateur vide si votre serveur ne demande pas de connexion.",
  n_clear: "Sans chiffrement, le mot de passe et les messages peuvent être lus sur le réseau. À réserver à un serveur de votre propre réseau.",
  n_help_discord: "Dans Discord : paramètres du salon → Intégrations → Webhooks → Nouveau webhook → Copier l'URL du webhook.",
  n_help_webhook: "Le message est envoyé en JSON (POST) avec ces champs : title, message, device, event, level (info, warning, critical) et time.",
  n_ha: "Exemple d'automatisation Home Assistant. L'adresse est alors http://IP-DE-HOME-ASSISTANT:8123/api/webhook/ suivie de votre webhook_id.",
  n_when: "Quand un message est envoyé",
  n_when_html: `<ul>
        <li><b>Un SSD du cache manque</b>, puis quand le RAID est réparé.</li>
        <li><b>Le seuil de sécurité est atteint</b> (un message par heure au plus).</li>
        <li><b>Un vidage échoue</b>, ou dure encore après 2 heures.</li>
        <li><b>La plage silencieuse ne peut pas être appliquée</b> (un message toutes les 6 heures au plus).</li>
      </ul>
      <p>Les vidages normaux n'envoient rien. Si le serveur ne répond pas, deux autres essais suivent, après 30 secondes puis 5 minutes.</p>
      <p>Les réglages sont enregistrés dans <code>/data/notify.json</code>. L'application doit pouvoir relire le mot de passe, il n'est donc pas haché : protégez ce dossier et préférez un mot de passe d'application. Il n'est plus jamais affiché ici, pas plus que l'adresse d'un webhook. Si le conteneur lui-même est arrêté, aucun message ne peut partir.</p>`,
  monitor_alert: "<b>La surveillance est bloquée</b> : plus rien ne contrôle le seuil de sécurité. Redémarrez le conteneur.",
  // RAID du cache et activité des disques durs
  t_raid: "SSD du cache", raid_ok: "Sain", raid_degraded: "Dégradé", raid_none: "Sans copie", raid_count: "{ok} sur {n}", sub_raid: "SSD du cache en panne",
  raid_alert: "<b>Un SSD du cache de {dev} manque</b> (RAID {md} : {ok} sur {n}) : les données en attente d'écriture sur les disques n'ont plus de copie. Vérifiez les SSD dans le Gestionnaire de stockage d'UGOS.",
  raid_rebuild: "Reconstruction en cours.",
  raid_protect: "La plage silencieuse est suspendue et le cache est gardé aussi vide que possible jusqu'à la réparation du RAID : il est normal d'entendre davantage les disques.",
  raid_flush_now: "Videz le cache maintenant pour mettre ces données à l'abri.",
  raid_none_alert: "<b>Le cache SSD n'a qu'un seul exemplaire</b> (pas de miroir) : si le SSD tombe en panne, les données en attente sont perdues. Une pause les fait attendre plus longtemps.",
  q_protected: "Suspendue : un SSD du cache manque", then_protect: "puis cache gardé vide (un SSD manque)", last_protect: " — cache gardé vide (un SSD manque)",
  flush_help_protect: "Le vidage écrit tout sur les disques à pleine vitesse, puis le cache est gardé vide tant qu'un SSD manque.",
  m_cancel_protect: "Ce qui est déjà écrit le reste. La suite continue d'être recopiée, car un SSD du cache manque.",
  t_hdd: "Écritures disques durs", t_hdd_sub: "par minute et par disque", per_min: "/min",
  c_hdd: "Activité des disques durs · 30 dernières minutes", c_hdd_sub: "écritures par minute et par disque, moyenne sur 1 min", chart_hdd_label: "Écritures par minute sur les disques durs dans le temps",
  th_disk: "Disque", th_writes: "Écritures/min", th_reads: "Lectures/min", th_flushes: "Synchros/min", h_volume: "Ce volume (via bcache)",
  h_flush: "<b>Vidage en cours</b> : cette activité est normale et s'arrêtera à la fin.",
  h_quiet: "<b>Les disques sont presque au repos.</b>",
  h_other: "<b>Les disques travaillent, mais pas pour ce volume</b> : système UGOS, autre volume ou vérification du RAID.",
  h_direct: "<b>La recopie est en pause, l'activité vient d'ailleurs</b> : fichiers lus hors du cache, ou grosses écritures envoyées directement aux disques.",
  h_trickle: "<b>La recopie est active</b> : bcache copie les données en attente au compte-gouttes, en plus des applications qui utilisent les disques.",
  h_access: "<b>Des applications utilisent les disques</b> : fichiers lus hors du cache, ou grosses écritures envoyées directement aux disques.",
  h_note: "Une écriture sur un volume en RAID5 demande plusieurs lectures et écritures sur les disques. Les synchros n'écrivent pas de données, mais chaque disque les reçoit.",
  h_unknown: "Disques durs de ce volume introuvables.",
  orig_manual: "Vidage manuel", orig_schedule_start: "Début de la plage silencieuse", orig_schedule_end: "Fin de la plage silencieuse",
  orig_safety: "Seuil de sécurité atteint", orig_schedule_off: "Plage silencieuse désactivée", orig_degraded: "SSD du cache en panne", orig_interval: "Vidage périodique", orig_interval_start: "Pause de journée",
  disks: "Disques", cache: "cache",
  paused_alert: "<b>Recopie en pause</b> (plage silencieuse jusqu'à {end}) : les disques durs restent au repos, les écritures s'accumulent sur le SSD. Vidage immédiat si elles atteignent {gb} Go.",
  settings_btn: "Réglages",
  wp0_alert: "<b>writeback_percent est à 0</b> hors vidage : le cache recopie en permanence vers les disques et n'absorbe presque plus les écritures.",
  restore_btn: "Remettre à {wp} %",
  mode_alert: "<b>Le cache n'est pas en lecture-écriture — {mode}</b> : cet outil est prévu et testé pour un cache SSD en lecture-écriture (writeback) sur un NAS UGREEN de la gamme DXP. Le vidage et la plage silencieuse n'ont pas d'effet dans ce mode.",
  inconsistent_alert: "<b>État incohérent</b> : vérifiez le cache dans le Gestionnaire de stockage d'UGOS avant toute action.",
  flushing: "Vidage en cours", remaining: "— {cur} restants sur {start}", cancel: "Annuler",
  then_pause: "puis pause de la recopie (plage silencieuse)", then_restore: "writeback_percent sera remis à {wp} %",
  since: "depuis {d}", rate: "débit {r}", eta: "fin estimée dans {d}",
  last_done: "Dernier vidage terminé", last_cancelled: "Dernier vidage annulé", last_error: "Dernier vidage en erreur",
  last_line: "{lbl}{why} à {t} (durée {d})", last_pause: " — recopie mise en pause (plage silencieuse)", last_restore: " — writeback_percent remis à {wp} %",
  nothing: "Aucune donnée en attente", dirty_line: "{size} en attente d'écriture sur les disques",
  flush_help_pause: "Le vidage recopie tout sur les disques à pleine vitesse, puis la recopie se remet en pause.",
  flush_help: "Le vidage passe writeback_percent à 0 jusqu'à ce que le cache soit presque vide, puis restaure la valeur actuelle.",
  flush_btn: "Vider le cache",
  t_dirty: "Données en attente", t_hit5: "Taux de succès · 5 min", t_hit_sub: "1 h : {h} · 24 h : {d}", t_hittot: "Taux de succès · total",
  t_hits: "{n} succès", t_rate: "Débit de recopie", t_wp_sub: "seuil de données en attente", t_avail: "Cache disponible",
  c_flush: "Vidage du cache", c_chart: "Données en attente · 30 dernières minutes", c_chart_sub: "échantillon toutes les 5 s",
  c_stats: "Statistiques du cache", c_stats_sub: "bypass = accès envoyés directement aux disques (ex. lectures séquentielles)",
  th_period: "Période", th_ratio: "Taux de succès", th_hits: "Succès", th_misses: "Échecs", th_bhits: "Bypass succès",
  th_bmisses: "Bypass échecs", th_bypassed: "Volume contourné",
  p_5m: "5 minutes", p_1h: "1 heure", p_24h: "24 heures", p_total: "Depuis le démarrage",
  c_params: "Paramètres", k_mode: "Mode du cache", k_running: "Recopie active", yes: "Oui", no: "Non",
  k_seq: "Seuil séquentiel", k_size: "Taille du volume", apply: "Appliquer",
  wp_paused_note: "Pendant la pause, writeback_percent reste à 0 sur le NAS. La valeur ci-dessus sera appliquée à la fin de la plage silencieuse.",
  wp_help: "<b>writeback_percent</b> : part du cache (en %) qui peut contenir des données en attente avant que bcache accélère leur recopie sur les disques. Plus haut = le SSD absorbe plus d'écritures et les disques travaillent moins, mais plus de données n'existent que sur le SSD. 10 % est un bon compromis ; 40 % est le maximum accepté par le noyau.",
  reboot_note: "Les réglages faits ici ne survivent pas à un redémarrage du NAS : UGOS réapplique sa propre configuration.",
  dev_error: "Erreur de lecture : {e}", no_dev: "<b>Aucun volume bcache détecté.</b><br><span class=\"small\">Vérifiez que /sys est bien visible dans le conteneur et que le cache SSD est actif dans UGOS.</span>",
  collecting: "Collecte des données…", chart_label: "Évolution des données en attente",
  m_flush_title: "Vider le cache de {dev} ?",
  m_flush_1: "<b>{size}</b> de données vont être recopiées du SSD vers les disques durs.",
  m_flush_2: "writeback_percent passe à 0 pendant l'opération, {after}. Les disques seront plus sollicités, mais le NAS reste utilisable.",
  m_after_pause: "puis la recopie se remet en pause (plage silencieuse)", m_after_restore: "puis revient automatiquement à <b>{wp} %</b>",
  m_cancel_title: "Annuler le vidage ?", m_cancel_pause: "Les données déjà recopiées le restent. La recopie est mise en pause tout de suite (plage silencieuse).",
  m_cancel_restore: "Les données déjà recopiées le restent. writeback_percent revient à {wp} %.", m_cancel_btn: "Annuler le vidage",
  wp_range: "Valeur entre 1 et 40",
  d_title: "Documentation", d_sub: "Ce que cet outil peut modifier sur le NAS, comment le vérifier et comment l'annuler",
  d_state: "État actuel",
},
};

/* ---- documentation pages (one per language). h.cmd(text) renders a command with a Copy button. */
const NOATIME_INSTALL = `sudo tee /etc/systemd/system/volume1-noatime.service >/dev/null <<'EOF'
[Unit]
Description=Remount /volume1 and /home with noatime (fewer writes to the HDDs)
After=local-fs.target

[Service]
Type=oneshot
# UGOS mounts its volumes late: wait up to 5 min for /volume1 and /home
ExecStart=/bin/sh -c 'for i in $(seq 1 60); do mountpoint -q /volume1 && mountpoint -q /home && break; sleep 5; done; mount -o remount,noatime /volume1; mountpoint -q /home && mount -o remount,noatime /home'
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now volume1-noatime.service
mount | grep bcache`;

const NOATIME_REMOVE = `sudo systemctl disable --now volume1-noatime.service
sudo rm /etc/systemd/system/volume1-noatime.service
sudo systemctl daemon-reload
sudo mount -o remount,relatime /volume1
sudo mount -o remount,relatime /home`;

const BCACHE_RESET = `echo 10 | sudo tee /sys/block/bcache0/bcache/writeback_percent
echo 1  | sudo tee /sys/block/bcache0/bcache/writeback_running`;

const DISK_LOOP = `prev=""; for i in $(seq 31); do
  cur=$(awk '$3 ~ /^sd[a-z]$/ {print $3, $4+$8}' /proc/diskstats | sort)
  [ -n "$prev" ] && echo "$(date +%T)  $(paste -d' ' <(echo "$prev") <(echo "$cur") | awk '{printf "%s:%-4d ", $1, $4-$2}')"
  prev="$cur"; sleep 1
done`;

const TRACE_WRITES = `sudo sh -c '
T=/sys/kernel/tracing; [ -e $T/trace_pipe ] || mount -t tracefs nodev $T
echo 1 > $T/events/block/block_bio_queue/enable
timeout 15 cat $T/trace_pipe > /root/bcm-trace.txt
echo 0 > $T/events/block/block_bio_queue/enable
grep -E "block_bio_queue: [0-9]+,[0-9]+ [A-Z]*W" /root/bcm-trace.txt \\
 | sed -E "s/.*block_bio_queue: ([0-9]+,[0-9]+) .*(\\[[^]]*\\])$/\\1 \\2/" | sort | uniq -c | sort -rn | head -20
rm -f /root/bcm-trace.txt'
cat /proc/partitions   # major,minor -> device name`;

const DOCS = {
en: h => `
  <div class="card"><header><h4>1. Mount the volumes with noatime</h4><span class="badge">optional · persistent</span></header><div class="body">
    <p><b>What:</b> UGOS mounts its Btrfs volumes with <code>relatime</code>: reading a file can rewrite its access time. With <code>noatime</code>, reads no longer cause writes.</p>
    <p><b>Why:</b> fewer metadata writes, so less wear on the SSD cache and less dirty data to copy to the hard drives later. No known drawback on a NAS (hardly any application relies on access times).</p>
    <p><b>How:</b> a small systemd service remounts the volumes with noatime at every boot. The status above shows whether it is installed. <b>A UGOS update may remove it</b>: the status then shows “Not installed”. The example handles <code>/volume1</code> and <code>/home</code>; adapt it to your volumes.</p>
    <h4>Check</h4>${h.cmd("mount | grep bcache")}
    <h4>Install</h4>${h.cmd(NOATIME_INSTALL)}
    <h4>Undo (back to relatime)</h4>${h.cmd(NOATIME_REMOVE)}
  </div></div>

  <div class="card"><header><h4>2. bcache settings changed from this interface</h4><span class="badge">temporary</span></header><div class="body">
    <p><b>What:</b> the flush, <code>writeback_percent</code> and quiet hours write to <code>/sys/block/bcacheN/bcache/</code>. Nothing is persistent: on reboot, UGOS applies its own values again.</p>
    <h4>Restore the defaults without rebooting (replace bcache0 if needed)</h4>${h.cmd(BCACHE_RESET)}
  </div></div>

  <div class="card"><header><h4>3. Quiet hours (hard drive noise)</h4><span class="badge">optional</span></header><div class="body">
    <p><b>Where the noise comes from:</b> outside a flush, bcache copies dirty data to the drives at its minimum rate (about 4 KB/s): one small write every 2-3 seconds. On a RAID5, each small write means reading and rewriting parity, so every drive seeks. Measured on a 5-drive RAID5: with the cache flushed and writeback paused, the drives go from several writes per second to a few per minute.</p>
    <p><b>What:</b> the <b>Quiet hours</b> page pauses writeback (<code>writeback_running=0</code>) at set times, with a fast flush at the start and at the end, and an immediate flush above the safety threshold.</p>
    <h4>Disable</h4><p>Uncheck “Enable quiet hours” and save: if writeback is paused, the container flushes the cache and goes back to normal. Stopping the container also puts writeback back to normal. Only a brutal stop (<code>docker kill</code>, crash) can leave it paused: start the container again, or restore it by hand:</p>
    ${h.cmd(BCACHE_RESET)}
    <p><b>If a cache SSD fails:</b> with quiet hours enabled, the cache is flushed at once, the pause is refused and <code>writeback_percent</code> stays at 0 until the RAID is repaired. Everything then goes back to normal by itself. To check the RAID (<code>[UU]</code> = both SSDs are there, <code>[U_]</code> = one is missing):</p>
    ${h.cmd("cat /proc/mdstat")}
    <h4>Leads that did not help (for reference)</h4>
    <p>A longer RAID bitmap delay (<code>/sys/block/mdN/md/bitmap/time_base</code>, 5 → 60 s) made no difference. noatime reduces the amount of writes but not the trickle itself.</p>
  </div></div>

  <div class="card"><header><h4>4. This container (bcache-monitor)</h4></header><div class="body">
    <ul>
      <li><b>Privileges:</b> <code>privileged: true</code> to write to <code>/sys</code> (flush, writeback_percent, quiet hours) and <code>pid: host</code> to read the host's mounts, services and time zone (this page). Read-only version: remove <code>privileged</code> and set <code>BCM_READ_ONLY: "1"</code>.</li>
      <li><b>It changes nothing persistent</b> on the NAS: only temporary values in <code>/sys</code> (sections 2 and 3).</li>
      <li><b>Its data</b> lives in the <code>data</code> folder next to the stack: hashed password, sessions, quiet hours and notification settings, event log, and the values to put back after a restart.</li>
      <li><b>Keep it on your local network</b>: never expose it to the Internet (use a VPN for remote access).</li>
    </ul>
    <h4>Lost password</h4>
    <p>Delete <code>data/credentials.json</code> in the stack folder, then restart the container: the <code>BCM_PASSWORD</code> of the stack applies again.</p>
    <h4>Uninstall</h4>
    <p>Delete the stack (Portainer or UGOS Docker), then the stack folder. If quiet hours had paused writeback, see section 3.</p>
  </div></div>

  <div class="card"><header><h4>Diagnostics</h4></header><div class="body">
    <h4>Hard drive activity, second by second (30 s)</h4>
    <p>Operations per second on each drive. Run it while you hear the drives: zeros during the noise point to activity inside the drives, not from the NAS.</p>
    ${h.cmd(DISK_LOOP)}
    <h4>Who writes, and where (15 s)</h4>
    <p>Kernel trace of every write: count per device (major,minor) and process. Writes to the backing device issued by a <code>kworker</code> at a steady pace are bcache writeback.</p>
    ${h.cmd(TRACE_WRITES)}
    <h4>bcache writeback details</h4>${h.cmd("cat /sys/block/bcache0/bcache/writeback_rate_debug")}
  </div></div>`,

fr: h => `
  <div class="card"><header><h4>1. Monter les volumes en noatime</h4><span class="badge">optionnel · permanent</span></header><div class="body">
    <p><b>Quoi :</b> UGOS monte ses volumes Btrfs en <code>relatime</code> : lire un fichier peut réécrire sa date de dernier accès. En <code>noatime</code>, une lecture ne provoque plus d'écriture.</p>
    <p><b>Pourquoi :</b> moins d'écritures de métadonnées, donc moins d'usure du cache SSD et moins de données à recopier ensuite sur les disques durs. Aucun inconvénient connu sur un NAS (presque aucune application ne se sert de la date d'accès).</p>
    <p><b>Comment :</b> un petit service systemd remonte les volumes en noatime à chaque démarrage. L'état ci-dessus indique s'il est installé. <b>Une mise à jour d'UGOS peut le supprimer</b> : l'état affiche alors « Non installé ». L'exemple traite <code>/volume1</code> et <code>/home</code> ; adaptez-le à vos volumes.</p>
    <h4>Vérifier</h4>${h.cmd("mount | grep bcache")}
    <h4>Installer</h4>${h.cmd(NOATIME_INSTALL)}
    <h4>Annuler (revenir à relatime)</h4>${h.cmd(NOATIME_REMOVE)}
  </div></div>

  <div class="card"><header><h4>2. Réglages bcache faits depuis cette interface</h4><span class="badge">temporaire</span></header><div class="body">
    <p><b>Quoi :</b> le vidage, <code>writeback_percent</code> et la plage silencieuse écrivent dans <code>/sys/block/bcacheN/bcache/</code>. Rien n'est permanent : au redémarrage du NAS, UGOS remet ses propres valeurs.</p>
    <h4>Remettre les valeurs par défaut sans redémarrer (remplacez bcache0 si besoin)</h4>${h.cmd(BCACHE_RESET)}
  </div></div>

  <div class="card"><header><h4>3. Plage silencieuse (bruit des disques)</h4><span class="badge">optionnel</span></header><div class="body">
    <p><b>D'où vient le bruit :</b> hors vidage, bcache recopie les données en attente vers les disques à sa vitesse minimale (environ 4 Ko/s) : une petite écriture toutes les 2 à 3 secondes. Sur un RAID5, chaque petite écriture oblige à relire et réécrire la parité, donc tous les disques bougent leurs têtes. Mesuré sur un RAID5 de 5 disques : cache vidé et recopie en pause, les disques passent de plusieurs écritures par seconde à quelques-unes par minute.</p>
    <p><b>Quoi :</b> la page <b>Plage silencieuse</b> met la recopie en pause (<code>writeback_running=0</code>) aux heures choisies, avec un vidage rapide au début et à la fin, et un vidage immédiat au-delà du seuil de sécurité.</p>
    <h4>Désactiver</h4><p>Décocher « Activer la plage silencieuse » puis Enregistrer : si la recopie est en pause, le conteneur vide le cache et remet le fonctionnement normal. Arrêter le conteneur remet aussi la recopie en fonctionnement normal. Seul un arrêt brutal (<code>docker kill</code>, plantage) peut la laisser en pause : relancer le conteneur, ou remettre à la main :</p>
    ${h.cmd(BCACHE_RESET)}
    <p><b>Si un SSD du cache tombe en panne :</b> plage silencieuse activée, le cache est vidé tout de suite, la pause est refusée et <code>writeback_percent</code> reste à 0 jusqu'à la réparation du RAID. Tout revient ensuite à la normale. Pour vérifier le RAID (<code>[UU]</code> = les deux SSD sont là, <code>[U_]</code> = il en manque un) :</p>
    ${h.cmd("cat /proc/mdstat")}
    <h4>Pistes sans effet (pour mémoire)</h4>
    <p>Allonger le délai du bitmap RAID (<code>/sys/block/mdN/md/bitmap/time_base</code>, 5 → 60 s) n'a rien changé. noatime réduit la quantité d'écritures, mais pas le goutte-à-goutte lui-même.</p>
  </div></div>

  <div class="card"><header><h4>4. Ce conteneur (bcache-monitor)</h4></header><div class="body">
    <ul>
      <li><b>Droits :</b> <code>privileged: true</code> pour écrire dans <code>/sys</code> (vidage, writeback_percent, plage silencieuse) et <code>pid: host</code> pour lire les montages, services et fuseau horaire de l'hôte (cette page). Version lecture seule : retirer <code>privileged</code> et mettre <code>BCM_READ_ONLY: "1"</code>.</li>
      <li><b>Il ne modifie rien de façon permanente</b> sur le NAS : seulement des valeurs temporaires dans <code>/sys</code> (sections 2 et 3).</li>
      <li><b>Ses données</b> sont dans le dossier <code>data</code> à côté du stack : mot de passe haché, sessions, réglages de la plage silencieuse et des notifications, journal, et valeurs à remettre après un redémarrage.</li>
      <li><b>Gardez-le sur votre réseau local</b> : ne l'exposez jamais sur Internet (passez par un VPN pour un accès à distance).</li>
    </ul>
    <h4>Mot de passe perdu</h4>
    <p>Supprimer <code>data/credentials.json</code> dans le dossier du stack, puis redémarrer le conteneur : le <code>BCM_PASSWORD</code> du stack s'applique de nouveau.</p>
    <h4>Désinstaller</h4>
    <p>Supprimer le stack (Portainer ou Docker d'UGOS), puis le dossier du stack. Si la plage silencieuse avait mis la recopie en pause, voir la section 3.</p>
  </div></div>

  <div class="card"><header><h4>Diagnostic</h4></header><div class="body">
    <h4>Activité des disques durs seconde par seconde (30 s)</h4>
    <p>Nombre d'opérations par seconde sur chaque disque. À lancer pendant qu'on entend les disques : des 0 pendant le bruit indiquent une activité interne des disques, pas du NAS.</p>
    ${h.cmd(DISK_LOOP)}
    <h4>Qui écrit, et où (15 s)</h4>
    <p>Trace noyau de toutes les écritures : nombre par périphérique (majeur,mineur) et par processus. Des écritures régulières d'un <code>kworker</code> sur le périphérique sous bcache correspondent à la recopie de bcache.</p>
    ${h.cmd(TRACE_WRITES)}
    <h4>Détails de la recopie bcache</h4>${h.cmd("cat /sys/block/bcache0/bcache/writeback_rate_debug")}
  </div></div>`,
};

/* ---- helpers */
function detectLang(){
  const saved = localStorage.getItem("bcm.lang");
  if(saved && I18N[saved]) return saved;
  return (navigator.language || "").toLowerCase().startsWith("fr") ? "fr" : "en";
}
let LANG = detectLang();
function setLang(l){ if(I18N[l]){ LANG = l; localStorage.setItem("bcm.lang", l); document.documentElement.lang = l; } }
document.documentElement.lang = LANG;
/* t("key", {param: value}) - values are inserted as-is (escape them first when they come from outside). */
function t(key, p){
  const s = (I18N[LANG] && I18N[LANG][key]) ?? I18N.en[key] ?? key;
  return typeof s === "string" && p ? s.replace(/\{(\w+)\}/g, (m, k) => (k in p ? p[k] : m)) : s;
}
function langSwitch(){
  return `<span class="langs">${Object.keys(LANGS).map(l=>`<button type="button" class="${l===LANG?"on":""}" data-lang="${l}" title="${LANGS[l]}">${l.toUpperCase()}</button>`).join("")}</span>`;
}

// Credit line shown at the bottom of every page.
const AUTHOR = "werewolf004", REPO_URL = "https://github.com/werewolf004/ugos-bcache-monitor";
function creditHTML(version){
  const a = (href, txt) => `<a href="${href}" target="_blank" rel="noopener">${txt}</a>`;
  return `bcache monitor${version ? " " + String(version).replace(/[^\w.\-]/g, "") : ""} · ${t("by")} ${a("https://github.com/" + AUTHOR, AUTHOR)} · ${a(REPO_URL, "GitHub")} · ${t("license")}`;
}
