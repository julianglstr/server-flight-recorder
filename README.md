# Flugschreiber

**A flight recorder for a home server that freezes without leaving a trace.** [Deutsch](#deutsch)

When a server hangs, its own log usually just stops. Flugschreiber sends readings and warnings to a second device every 2 seconds. After a crash you can see there what happened in the last minutes.

![Screenshot with demo data](bilder/en.png)

- CPU, temperature, memory, disk wait, fan, stuck programs, busiest containers and VMs (Proxmox)
- Kernel messages through *netconsole*, which can still work when nothing else does
- Detects outages after 75 seconds and writes a short report with plain rules
- Tells apart: server frozen, network gone, or shut down normally (no alarm)
- Optional message by webhook once the server is back
- Plain Python 3, no packages, German and English

## What you need

A Linux server to watch and a second Linux device in the same network that stays on, such as a small single-board computer. Both need Python 3 and systemd.

## Install

**On the second device (receiver):**

```sh
useradd --system --no-create-home flugschreiber
mkdir -p /opt/flugschreiber /etc/flugschreiber
cp empfaenger/flugschreiber.py empfaenger/seite.html /opt/flugschreiber/
cp empfaenger/flugschreiber.conf.beispiel /etc/flugschreiber/flugschreiber.conf   # then edit it
cp empfaenger/flugschreiber.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now flugschreiber
```

**On the server (sender):**

```sh
install -m 755 sender/flugschreiber-sender sender/flugschreiber-kernel /usr/local/sbin/
cp sender/flugschreiber.conf.beispiel /etc/flugschreiber.conf                     # then edit it
cp sender/*.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now flugschreiber-sender
systemctl enable --now flugschreiber-kernel    # optional: kernel messages
```

Open `http://<second device>:8090`. Set `FS_SPRACHE=en` for English.

**Message after an outage:** put a webhook address into `/etc/flugschreiber/webhook`, readable only by the user `flugschreiber`. It receives a POST with `{"text": "..."}`, for example a Home Assistant webhook automation that uses `{{ trigger.json.text }}`.

## Please read before use

- **For your own network only.** Data is sent unencrypted and the page has no login. Only the networks in `FS_NETZE` can open it. Never expose the ports to the internet.
- System messages can contain private details. Words after "password", "token" and similar are masked, but this is not a guarantee.
- `flugschreiber-kernel` creates a helper interface `fsnic` and changes `kernel.printk`. `systemctl stop flugschreiber-kernel` undoes both. Try it when you have access to the server's console.
- It does not repair anything and does not always find the cause. Some freezes leave no message at all.

Test without a server: `python3 test/probelauf.py en` (about one minute, invented data).

---

## Deutsch

**Ein Flugschreiber für Heimserver, die sich ohne Spur aufhängen.**

Hängt sich ein Server auf, bricht sein eigenes Protokoll meist einfach ab. Der Flugschreiber schickt alle 2 Sekunden Messwerte und Warnungen an ein zweites Gerät. Nach einem Absturz siehst du dort, was in den letzten Minuten los war.

![Bildschirmfoto mit erfundenen Daten](bilder/de.png)

- **Du brauchst:** den Server und ein zweites Linux-Gerät im selben Netz, das immer läuft. Beide mit Python 3 und systemd.
- **Einbauen:** wie oben. `empfaenger/` kommt auf das zweite Gerät, `sender/` auf den Server. Danach die beiden Einstellungsdateien anpassen.
- **Nur fürs eigene Netz:** Die Daten gehen unverschlüsselt über das Netz, und die Seite hat keine Anmeldung. Die Anschlüsse nie ins Internet freigeben.
- **Kernel-Meldungen** sind freiwillig. Probiere sie aus, wenn du direkt an den Server herankommst.
- Er repariert nichts und findet nicht immer die Ursache.

---

Built with Claude Code. Shared as is, without promised support. MIT license.
