# Server Flight Recorder

**A flight recorder for a home server that freezes without leaving a trace.**

When a server hangs, its own log usually just stops. The flight recorder sends readings and warnings to a second device every 2 seconds. After a crash you can see there what happened in the last minutes.

![Screenshot with demo data](images/page.png)

- CPU, temperature, memory, disk wait, fan, stuck programs, busiest containers and VMs (Proxmox)
- Kernel messages through *netconsole*, which can still work when nothing else does
- Detects outages after 75 seconds and writes a short report with plain rules
- Tells apart: server frozen, network gone, or shut down normally (no alarm)
- Optional message by webhook once the server is back
- Plain Python 3, no packages

## What you need

A Linux server to watch and a second Linux device in the same network that stays on, such as a small single-board computer. Both need Python 3 and systemd.

## Install

**On the second device (receiver):**

```sh
useradd --system --no-create-home flight-recorder
mkdir -p /opt/flight-recorder /etc/flight-recorder
cp receiver/receiver.py receiver/page.html /opt/flight-recorder/
cp receiver/flight-recorder.conf.example /etc/flight-recorder/flight-recorder.conf   # then edit it
cp receiver/flight-recorder.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now flight-recorder
```

**On the server (sender):**

```sh
install -m 755 sender/flight-recorder-sender sender/flight-recorder-kernel /usr/local/sbin/
cp sender/flight-recorder.conf.example /etc/flight-recorder.conf                     # then edit it
cp sender/*.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now flight-recorder-sender
systemctl enable --now flight-recorder-kernel    # optional: kernel messages
```

Open `http://<second device>:8090`.

**Message after an outage:** put a webhook address into `/etc/flight-recorder/webhook`, readable only by the user `flight-recorder`. It receives a POST with `{"text": "..."}`, for example a Home Assistant webhook automation that uses `{{ trigger.json.text }}`.

## Please read before use

- **For your own network only.** Data is sent unencrypted and the page has no login. Only the networks in `FR_NETWORKS` can open it. Never expose the ports to the internet.
- System messages can contain private details. Words after "password", "token" and similar are masked, but this is not a guarantee.
- `flight-recorder-kernel` creates a helper interface `frnic` and changes `kernel.printk`. `systemctl stop flight-recorder-kernel` undoes both. Try it when you have access to the server's console.
- It does not repair anything and does not always find the cause. Some freezes leave no message at all.

Test without a server: `python3 test/simulate.py` (about one minute, invented data).

---

Built with Claude Code. Shared as is, without promised support. MIT license.
