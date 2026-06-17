# LaggyAccelerometer

Network latency simulator for **security research and development testing**. Apply configurable **delay**, **jitter**, and **packet loss** to specific devices (by IP) and ports — ideal for testing how gaming consoles behave under poor network conditions.

> **Lab use only.** Run this on networks you own and control. Do not use it on public game servers or to disrupt other players.

## Features

- Per-device rules (console IP or CIDR)
- Per-port filtering (Xbox 3074, PSN 3478, etc.)
- Protocol filter: TCP, UDP, ICMP, or any
- Direction filter: inbound, outbound, or both
- Live stats and web control panel
- Windows backend (WinDivert) and Linux backend (`tc netem` + `nftables`)

## Quick Start (Windows)

### 1. Install

```powershell
cd C:\Users\kurtw\netlag-simulator
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

### 2. Configure console IPs

Edit `config/rules.yaml` and set each console's static IP:

```yaml
rules:
  - name: Xbox Series X
    devices:
      - 192.168.1.50/32
    ports: [3074, 3075]
    protocol: udp
    delay_ms: 80
    jitter_ms: 25
    loss_percent: 1.5
    enabled: true
```

### 3. Route console traffic through the simulator PC

Consoles won't be shaped unless their traffic passes through the machine running NetLag. Two common lab setups:

**Option A — Linux/Raspberry Pi gateway (recommended)**

Place a small Linux box between your router and console subnet. Enable IP forwarding and set the console's default gateway to the Pi's IP. Run:

```bash
sudo netlag run --backend linux --config config/rules.yaml
```

Set `interface: eth0` in the config (or pass `--interface` with `apply-linux`).

**Option B — Windows inline gateway**

1. Give your PC two interfaces (Ethernet + Wi-Fi, or two Ethernet adapters).
2. Enable **Internet Connection Sharing** or manual routing so the console uses the PC as its gateway.
3. Run NetLag **as Administrator**:

```powershell
# Run PowerShell as Administrator
netlag run --config config\rules.yaml --web
```

### 4. Validate and run

```powershell
netlag validate --config config\rules.yaml
netlag run --config config\rules.yaml --web
```

Open the control panel at `http://127.0.0.1:8765`.

## Console Setup Tips

| Console | Common ports | Notes |
|---------|--------------|-------|
| Xbox | 3074 UDP (primary), 3075, 3544 | Set static IP in network settings |
| PlayStation | 3478–3480 UDP, 3658 TCP | May vary by title |
| Nintendo Switch | 1, 3, 9, 443, 6667 | Often uses broad port ranges |

Assign each console a **static DHCP reservation** or manual static IP so rules stay consistent.

## CLI Reference

```text
netlag validate --config config/rules.yaml   # Check rules file
netlag backend                               # Print detected backend (windows/linux)
netlag run --config config/rules.yaml        # Start simulator
netlag run --config config/rules.yaml --web  # Start with web UI
netlag apply-linux --interface eth0          # Apply Linux rules once
```

## Rule Fields

| Field | Description |
|-------|-------------|
| `name` | Human-readable label |
| `devices` | List of IPs or CIDR blocks (e.g. `192.168.1.50/32`) |
| `ports` | List of ports to match (empty = all ports) |
| `protocol` | `any`, `tcp`, `udp`, `icmp` |
| `direction` | `both`, `inbound` (to device), `outbound` (from device) |
| `delay_ms` | Base latency added |
| `jitter_ms` | Random +/- variation on delay |
| `loss_percent` | Percentage of matching packets dropped |
| `enabled` | Toggle rule without deleting |

## Architecture

```text
[Console] ---> [NetLag Gateway PC/Pi] ---> [Router] ---> Internet
                      |
                      +-- Match by IP + port
                      +-- Apply delay / jitter / loss
                      +-- Web UI + stats
```

## Linux Gateway Setup (Detailed)

On a Raspberry Pi or Linux VM:

```bash
# Enable forwarding
echo 'net.ipv4.ip_forward=1' | sudo tee -a /etc/sysctl.conf
sudo sysctl -p

# Install dependencies
sudo apt install iproute2 nftables

# Edit config/rules.yaml: set interface and console IPs
sudo netlag run --backend linux --config config/rules.yaml --web
```

Point your console's **default gateway** to the Pi's LAN IP.

## Security & Ethics

This tool is intended for:

- Resilience testing of your own games/services
- Console network stack research in isolated labs
- QA scenarios (high latency, jitter, loss)

It is **not** intended for cheating in online multiplayer or attacking third-party infrastructure.

## Troubleshooting

| Issue | Fix |
|-------|-----|
| No packets in stats | Console traffic isn't routed through the simulator host |
| Access denied on Windows | Run PowerShell as Administrator |
| Rules not matching | Verify console static IP and port list |
| pydivert import error | `pip install pydivert` |

## License

MIT — use responsibly in lab environments only.
