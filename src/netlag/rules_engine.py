from __future__ import annotations

import ipaddress
import random
from dataclasses import dataclass

from .models import Direction, LatencyProfile, Protocol, Rule, SimulatorConfig


@dataclass(frozen=True)
class PacketMatch:
    src_ip: str
    dst_ip: str
    src_port: int | None
    dst_port: int | None
    protocol: str
    is_outbound: bool


@dataclass(frozen=True)
class RuleDecision:
    rule_name: str | None
    profile: LatencyProfile
    matched: bool


class RulesEngine:
    def __init__(self, config: SimulatorConfig) -> None:
        self.config = config
        self._rng = random.Random()

    def reload(self, config: SimulatorConfig) -> None:
        config.validate()
        self.config = config

    def decide(self, packet: PacketMatch) -> RuleDecision:
        for rule in self.config.enabled_rules():
            if self._matches(rule, packet):
                return RuleDecision(rule_name=rule.name, profile=rule.profile, matched=True)
        return RuleDecision(
            rule_name=None,
            profile=self.config.default_profile,
            matched=False,
        )

    def should_drop(self, profile: LatencyProfile) -> bool:
        if profile.loss_percent <= 0:
            return False
        return self._rng.uniform(0, 100) < profile.loss_percent

    def sample_delay_ms(self, profile: LatencyProfile) -> float:
        base = profile.delay_ms
        if profile.jitter_ms <= 0:
            return base
        jitter = self._rng.uniform(-profile.jitter_ms, profile.jitter_ms)
        return max(0.0, base + jitter)

    def _matches(self, rule: Rule, packet: PacketMatch) -> bool:
        if not self._device_matches(rule, packet):
            return False
        if not self._direction_matches(rule, packet):
            return False
        if not self._protocol_matches(rule, packet):
            return False
        if rule.ports and not self._port_matches(rule, packet):
            return False
        return True

    def _device_matches(self, rule: Rule, packet: PacketMatch) -> bool:
        if not rule.devices:
            return True
        for network in rule.device_networks:
            if ipaddress.ip_address(packet.src_ip) in network:
                return True
            if ipaddress.ip_address(packet.dst_ip) in network:
                return True
        return False

    def _direction_matches(self, rule: Rule, packet: PacketMatch) -> bool:
        if rule.direction == Direction.BOTH:
            return True
        if not rule.devices:
            if rule.direction == Direction.OUTBOUND:
                return packet.is_outbound
            return not packet.is_outbound

        src_match = self._ip_in_rule_devices(rule, packet.src_ip)
        dst_match = self._ip_in_rule_devices(rule, packet.dst_ip)
        if rule.direction == Direction.OUTBOUND:
            return src_match
        return dst_match

    def _ip_in_rule_devices(self, rule: Rule, ip: str) -> bool:
        address = ipaddress.ip_address(ip)
        return any(address in network for network in rule.device_networks)

    def _protocol_matches(self, rule: Rule, packet: PacketMatch) -> bool:
        if rule.protocol == Protocol.ANY:
            return True
        return packet.protocol.lower() == rule.protocol.value

    def _port_matches(self, rule: Rule, packet: PacketMatch) -> bool:
        ports = set(rule.ports)
        if packet.src_port in ports or packet.dst_port in ports:
            return True
        return False
