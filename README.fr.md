# bcache monitor pour NAS UGREEN (UGOS Pro)

[🇬🇧 English](README.md) · 🇫🇷 Français

Une petite interface web pour **surveiller** le cache SSD (bcache) d'un NAS UGREEN, le **vider proprement**,
et définir une **plage silencieuse** pour que les disques durs arrêtent de gratter toutes les deux secondes la nuit.

![Page d'un volume](docs/screenshot-device.jpg)

- État du cache, données en attente, débit de recopie, taux de succès (5 min / 1 h / 24 h / total), bypass.
- Courbe des données en attente sur les 30 dernières minutes.
- **Vider le cache** : passe `writeback_percent` à 0, surveille `dirty_data`, puis restaure la valeur d'avant.
- **Plage silencieuse** : met en pause la recopie vers les disques durs aux heures choisies (voir plus bas).
- **Protection en cas de panne d'un SSD du cache** : si un SSD du cache en RAID 1 lâche, la plage silencieuse est suspendue et le cache est gardé vide.
- **Activité des disques durs** : écritures, lectures et synchros par minute et par disque, et si elles viennent de ce volume.
- **Notifications** (email, Discord, Home Assistant ou tout webhook) pour les quelques évènements qui demandent votre attention.
- Réglage de `writeback_percent` (1 à 40, limite du noyau).
- Vérification noatime des volumes, et page Documentation intégrée avec des commandes à copier pour vérifier et annuler chaque modification.
- Page de connexion web (compatible avec les gestionnaires de mots de passe), interface en français et en anglais.
- API JSON (`GET /api/status`) utilisable depuis Home Assistant.

Python standard uniquement, aucune dépendance.

## Prérequis

- **Un NAS UGREEN de la gamme DXP** sous UGOS Pro. Testé uniquement sur un **DXP6800 Pro** (RAID5 de 5 disques
  durs, cache SSD NVMe en RAID 1). Les autres modèles n'ont pas été testés.
- **Un cache SSD en lecture-écriture** (writeback), créé dans le Gestionnaire de stockage d'UGOS. Le vidage et la
  plage silencieuse n'ont de sens que dans ce mode : un cache en lecture seule ne contient jamais de données en
  attente d'écriture sur les disques.
- Docker (application Docker d'UGOS ou Portainer) et un accès SSH pour les commandes facultatives de la page Documentation.

> **Projet non officiel**, sans lien avec UGREEN. Il écrit uniquement dans `/sys/block/bcache*/bcache/`, ne modifie
> jamais la configuration du cache, et rien de ce qu'il fait ne survit à un redémarrage. À utiliser à vos risques.

## Pourquoi les disques grattent : la plage silencieuse

Quand le cache SSD est en lecture-écriture (writeback), bcache recopie les données en attente vers les disques
durs à sa **vitesse minimale** (environ 4 Ko/s) dès qu'il y en a : une petite écriture toutes les 2 à 3 secondes.
Sur un RAID5, chaque petite écriture oblige à relire et réécrire la parité, donc **tous les disques bougent
leurs têtes** : c'est le grattage régulier.

![Plage silencieuse](docs/screenshot-quiet.jpg)

La page **Plage silencieuse** met cette recopie en pause aux heures choisies :
- **début** : vidage rapide (quelques minutes de bruit), puis `writeback_running=0` (en gardant
  `writeback_percent=0`, pour que bcache termine en quelques secondes le lot de blocs qu'il a déjà en mémoire) ;
- **pendant la plage** : si les données en attente atteignent le seuil de sécurité, vidage immédiat, puis nouvelle pause
  (seuil automatique par défaut : 12,5 % du cache SSD, soit 50 Go pour un cache de 400 Go ; une valeur manuelle reste possible) ;
- **fin** : vidage rapide, puis retour au `writeback_percent` d'avant.

En journée, la recopie peut fonctionner normalement ou rester elle aussi en pause, avec un court vidage toutes les
N heures (1 à 24) : les disques ne travaillent alors que quelques secondes par intervalle au lieu de gratter
toutes les 2 à 3 secondes. La plage peut être la même tous les jours, ou réglée jour par jour (un jour peut être désactivé). Une plage
qui finit après minuit appartient au jour où elle commence : vendredi 21:00 → 06:00 dure jusqu'au samedi matin.

Mesuré sur un RAID5 de 5 disques : cache vidé et recopie en pause, les disques passent de plusieurs écritures
par seconde à quelques-unes par minute. Le réglage est enregistré dans `data/schedule.json`. L'état est relu
dans `/sys` toutes les 5 s : après un redémarrage du conteneur ou du NAS, le planning se remet de lui-même dans
le bon état. À l'arrêt ou à la mise à jour du conteneur, la recopie est d'abord remise en fonctionnement normal,
car plus rien ne surveillerait le seuil de sécurité ; s'il repart dans les 15 minutes, la pause reprend sans
vidage. Seul un arrêt brutal (`docker kill`, plantage) peut laisser la recopie en pause : relancez le conteneur, ou
suivez la page Documentation pour la rétablir à la main. Pendant la pause, les données en attente n'existent que sur le cache SSD : utilisez un cache en miroir (RAID 1).

## Si un SSD du cache tombe en panne

Quand des données attendent sur le cache SSD, leur seule copie est sur l'autre SSD du RAID 1. La santé de ce RAID est lue
toutes les 5 s dans `/sys/block/md*/md/`. Quand un SSD manque, ou pendant la reconstruction de son remplaçant :
- l'interface affiche une alerte rouge, et l'évènement est noté dans le journal ;
- **plage silencieuse activée** : le cache est vidé tout de suite, la pause est refusée, et `writeback_percent` reste à 0
  pour que les nouvelles données arrivent au plus vite sur les disques (il est normal de les entendre davantage) ;
- **plage silencieuse désactivée** : rien n'est modifié, utilisez le bouton « Vider le cache » ;
- une fois le RAID réparé, le planning et le `writeback_percent` d'avant reviennent tout seuls.

Un cache avec un seul SSD affiche un avertissement, mais la plage silencieuse reste disponible. Cet outil ne remplace pas
les alertes du Gestionnaire de stockage d'UGOS, et il ne surveille pas le RAID des disques durs.

## Notifications

Elles se règlent dans la page **Notifications** : choisir un service, remplir ses réglages, enregistrer, puis **Envoyer un test**.

| Service | Réglages |
|---|---|
| Email | votre serveur SMTP, port, chiffrement (SSL/TLS, STARTTLS ou aucun), utilisateur, mot de passe, expéditeur, destinataire(s) |
| Discord | l'URL d'un webhook de salon |
| Webhook | toute adresse `http(s)` : reçoit un POST JSON avec `title`, `message`, `device`, `event`, `level`, `time` |

Un message est envoyé quand un SSD du cache manque (puis quand le RAID est réparé), quand le seuil de sécurité est atteint
(un par heure au plus), quand un vidage échoue ou dure encore après 2 heures, et quand la plage silencieuse ne peut pas être
appliquée (un toutes les 6 heures au plus). Les vidages normaux n'envoient rien.

Pour Home Assistant, la page montre une automatisation à copier. Les réglages sont enregistrés dans
`data/notify.json`. Le mot de passe SMTP y est gardé **en clair** (l'application doit pouvoir le relire) : protégez ce
dossier et préférez un mot de passe d'application, que Gmail, Outlook et iCloud demandent souvent de toute façon. Il n'est
plus jamais affiché. Si le conteneur ou le NAS est arrêté, aucun message ne peut partir.

## Installation

### Option A : image prête à l'emploi (le plus simple)

Créer un projet (UGOS Docker → Projet, ou une stack Portainer) avec ce fichier compose. Seul un dossier `data`
est nécessaire sur le NAS (ici `/volume1/docker/bcache-monitor/data`) :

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
      BCM_PASSWORD: "change-me"   # mot de passe initial de "admin", à changer dans l'interface (Sécurité)
      TZ: "Europe/Paris"          # votre fuseau horaire
```

Mise à jour : retélécharger l'image et recréer le conteneur (UGOS ou Portainer : redéployer le projet en
retéléchargeant l'image ; SSH : `sudo docker compose pull && sudo docker compose up -d`). Fixez une version (`:1.2.0`) au lieu de `latest` si
vous préférez mettre à jour à la main. Images publiées pour amd64 et arm64.

### Option B : à partir des fichiers source

1. Copier ce dossier sur le NAS, par ex. dans `/volume1/docker/bcache-monitor`.
2. **Changer `BCM_PASSWORD`** dans `docker-compose.yml`, et mettre votre fuseau horaire dans `TZ`.
3. Déployer :
   - UGOS : Docker → Projet → Créer → choisir ce dossier (le `docker-compose.yml` est détecté) → Déployer ;
   - Portainer : Stacks → Add stack, coller `docker-compose.yml` en remplaçant `./` par le chemin absolu du dossier ;
   - SSH : `cd /volume1/docker/bcache-monitor && sudo docker compose up -d`.
   Aucun build : le compose lance `python:3.12-alpine` en montant `app.py` et `static/`.
   Le `Dockerfile` permet de construire une image autonome si vous préférez.
4. Ouvrir `http://IP-DU-NAS:8090`, se connecter avec `admin`, puis changer le mot de passe dans **Sécurité**.

### Droits nécessaires
- `privileged: true` : écrire dans `/sys` (vidage, `writeback_percent`, plage silencieuse).
- `pid: host` : lire les montages, services et fuseau horaire de l'hôte (vérification noatime, horloge de la plage silencieuse).

**Version lecture seule** : retirer `privileged: true` et mettre `BCM_READ_ONLY: "1"` ; le conteneur ne fait alors que lire `/sys`.

**Gardez-le sur votre réseau local.** Ne l'exposez jamais sur Internet ; passez par un VPN pour un accès à distance.

## Connexion et mot de passe
- Page de connexion web (`/login`) ; cookie de session (HttpOnly, SameSite=Lax) : 12 h glissantes, ou 30 jours
  avec « Rester connecté ». Les sessions sont enregistrées (hachées) dans `data/sessions.json` et survivent à un redémarrage.
- `BCM_PASSWORD` n'est que le mot de passe **initial**. Celui défini dans **Sécurité** est stocké haché
  (PBKDF2-SHA256) dans `data/credentials.json` et fait foi ensuite.
- Sans `BCM_PASSWORD` ni mot de passe enregistré, un mot de passe est généré au premier démarrage et affiché dans les logs du conteneur.
- 5 échecs de connexion en 5 minutes bloquent l'adresse IP pendant 5 minutes.
- Mot de passe perdu : supprimer `data/credentials.json` et redémarrer le conteneur. Même chose si ce fichier est
  abîmé : personne ne peut se connecter tant qu'il existe (les journaux le disent), mais la plage silencieuse continue.
- L'API accepte aussi le HTTP Basic (pour Home Assistant). Les requêtes POST demandent l'en-tête `X-BCM: 1` (protection CSRF).

## Réglages (variables d'environnement)

| Variable | Défaut | Rôle |
|---|---|---|
| `BCM_PASSWORD` | — | mot de passe initial |
| `BCM_USER` | `admin` | nom d'utilisateur |
| `BCM_PORT` | `8090` | port HTTP |
| `BCM_READ_ONLY` | `0` | `1` désactive toutes les actions |
| `BCM_DEFAULT_WRITEBACK_PERCENT` | `10` | valeur remise après un vidage si l'actuelle était déjà 0 |
| `BCM_FLUSH_DONE` | `16M` | un vidage est terminé sous ce volume de données en attente (de nouvelles écritures arrivent en continu) |
| `BCM_DATA` | `/data` | dossier des données persistantes |
| `TZ` | — | fuseau horaire de la plage silencieuse (sinon celui du NAS, grâce à `pid: host`) |
| `BCM_DEMO` | `0` | `1` simule deux volumes bcache |
| `BCM_DEMO_DEGRADED` | `0` | avec `BCM_DEMO` : `1` simule une panne d'un SSD du cache |

## Tester sans NAS (mode démo)
```
BCM_DEMO=1 python app.py          # Linux / macOS
$env:BCM_DEMO=1; python app.py    # Windows PowerShell
```
Puis ouvrir http://localhost:8090. Deux volumes bcache sont simulés, sans authentification.

## Home Assistant
```yaml
rest:
  - resource: http://IP-DU-NAS:8090/api/status
    username: admin
    password: !secret bcm_password
    authentication: basic
    scan_interval: 30
    sensor:
      - name: "Cache SSD donnees en attente"
        value_template: "{{ (value_json.devices[0].dirty_bytes / 1073741824) | round(2) }}"
        unit_of_measurement: "GiB"
      - name: "Cache SSD taux de succes 1h"
        value_template: "{{ value_json.devices[0].stats.stats_hour.cache_hit_ratio }}"
        unit_of_measurement: "%"
      - name: "Cache SSD etat"
        value_template: "{{ value_json.devices[0].state }}"
      - name: "Cache SSD RAID"          # ok, degraded, none ou unknown : pratique pour une alerte
        value_template: "{{ value_json.devices[0].raid.state }}"
      - name: "Ecritures disques durs"
        value_template: "{{ (value_json.devices[0].hdd or {}).writes | default(0) }}"
        unit_of_measurement: "/min"

rest_command:
  vider_cache_ssd:
    url: http://IP-DU-NAS:8090/api/flush
    method: POST
    username: admin
    password: !secret bcm_password
    headers:
      X-BCM: "1"
    content_type: "application/json"
    payload: '{"device": "bcache0"}'
```
Pratique avant d'éteindre le NAS : lancer `rest_command.vider_cache_ssd`, puis attendre `state == clean`.

## Bon à savoir
- Le journal (100 derniers évènements) est gardé dans `data/events.json` et survit à un redémarrage.
- Docker affiche le conteneur `unhealthy` si la page ne répond pas **ou** si la surveillance est bloquée depuis une minute.
  Docker ne le relance pas de lui-même : redémarrez-le à la main.
- Les valeurs écrites dans `/sys` sont perdues au redémarrage : UGOS réapplique les siennes.
- Ne jamais retirer ou désactiver le cache autrement que par le Gestionnaire de stockage d'UGOS.
- La page **Documentation** intégrée liste chaque modification que l'outil peut faire, comment la vérifier et comment l'annuler.

## Tests
`python -m unittest discover tests` vérifie la plage silencieuse, les arrêts, les redémarrages et la connexion sur un
faux `/sys` (sans NAS).

## Traductions
Les textes sont dans `static/i18n.js` (interface) et dans la table `MSG` de `app.py` (messages du serveur).
Pour ajouter une langue, copier les blocs `en` et les traduire.

## Licence
[MIT](LICENSE)
