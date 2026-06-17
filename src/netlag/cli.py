from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

from .config_loader import load_config, save_config
from .simulator import create_simulator, detect_backend


DEFAULT_CONFIG = Path("config/rules.yaml")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="netlag",
        description="Network latency simulator for device and port-specific testing.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_config_argument(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument(
            "--config",
            type=Path,
            default=DEFAULT_CONFIG,
            help="Path to YAML rules file",
        )

    run_parser = subparsers.add_parser("run", help="Start the latency simulator")
    add_config_argument(run_parser)
    run_parser.add_argument(
        "--backend",
        choices=["auto", "windows", "linux"],
        default="auto",
        help="Simulator backend",
    )
    run_parser.add_argument(
        "--web",
        action="store_true",
        help="Also start the web control panel",
    )

    validate_parser = subparsers.add_parser("validate", help="Validate the rules file")
    add_config_argument(validate_parser)

    backend_parser = subparsers.add_parser("backend", help="Print detected backend")

    stats_parser = subparsers.add_parser("stats", help="Reserved for web/remote stats polling")
    add_config_argument(stats_parser)

    apply_parser = subparsers.add_parser(
        "apply-linux",
        help="Apply Linux tc/nft rules once without staying attached",
    )
    add_config_argument(apply_parser)
    apply_parser.add_argument(
        "--interface",
        required=True,
        help="Network interface to shape (for example eth0)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "backend":
        print(detect_backend())
        return 0

    config_path = args.config

    if args.command == "validate":
        config = load_config(config_path)
        print(f"Valid config: {len(config.rules)} rule(s)")
        for rule in config.rules:
            state = "enabled" if rule.enabled else "disabled"
            print(
                f"  - {rule.name} [{state}] "
                f"delay={rule.profile.delay_ms}ms "
                f"jitter={rule.profile.jitter_ms}ms "
                f"loss={rule.profile.loss_percent}%"
            )
        return 0

    if args.command == "apply-linux":
        config = load_config(config_path)
        config.interface = args.interface
        simulator = create_simulator(config, backend="linux")
        simulator._apply_rules()
        simulator._applied = True
        print(f"Applied Linux shaping rules on {args.interface}")
        return 0

    if args.command == "run":
        config = load_config(config_path)
        simulator = create_simulator(config, backend=args.backend)
        web_server = None

        if args.web:
            from .web import start_web_server

            web_server = start_web_server(config_path, simulator, config)

        def shutdown(_signum: int | None = None, _frame: object | None = None) -> None:
            print("\nStopping simulator...")
            simulator.stop()
            if web_server is not None:
                web_server.should_exit = True
            sys.exit(0)

        signal.signal(signal.SIGINT, shutdown)
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, shutdown)

        print(f"Backend: {args.backend if args.backend != 'auto' else detect_backend()}")
        print(f"Loaded {len(config.enabled_rules())} enabled rule(s) from {config_path}")
        if args.web:
            print(f"Web UI: http://{config.web_host}:{config.web_port}")
        print("Press Ctrl+C to stop.\n")

        simulator.start()
        try:
            while simulator.running:
                stats = simulator.stats.snapshot()
                print(
                    f"seen={stats['packets_seen']} matched={stats['packets_matched']} "
                    f"dropped={stats['packets_dropped']} delayed={stats['packets_delayed']} "
                    f"passed={stats['packets_passed']} uptime={stats['uptime_seconds']}s",
                    end="\r",
                    flush=True,
                )
                time.sleep(1)
        except KeyboardInterrupt:
            shutdown()
        return 0

    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
