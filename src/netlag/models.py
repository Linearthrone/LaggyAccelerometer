from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal


class Protocol(str, Enum):
    ANY = "any"
    TCP = "tcp"
    UDP = "udp"
    ICMP = "icmp"


class Direction(str, Enum):
    BOTH = "both"
    INBOUND = "inbound"
    OUTBOUND = "outbound"


@dataclass
class LatencyProfile:
    delay_ms: float = 0.0
    jitter_ms: float = 0.0
    loss_percent: float = 0.0

    def validate(self) -> None:
        if self.delay_ms < 0:
            raise ValueError("delay_ms must be >= 0")
        if self.jitter_ms < 0:
            raise ValueError("jitter_ms must be >= 0")
        if not 0 <= self.loss_percent <= 100:
            raise ValueError("loss_percent must be between 0 and 100")


@dataclass
class Rule:
    name: str
    devices: list[str] = field(default_factory=list)
    ports: list[int] = field(default_factory=list)
    protocol: Protocol = Protocol.ANY
    direction: Direction = Direction.BOTH
    profile: LatencyProfile = field(default_factory=LatencyProfile)
    enabled: bool = True

    def validate(self) -> None:
        if not self.name.strip():
            raise ValueError("rule name is required")
        for device in self.devices:
            ipaddress.ip_network(device, strict=False)
        for port in self.ports:
            if not 1 <= port <= 65535:
                raise ValueError(f"invalid port: {port}")
        self.profile.validate()

    @property
    def device_networks(self) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
        return [ipaddress.ip_network(device, strict=False) for device in self.devices]


@dataclass
class SimulatorConfig:
    interface: str | None = None
    rules: list[Rule] = field(default_factory=list)
    default_profile: LatencyProfile = field(default_factory=LatencyProfile)
    web_host: str = "127.0.0.1"
    web_port: int = 8765

    def validate(self) -> None:
        self.default_profile.validate()
        for rule in self.rules:
            rule.validate()

    def enabled_rules(self) -> list[Rule]:
        return [rule for rule in self.rules if rule.enabled]


BackendName = Literal["auto", "windows", "linux"]
