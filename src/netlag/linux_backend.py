from __future__ import annotations

import shutil
import subprocess
import textwrap
import time
from pathlib import Path

from .simulator import LatencySimulator


class LinuxLatencySimulator(LatencySimulator):
    """Applies tc netem + nftables rules on a Linux gateway interface."""

    STATE_DIR = Path("/var/lib/netlag")

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._applied = False

    def cleanup(self) -> None:
        if not self._applied:
            return
        interface = self.config.interface
        if not interface:
            return
        commands = [
            ["nft", "delete", "table", "inet", "netlag"],
            ["tc", "qdisc", "del", "dev", interface, "root"],
        ]
        for command in commands:
            subprocess.run(command, check=False, capture_output=True, text=True)
        self._applied = False

    def _run(self) -> None:
        if not self.config.interface:
            raise RuntimeError("config.interface is required on Linux")
        if shutil.which("tc") is None or shutil.which("nft") is None:
            raise RuntimeError("Linux backend requires tc and nft in PATH")

        self._apply_rules()
        self._applied = True
        while not self._stop_event.is_set():
            time.sleep(0.5)

    def _apply_rules(self) -> None:
        interface = self.config.interface
        assert interface is not None
        script = self._build_script(interface)
        self.STATE_DIR.mkdir(parents=True, exist_ok=True)
        script_path = self.STATE_DIR / "apply.sh"
        script_path.write_text(script, encoding="utf-8")
        result = subprocess.run(
            ["bash", str(script_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"failed to apply Linux rules:\n{result.stderr or result.stdout}"
            )

    def _build_script(self, interface: str) -> str:
        lines = [
            "#!/usr/bin/env bash",
            "set -euo pipefail",
            "nft delete table inet netlag 2>/dev/null || true",
            "tc qdisc del dev {iface} root 2>/dev/null || true".format(iface=interface),
            "tc qdisc add dev {iface} root handle 1: htb default 999".format(iface=interface),
            "tc class add dev {iface} parent 1: classid 1:999 htb rate 1000mbit".format(
                iface=interface
            ),
            "nft add table inet netlag",
            "nft add chain inet netlag prerouting '{ type filter hook prerouting priority 0; }'",
            "nft add chain inet netlag postrouting '{ type filter hook postrouting priority 0; }'",
        ]

        class_id = 10
        for rule in self.config.enabled_rules():
            profile = rule.profile
            class_handle = f"1:{class_id}"
            qdisc_handle = f"{class_id}:"
            delay = profile.delay_ms
            jitter = profile.jitter_ms
            loss = profile.loss_percent
            lines.extend(
                [
                    textwrap.dedent(
                        f"""
                        tc class add dev {interface} parent 1: classid {class_handle} htb rate 1000mbit
                        tc qdisc add dev {interface} parent {class_handle} handle {qdisc_handle} netem delay {delay}ms {jitter}ms loss {loss}%
                        """
                    ).strip()
                ]
            )

            for device in rule.devices or ["0.0.0.0/0"]:
                port_expr = ""
                if rule.ports:
                    port_checks = " || ".join(
                        f"@th,dport == {port} || @th,sport == {port}" for port in rule.ports
                    )
                    port_expr = f" && ({port_checks})"
                proto_expr = ""
                if rule.protocol.value != "any":
                    proto_expr = f' meta l4proto {rule.protocol.value} &&'
                mark = class_id
                lines.append(
                    f"nft add rule inet netlag prerouting ip daddr {device}{port_expr} "
                    f"{proto_expr} meta mark set {mark}"
                )
                lines.append(
                    f"nft add rule inet netlag prerouting ip saddr {device}{port_expr} "
                    f"{proto_expr} meta mark set {mark}"
                )
                lines.append(
                    f"tc filter add dev {interface} protocol ip parent 1: prio 1 handle {mark} fw flowid {class_handle}"
                )
            class_id += 1

        default = self.config.default_profile
        lines.extend(
            [
                textwrap.dedent(
                    f"""
                    tc class add dev {interface} parent 1: classid 1:998 htb rate 1000mbit
                    tc qdisc add dev {interface} parent 1:998 handle 998: netem delay {default.delay_ms}ms {default.jitter_ms}ms loss {default.loss_percent}%
                    """
                ).strip()
            ]
        )
        return "\n".join(lines) + "\n"
