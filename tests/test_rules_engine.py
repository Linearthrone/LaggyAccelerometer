from netlag.models import Direction, LatencyProfile, Protocol, Rule, SimulatorConfig
from netlag.rules_engine import PacketMatch, RulesEngine


def test_rule_matches_console_ip_and_port() -> None:
    config = SimulatorConfig(
        rules=[
            Rule(
                name="xbox",
                devices=["192.168.1.50/32"],
                ports=[3074],
                protocol=Protocol.UDP,
                direction=Direction.BOTH,
                profile=LatencyProfile(delay_ms=50, jitter_ms=10, loss_percent=1),
            )
        ]
    )
    engine = RulesEngine(config)
    decision = engine.decide(
        PacketMatch(
            src_ip="192.168.1.50",
            dst_ip="52.1.2.3",
            src_port=3074,
            dst_port=3074,
            protocol="udp",
            is_outbound=True,
        )
    )
    assert decision.matched
    assert decision.rule_name == "xbox"
    assert decision.profile.delay_ms == 50


def test_inbound_direction_only() -> None:
    config = SimulatorConfig(
        rules=[
            Rule(
                name="ps5-in",
                devices=["192.168.1.51/32"],
                ports=[3478],
                protocol=Protocol.UDP,
                direction=Direction.INBOUND,
                profile=LatencyProfile(delay_ms=20),
            )
        ]
    )
    engine = RulesEngine(config)
    inbound = engine.decide(
        PacketMatch("52.1.2.3", "192.168.1.51", 3478, 3478, "udp", False)
    )
    outbound = engine.decide(
        PacketMatch("192.168.1.51", "52.1.2.3", 3478, 3478, "udp", True)
    )
    assert inbound.matched
    assert not outbound.matched


def test_default_profile_when_no_match() -> None:
    config = SimulatorConfig(
        default_profile=LatencyProfile(delay_ms=5),
        rules=[],
    )
    engine = RulesEngine(config)
    decision = engine.decide(
        PacketMatch("10.0.0.2", "10.0.0.3", 1234, 443, "tcp", True)
    )
    assert not decision.matched
    assert decision.profile.delay_ms == 5
