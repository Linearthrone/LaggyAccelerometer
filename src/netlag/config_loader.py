from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .models import Direction, LatencyProfile, Protocol, Rule, SimulatorConfig


def _profile(data: dict[str, Any] | None) -> LatencyProfile:
    data = data or {}
    return LatencyProfile(
        delay_ms=float(data.get("delay_ms", 0)),
        jitter_ms=float(data.get("jitter_ms", 0)),
        loss_percent=float(data.get("loss_percent", 0)),
    )


def _rule(data: dict[str, Any]) -> Rule:
    protocol = Protocol(data.get("protocol", "any"))
    direction = Direction(data.get("direction", "both"))
    return Rule(
        name=str(data["name"]),
        devices=list(data.get("devices", [])),
        ports=[int(port) for port in data.get("ports", [])],
        protocol=protocol,
        direction=direction,
        profile=_profile(data),
        enabled=bool(data.get("enabled", True)),
    )


def load_config(path: str | Path) -> SimulatorConfig:
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    config = SimulatorConfig(
        interface=raw.get("interface"),
        rules=[_rule(item) for item in raw.get("rules", [])],
        default_profile=_profile(raw.get("default_profile")),
        web_host=str(raw.get("web_host", "127.0.0.1")),
        web_port=int(raw.get("web_port", 8765)),
    )
    config.validate()
    return config


def config_to_dict(config: SimulatorConfig) -> dict[str, Any]:
    return {
        "interface": config.interface,
        "default_profile": {
            "delay_ms": config.default_profile.delay_ms,
            "jitter_ms": config.default_profile.jitter_ms,
            "loss_percent": config.default_profile.loss_percent,
        },
        "web_host": config.web_host,
        "web_port": config.web_port,
        "rules": [
            {
                "name": rule.name,
                "devices": rule.devices,
                "ports": rule.ports,
                "protocol": rule.protocol.value,
                "direction": rule.direction.value,
                "enabled": rule.enabled,
                "delay_ms": rule.profile.delay_ms,
                "jitter_ms": rule.profile.jitter_ms,
                "loss_percent": rule.profile.loss_percent,
            }
            for rule in config.rules
        ],
    }


def save_config(path: str | Path, config: SimulatorConfig) -> None:
    config.validate()
    config_path = Path(path)
    payload = config_to_dict(config)
    with config_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, sort_keys=False, default_flow_style=False)
