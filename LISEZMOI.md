# adsbmix — guide complet (français)

*English version: [README.md](README.md)*

**Téléchargement :** [dernière version](https://github.com/walleyv/adsbmix/releases/latest)
(paquet `.deb` pour Raspberry Pi / Debian, ou archive `.tar.gz`).

adsbmix est un **mélangeur de flux ADS-B / Mode S** pour Linux et Raspberry Pi.
Il rend les mêmes services que ModeSMixer2 :

- il récupère les messages de plusieurs récepteurs (dump1090, readsb, Kinetic
  SBS-1/SBS-3, autres logiciels) ;
- il les fusionne en supprimant les doublons ;
- il les décode et les redistribue dans les formats courants (Beast, AVR,
  SBS-30003, JSON) ;
- il affiche une carte web en direct.

Il est écrit en **Python 3 pur, sans aucune dépendance** : rien à installer avec
`pip`. Il tourne sur tous les Raspberry Pi et sur tout Linux avec Python 3.7 ou
plus récent.

---

## Sommaire

1. [Fonctions](#1-fonctions)
2. [Matériel et logiciels nécessaires](#2-matériel-et-logiciels-nécessaires)
3. [Contenu du paquet](#3-contenu-du-paquet)
4. [Copier les fichiers sur le Raspberry Pi](#4-copier-les-fichiers-sur-le-raspberry-pi)
5. [Installation](#5-installation)
6. [Premier réglage](#6-premier-réglage)
7. [Fichier de configuration et toutes les options](#7-fichier-de-configuration-et-toutes-les-options)
8. [Formats d'entrée](#8-formats-dentrée)
9. [Formats de sortie et choix des ports](#9-formats-de-sortie-et-choix-des-ports)
10. [Exemples de configurations](#10-exemples-de-configurations)
11. [Carte web et API JSON](#11-carte-web-et-api-json)
12. [Gestion du service](#12-gestion-du-service)
13. [Mise à jour et désinstallation](#13-mise-à-jour-et-désinstallation)
14. [Fonctionnement interne](#14-fonctionnement-interne)
15. [Dépannage](#15-dépannage)
16. [Limites connues](#16-limites-connues)
17. [Tests, licence, historique](#17-tests-licence-historique)

---

## 1. Fonctions

| Fonction | Détail |
|---|---|
| Entrées multiples | Connexions sortantes vers des récepteurs (`--inConnect`) et ports d'écoute où des récepteurs poussent leurs données (`--inServer`). Reconnexion automatique. |
| Formats d'entrée | Beast binaire, AVR texte (avec ou sans horodatage), SBS‑1/BaseStation texte (port 30003), binaire Kinetic SBS‑1/SBS‑3 (port 10001). Le format est détecté automatiquement. |
| Déduplication | Un même message reçu par plusieurs récepteurs n'est retransmis qu'une fois. |
| Décodage | Contrôle CRC ; DF0/4/5/11/16/17/18/20/21 ; indicatif, catégorie, altitude, positions en vol et au sol (CPR global et local), vitesse, cap, taux de montée, squawk, urgences. |
| Sorties | Serveurs TCP Beast, AVR, AVR horodaté, SBS‑30003 (`--outServer`) ; envoi vers un serveur distant (`--outConnect`). |
| Web | Carte en direct (Leaflet/OpenStreetMap), tableau des avions, état des sources et des sorties. |
| JSON | `aircraft.json` au format dump1090, servi par HTTP ou écrit dans un dossier (pour tar1090/SkyAware). |
| Service | Paquet `.deb` ou script d'installation, service systemd durci, démarrage automatique. |

## 2. Matériel et logiciels nécessaires

- Un Raspberry Pi (n'importe quel modèle, Pi Zero compris) ou un autre ordinateur
  sous Linux : Raspberry Pi OS, Debian, Ubuntu… Il a été testé sur Raspberry Pi
  OS Bookworm (Python 3.11).
- Python 3.7 ou plus récent. Il est déjà présent sur Raspberry Pi OS ; vérifiez
  avec `python3 --version`.
- Au moins une source de données : une clé RTL-SDR avec dump1090-fa ou readsb,
  un boîtier Kinetic SBS-1/SBS-3, ou tout autre récepteur sur le réseau.
- Un accès SSH au Pi pour copier les fichiers. Pour l'activer :
  `sudo raspi-config` → *Interface Options* → *SSH* → *Enable*.

adsbmix ne pilote pas de clé radio lui-même : il lit ce que produisent les
décodeurs.

## 3. Contenu du paquet

Deux fichiers sont fournis. Une seule méthode d'installation suffit.

| Fichier | Usage |
|---|---|
| `adsbmix_1.1.1_all.deb` | **Méthode recommandée.** Paquet Debian, installé avec `apt`. |
| `adsbmix-1.1.1.tar.gz` | Archive complète : sources, tests, scripts `install.sh` et `uninstall.sh`, documentation. |

Une fois installé :

| Emplacement | Contenu |
|---|---|
| `/opt/adsbmix/adsbmix/` | Le programme |
| `/etc/adsbmix.conf` | La configuration (conservée lors des mises à jour) |
| `adsbmix.service` | Le service systemd, dans `/lib/systemd/system/` (paquet `.deb`) ou `/etc/systemd/system/` (script `install.sh`) |
| `/usr/bin/adsbmix` (paquet `.deb`) ou `/usr/local/bin/adsbmix` (script) | La commande `adsbmix` |
| `/usr/share/doc/adsbmix/` (paquet `.deb`) ou `/usr/local/share/doc/adsbmix/` (script) | La documentation |

Le service tourne sous un utilisateur système dédié, `adsbmix`, sans droits
d'administrateur.

## 4. Copier les fichiers sur le Raspberry Pi

Remplacez `pi` par le nom d'utilisateur du Pi et `192.168.1.50` par son adresse.

**Depuis Windows (PowerShell), macOS ou Linux** : `scp` est déjà installé.

```
scp adsbmix_1.1.1_all.deb pi@192.168.1.50:~/
```

À la première connexion, SSH demande de confirmer l'empreinte du Pi : tapez
`yes`. Saisissez ensuite le mot de passe du Pi ; rien ne s'affiche pendant la
frappe, c'est normal.

**Autres moyens :**

- **WinSCP** (Windows) ou **FileZilla** en mode SFTP : glisser-déposer vers le Pi.
- **Clé USB** : copiez le fichier, branchez la clé sur le Pi, puis copiez-le
  dans votre dossier personnel.

## 5. Installation

### 5.1 Avec le paquet .deb (recommandé)

Sur le Pi :

```
sudo apt install ./adsbmix_1.1.1_all.deb
```

Le `./` est indispensable : il indique à `apt` un fichier local. L'installation :

- crée l'utilisateur système `adsbmix` ;
- crée `/etc/adsbmix.conf` ;
- active et démarre le service.

### 5.2 Avec l'archive et le script

```
tar xzf adsbmix-1.1.1.tar.gz
cd adsbmix-1.1.1
python3 -m unittest discover -s tests     # facultatif : 16 tests, environ 2 secondes
sudo sh install.sh
```

Le script fait la même chose que le paquet. Il vérifie aussi que le service a
bien démarré et, sinon, affiche les dernières lignes de son journal.

### 5.3 Sans installation (essai)

```
tar xzf adsbmix-1.1.1.tar.gz
cd adsbmix-1.1.1
python3 -m adsbmix --inConnect 127.0.0.1:30005 --outServer sbs:35003 --web 8090
```

Arrêtez avec Ctrl+C.

### 5.4 Vérifier

```
systemctl status adsbmix          # doit indiquer « active (running) »
journalctl -u adsbmix -n 20       # les dernières lignes du journal
```

Puis ouvrez `http://ADRESSE-DU-PI:8090/` dans un navigateur.

## 6. Premier réglage

La configuration par défaut lit un décodeur local en Beast sur le port 30005
(dump1090-fa, readsb). Elle ouvre les sorties SBS 35003, Beast 35005 et
AVR 35002, ainsi que la carte web sur le port 8090.

1. Ouvrez la configuration : `sudo nano /etc/adsbmix.conf`.
2. Renseignez **la position de l'antenne**, à environ 100 m près :
   `--location 48.86:2.35`. Si dump1090-fa est installé, il la connaît
   déjà : `curl -s http://127.0.0.1:8080/data/receiver.json`.
3. Ajoutez vos autres récepteurs (lignes `--inConnect`).
4. Enregistrez (Ctrl+O, Entrée, Ctrl+X), puis :
   `sudo systemctl restart adsbmix`.

## 7. Fichier de configuration et toutes les options

`/etc/adsbmix.conf` contient une ou plusieurs options par ligne. Tout ce qui
suit un `#` est un commentaire. Le service le lit avec
`adsbmix @/etc/adsbmix.conf`. Les mêmes options s'utilisent aussi directement
en ligne de commande.

### Entrées

| Option | Description | Défaut |
|---|---|---|
| `--inConnect [FMT:]HÔTE:PORT[:NOM]` | Se connecte à une source. Répétable. `FMT` : `auto`, `beast`, `avr`, `sbs`, `sbs3`. `NOM` apparaît dans la carte et les statistiques. Alias : `--inConnectId`. | `FMT=auto` |
| `--inServer [FMT:]PORT[:NOM]` | Écoute un port où des récepteurs viennent pousser leurs données. Répétable. Alias : `--inServerId`. | |
| `--input-timeout S` | Se reconnecte si une source reste muette S secondes. `0` = jamais. | 600 |

### Sorties

| Option | Description | Défaut |
|---|---|---|
| `--outServer FMT:PORT` | Serveur TCP de sortie. Répétable. `FMT` : `beast`, `avr`, `avrmlat`, `sbs` (alias `msg`). | |
| `--outConnect FMT:HÔTE:PORT` | Se connecte à un serveur distant et lui envoie le flux. Répétable. | |
| `--bind ADRESSE` | Adresse d'écoute de tous les serveurs. `127.0.0.1` = accès local uniquement. | 0.0.0.0 |
| `--web PORT` | Active la carte web et l'API JSON. | désactivé |
| `--write-json DOSSIER` | Écrit `aircraft.json` et `receiver.json` dans ce dossier. Avec le service, seul `/run/adsbmix` est inscriptible. | |
| `--write-json-every S` | Intervalle d'écriture du JSON. | 1 |

### Traitement

| Option | Description | Défaut |
|---|---|---|
| `--location LAT:LON` | Position de l'antenne, en degrés décimaux. Si la latitude est négative, écrivez `--location=-33.86:151.2`. | aucune |
| `--max-range KM` | Rejette les positions au-delà de cette distance de l'antenne. | 450 si `--location`, sinon aucune |
| `--dedup-window S` | Fenêtre de déduplication entre sources. `0` = désactivée. | 1.0 |
| `--aircraft-timeout S` | Oublie un avion après S secondes sans message. | 300 |

### Divers

| Option | Description | Défaut |
|---|---|---|
| `--stats-every S` | Résumé dans le journal toutes les S secondes. `0` = jamais. | 60 |
| `-v`, `--verbose` | Journal détaillé. | |
| `--version` | Affiche la version. | |
| `-h`, `--help` | Aide. | |
| `@FICHIER` | Lit des options depuis un fichier. | |

## 8. Formats d'entrée

| Format | Port habituel | Produit par | Remarques |
|---|---|---|---|
| `beast` | 30005 | dump1090, readsb, Radarcape, modesbeast | Format le plus complet : horodatage et niveau de signal. **À privilégier.** |
| `avr` | 30002 | dump1090, rtl1090 | Texte `*8D...;`, avec ou sans horodatage (`@`, `%`, `<`). |
| `sbs` | 30003 | dump1090, BaseStation, VRS, ModeSMixer | Données déjà décodées. Elles alimentent la carte, le JSON et la sortie SBS, mais **pas** les sorties Beast ni AVR. |
| `sbs3` | 10001 | Kinetic SBS-1, SBS-1e, SBS-3 | Trames binaires Kinetic (voir ci-dessous). |
| `auto` | | | Défaut. adsbmix essaie chaque format sur les premiers octets reçus et garde celui qui reconnaît le plus de messages. |

**Kinetic SBS-1 / SBS-3.** Le boîtier envoie des trames `10 02 … 10 03`
suivies d'un CRC-16. Il y remplace la parité Mode S par des zéros ou par
l'adresse de l'avion. adsbmix recalcule la vraie parité, si bien que les
messages ressortent en Beast, AVR ou SBS exactement comme ceux de dump1090, et
que les doublons avec les autres récepteurs sont supprimés. Environ 25 % des
messages du SBS-3 sont rejetés : ce sont des réceptions douteuses que le
boîtier transmet quand même. C'est normal.

## 9. Formats de sortie et choix des ports

| Format | Contenu | Pour |
|---|---|---|
| `sbs` | Texte BaseStation `MSG,…` (format « 30003 ») | Virtual Radar Server, PlanePlotter, BaseStation, scripts |
| `beast` | Beast binaire, messages bruts | dump1090/readsb en `--net-connector`, tar1090, sites de partage |
| `avr` | Texte `*…;` | Anciens logiciels |
| `avrmlat` | Texte `@<horodatage>…;` | Logiciels qui attendent l'horodatage |

**Attention aux ports déjà pris.** Un Pi qui alimente des sites de partage
utilise beaucoup de ports. Si adsbmix tente d'en ouvrir un qui est occupé, le
service s'arrête avec « address already in use ». Avant de choisir, listez les
ports utilisés :

```
sudo ss -ltnp
```

Ports souvent occupés :

| Ports | Programme |
|---|---|
| 80, 8080 | lighttpd (cartes SkyAware / tar1090) |
| 30002, 30003, 30004, 30005, 30104 | dump1090-fa / readsb |
| 30005 | fr24feed (s'il décode lui-même) |
| 30053–30055 | pfclient (Plane Finder) |
| 30105, 30106 | fa-mlat-client (FlightAware) |
| 30154, 30157, **31003** | feed-adsbx, mlat-client (ADS-B Exchange) |
| 32004–32459 | rbfeeder (RadarBox) |
| 8754 | fr24feed (interface) |

Les ports **35002, 35003, 35005** et **8090** utilisés par défaut sont libres
sur une installation habituelle.

## 10. Exemples de configurations

**Un seul décodeur local**

```
--inConnect beast:127.0.0.1:30005:local
--outServer sbs:35003
--web 8090
--location 48.86:2.35
```

**Décodeur local + boîtier Kinetic SBS-3**

```
--inConnect beast:127.0.0.1:30005:local
--inConnect sbs3:192.168.1.30:10001:sbs3
--outServer sbs:35003
--outServer beast:35005
--web 8090
--location 48.86:2.35
```

**Plusieurs Raspberry Pi répartis** (sur le Pi central)

```
--inConnect beast:192.168.1.21:30005:nord
--inConnect beast:192.168.1.22:30005:sud
--inConnect beast:10.8.0.5:30005:chalet
--outServer beast:35005
--web 8090
```

**Les récepteurs distants poussent vers le Pi central** (utile derrière un NAT).
Sur le Pi central :

```
--inServer beast:35104:distants
```

Sur chaque Pi distant, avec dump1090-fa :
`--net-connector IP-CENTRAL,35104,beast_out`. Avec readsb :
`--net-connector=IP-CENTRAL,35104,beast_out`.

**Envoyer le mélange vers un serveur**

```
--outConnect beast:serveur.example.org:30004
```

**Alimenter tar1090 / SkyAware par fichiers**

```
--write-json /run/adsbmix
```

## 11. Carte web et API JSON

La carte s'ouvre à l'adresse `http://ADRESSE-DU-PI:PORT/`. Elle contient :

- les avions colorés selon l'altitude, avec leur trace ;
- les cercles de 100, 200 et 300 km autour de l'antenne (si `--location` est réglé) ;
- un tableau triable (cliquez sur un en-tête) ; un clic sur une ligne centre la carte sur l'avion ;
- l'état de chaque source et le nombre de clients de chaque sortie.

La page s'affiche en français si le navigateur est réglé en français, sinon en
anglais.

Les fonds de carte viennent d'Internet (OpenStreetMap). Sans Internet côté
navigateur, seul le tableau s'affiche.

| Adresse | Contenu |
|---|---|
| `/data/aircraft.json` | Avions, au format dump1090 (voir ci-dessous) |
| `/data/receiver.json` | Version, position de l'antenne |
| `/data/stats.json` | Compteurs, sources, sorties |

Champs de chaque avion dans `aircraft.json` :

| Champ | Description |
|---|---|
| `hex` | Adresse ICAO (`~` devant = adresse non ICAO, TIS-B) |
| `flight` | Indicatif |
| `alt_baro` | Altitude barométrique en pieds, ou `"ground"` |
| `alt_geom` | Altitude GNSS en pieds |
| `gs`, `ias`, `tas` | Vitesse sol, indiquée, vraie (nœuds) |
| `track`, `heading` | Route et cap (degrés) |
| `baro_rate`, `geom_rate` | Taux de montée (pieds/minute) |
| `squawk`, `emergency`, `category` | Transpondeur, type d'urgence, catégorie (A0…D7) |
| `lat`, `lon`, `seen_pos` | Position et âge de la position (secondes) |
| `r_dst` | Distance à l'antenne (km) |
| `alert`, `spi` | Indicateurs d'alerte et d'identification |
| `messages`, `seen`, `rssi` | Nombre de messages, âge du dernier message, niveau de signal (dBFS) |
| `sources` | Noms des sources qui voient cet avion |

## 12. Gestion du service

```
sudo systemctl status adsbmix      # état
sudo systemctl restart adsbmix     # redémarrer (après modification de la configuration)
sudo systemctl stop adsbmix        # arrêter
sudo systemctl disable adsbmix     # ne plus démarrer avec le Pi
journalctl -u adsbmix -f           # journal en direct (Ctrl+C pour quitter)
```

Le journal affiche un résumé toutes les `--stats-every` secondes : nombre
d'avions, messages valides, invalides, doublons et débit de chaque source.

## 13. Mise à jour et désinstallation

**Paquet .deb**

```
sudo apt install ./adsbmix_NOUVELLE_VERSION_all.deb   # mise à jour, configuration conservée
sudo apt remove adsbmix                               # désinstalle, garde /etc/adsbmix.conf
sudo apt purge adsbmix                                # supprime aussi la configuration et l'utilisateur
```

**Archive**

```
sudo sh install.sh                 # depuis le dossier de la nouvelle version
sudo sh uninstall.sh               # désinstalle, garde la configuration
sudo sh uninstall.sh --purge       # supprime aussi la configuration et l'utilisateur
```

## 14. Fonctionnement interne

- **Validation.** Les messages DF11, DF17 et DF18 portent un CRC complet : ils
  sont vérifiés directement. Les DF0, DF4, DF5, DF16, DF20 et DF21 cachent
  l'adresse de l'avion dans le CRC : ils ne sont acceptés que pour un avion
  déjà identifié dans la dernière minute, comme le fait dump1090.
- **Déduplication.** Un message identique, reçu d'une *autre* source moins de
  `--dedup-window` secondes plus tôt, est écarté. Les répétitions venant de la
  même source sont gardées, car ce sont de vraies réémissions de l'avion.
- **Positions.** Le décodage global utilise une paire de messages pair et
  impair reçus à moins de 10 s d'intervalle. Le décodage local utilise un seul
  message, par rapport à la dernière position connue de l'avion ou à
  `--location`. Une position qui impliquerait une vitesse invraisemblable est
  rejetée.
- **Clients lents.** Un client de sortie qui n'arrive pas à suivre (plus de
  2 Mo en attente) est déconnecté, pour ne pas ralentir les autres.

## 15. Dépannage

| Symptôme | Cause et solution |
|---|---|
| Service en échec, journal : `address already in use` | Un port de sortie est déjà pris. Lancez `sudo ss -ltnp`, choisissez un port libre dans `/etc/adsbmix.conf`, puis redémarrez le service. |
| Journal : `cannot connect to …` (connexion impossible) | La source est éteinte, l'adresse ou le port est faux, ou un pare-feu bloque. Testez avec `nc -vz HÔTE PORT`. adsbmix réessaie tout seul. |
| Aucun avion sur la carte, mais des avions dans le tableau | Pas d'accès Internet côté navigateur (fond de carte), ou pas encore de position : attendez quelques secondes ou réglez `--location`. |
| Pas de distance affichée | Réglez `--location`. |
| Beaucoup de messages « invalides » au démarrage | Normal : les réponses Mode S sont rejetées tant que l'avion n'a pas été identifié. Le taux baisse ensuite. |
| Environ 25 % de rejets sur une source `sbs3` | Normal (voir section 8). |
| `Permission denied` avec `scp` ou `ssh` | Mauvais mot de passe ou nom d'utilisateur. Sur Raspberry Pi OS récent, il n'y a plus de mot de passe par défaut : c'est celui choisi dans Raspberry Pi Imager. |
| `sudo apt install adsbmix_…deb` ne trouve pas le paquet | Ajoutez `./` devant le nom du fichier. |
| Une source `auto` n'est pas reconnue | Précisez le format, par exemple `beast:` ou `sbs3:`. |

Les messages du journal sont en anglais. Pour un diagnostic détaillé, arrêtez
le service et lancez adsbmix à la main :

```
sudo systemctl stop adsbmix
adsbmix @/etc/adsbmix.conf -v
```

## 16. Limites connues

- Les horodatages Beast sont transmis tels quels. Après mélange de plusieurs
  récepteurs, ils ne sont plus utilisables pour la multilatération (MLAT).
  Pour le MLAT, alimentez chaque client MLAT avec son propre récepteur.
- Une source SBS texte n'alimente pas les sorties Beast et AVR, car elle ne
  contient pas les messages bruts.
- Le SBS-3 ne fournit ni horodatage exploitable, ni niveau de signal.
- Les altitudes métriques (bit M) et les messages Comm-B autres que
  l'identification (BDS 2,0) ne sont pas décodés.
- IPv6 n'est pas pris en charge dans les adresses `--inConnect` et
  `--outConnect`.

## 17. Tests, licence, historique

- Tests : `python3 -m unittest discover -s tests -v`, depuis le dossier de
  l'archive. Ils couvrent le décodeur, les formats et un essai réseau
  complet.
- Licence : GNU GPL version 3 (fichier `LICENSE`). Vous pouvez utiliser,
  modifier et redistribuer adsbmix librement ; toute version modifiée que vous
  distribuez doit rester sous la même licence, avec son code source.
- Code source et signalement de problèmes : https://github.com/walleyv/adsbmix
- Historique des versions : `CHANGELOG.md`.
