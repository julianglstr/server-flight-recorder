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

## Home Assistant integration (preview)

The recorder receiver remains a separate Linux service. The integration connects to its existing read-only `/status` endpoint over the local network; it does not install or modify the sender or receiver.

### Installation for testing

1. Set up the sender and receiver as described above. Make sure the receiver's `FR_NETWORKS` includes your Home Assistant host's actual source address (the smallest suitable local subnet or single IP). Do not expose the receiver publicly.
2. Copy `custom_components/server_flight_recorder/` into your Home Assistant configuration directory's `custom_components/` folder.
3. Restart Home Assistant, then open Settings → Devices & services → Add integration → **Server Flight Recorder**.
4. Enter the receiver address, for example `192.168.1.50:8090`. Use the receiver's address, not the monitored server's address, unless they are the same device. The default port is 8090; IPv6 addresses use brackets.
5. The device exposes telemetry, CPU/RAM, temperature, I/O wait, load, GPU, CPU-package power, fan, uptime and stuck processes where available, plus last-seen and last-outage timestamps.

The status distinguishes waiting, reporting, silent, detected outage and normal shutdown. Reporting means telemetry is arriving; it does not prove that every server service is healthy. During an outage or when the telemetry is stale, measurements are unavailable instead of repeating old values. An unreachable receiver makes the integration unavailable rather than generating a false server-crash alert. Sensors with no data are unknown. Hardware-specific sensors may have no value. CPU-package power does not mean total machine power.

Use the detected-outage binary sensor in automations. Home Assistant must remain running on a separate system if you want to detect an outage of the server that normally hosts it.

**Security:** The receiver uses unauthenticated HTTP by default and can expose system logs. Use only a trusted LAN or private VPN. No credentials, raw logs, process names or detailed reports are stored in integration entities. Only metric values, status and timestamps are kept. Do not forward its port publicly.

### Marketplace publication checklist

This is an unpublished integration preview, targeting Home Assistant 2026.11 and newer. It is not yet a Marketplace listing. Enable the included validation workflow, pass both HACS and hassfest checks, test installation and outages in Home Assistant, then publish a new full GitHub release matching the manifest (proposed v0.2.0). Submit the repository in alphabetical order to the `integration` list in `hacs/default`. Do not skip required validation checks. After acceptance, add Marketplace search-first instructions. The existing Linux install instructions remain useful.

Tests: `python -m unittest discover -s tests -p test_recorder_api.py -v` (requires aiohttp). The isolated Home Assistant smoke test uses Python 3.14 and `homeassistant==2026.11.0`: `python tests/smoke_homeassistant.py`. Both use synthetic data, no production server. The smoke test uses a loopback HTTP server and a plain aiohttp session to avoid multicast discovery; it exercises the real config flow, device/entity registration, outages, recovery, duplicate setup, and unloading.

## Please read before use

- **For your own network only.** Data is sent unencrypted and the page has no login. Only the networks in `FR_NETWORKS` can open it. Never expose the ports to the internet.
- System messages can contain private details. Words after "password", "token" and similar are masked, but this is not a guarantee.
- `flight-recorder-kernel` creates a helper interface `frnic` and changes `kernel.printk`. `systemctl stop flight-recorder-kernel` undoes both. Try it when you have access to the server's console.
- It does not repair anything and does not always find the cause. Some freezes leave no message at all.

Test without a server: `python3 test/simulate.py` (about one minute, invented data).

---

Built with Claude Code. Shared as is, without promised support. MIT license.
