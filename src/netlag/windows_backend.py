from __future__ import annotations

import heapq
import socket
import struct
import threading
import time
from dataclasses import dataclass
from typing import Any

from .rules_engine import PacketMatch, RulesEngine
from .simulator import LatencySimulator


def _parse_ports(raw: bytes) -> tuple[int | None, int | None]:
    if len(raw) < 20:
        return None, None
    protocol = raw[9]
    ihl = (raw[0] & 0x0F) * 4
    if protocol == 6 and len(raw) >= ihl + 4:
        src_port, dst_port = struct.unpack("!HH", raw[ihl : ihl + 4])
        return src_port, dst_port
    if protocol == 17 and len(raw) >= ihl + 4:
        src_port, dst_port = struct.unpack("!HH", raw[ihl : ihl + 4])
        return src_port, dst_port
    return None, None


def _protocol_name(raw: bytes) -> str:
    if len(raw) < 10:
        return "unknown"
    mapping = {6: "tcp", 17: "udp", 1: "icmp"}
    return mapping.get(raw[9], "other")


def _endpoint_ips(raw: bytes) -> tuple[str, str]:
    if len(raw) < 20:
        return "0.0.0.0", "0.0.0.0"
    src = socket.inet_ntoa(raw[12:16])
    dst = socket.inet_ntoa(raw[16:20])
    return src, dst


@dataclass(order=True)
class _DelayedPacket:
    release_at: float
    packet: Any = None  # pydivert.Packet, compared by release_at only


class WindowsLatencySimulator(LatencySimulator):
    """WinDivert-based simulator for Windows gateway or inline testing."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._handle = None
        self._local_networks: list[str] = []
        self._delay_lock = threading.Lock()
        self._delay_queue: list[_DelayedPacket] = []
        self._sender_thread: threading.Thread | None = None

    def cleanup(self) -> None:
        if self._handle is not None:
            try:
                self._handle.close()
            except Exception:
                pass
            self._handle = None
        with self._delay_lock:
            self._delay_queue.clear()

    def _run(self) -> None:
        try:
            import pydivert
        except ImportError as exc:
            raise RuntimeError(
                "pydivert is required on Windows. Install with: pip install pydivert"
            ) from exc

        self._local_networks = self._discover_local_networks()
        self._sender_thread = threading.Thread(
            target=self._sender_loop, name="netlag-delay-sender", daemon=True
        )
        self._sender_thread.start()

        filter_expr = "ip and (tcp or udp or icmp)"
        with pydivert.WinDivert(filter_expr) as handle:
            self._handle = handle
            while not self._stop_event.is_set():
                try:
                    packet = handle.recv()
                except pydivert.WinDivertError:
                    if self._stop_event.is_set():
                        break
                    continue
                self._process_packet(handle, packet)

    def _process_packet(self, handle: Any, packet: Any) -> None:
        self.stats.packets_seen += 1
        raw = packet.raw
        src_ip, dst_ip = _endpoint_ips(raw)
        src_port, dst_port = _parse_ports(raw)
        protocol = _protocol_name(raw)
        is_outbound = self._is_outbound(src_ip)

        match = PacketMatch(
            src_ip=src_ip,
            dst_ip=dst_ip,
            src_port=src_port,
            dst_port=dst_port,
            protocol=protocol,
            is_outbound=is_outbound,
        )
        decision = self.engine.decide(match)
        if decision.matched:
            self.stats.packets_matched += 1

        profile = decision.profile
        if profile.delay_ms == 0 and profile.jitter_ms == 0 and profile.loss_percent == 0:
            handle.send(packet)
            self.stats.packets_passed += 1
            return

        if self.engine.should_drop(profile):
            self.stats.packets_dropped += 1
            return

        delay_ms = self.engine.sample_delay_ms(profile)
        if delay_ms <= 0:
            handle.send(packet)
            self.stats.packets_passed += 1
            return

        release_at = time.monotonic() + (delay_ms / 1000.0)
        with self._delay_lock:
            heapq.heappush(self._delay_queue, _DelayedPacket(release_at, packet))
        self.stats.packets_delayed += 1

    def _sender_loop(self) -> None:
        import pydivert

        while not self._stop_event.is_set():
            packet = None
            wait_for = 0.01
            with self._delay_lock:
                if self._delay_queue:
                    next_item = self._delay_queue[0]
                    now = time.monotonic()
                    if next_item.release_at <= now:
                        packet = heapq.heappop(self._delay_queue).packet
                    else:
                        wait_for = min(0.05, next_item.release_at - now)
            if packet is not None and self._handle is not None:
                try:
                    self._handle.send(packet)
                    self.stats.packets_passed += 1
                except pydivert.WinDivertError:
                    pass
            else:
                time.sleep(wait_for)

    def _discover_local_networks(self) -> list[str]:
        networks: list[str] = []
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None):
                if info[0] == socket.AF_INET:
                    ip = info[4][0]
                    if ip.startswith("127."):
                        continue
                    networks.append(ip)
        except OSError:
            pass
        return networks

    def _is_outbound(self, src_ip: str) -> bool:
        if src_ip.startswith("127."):
            return True
        return src_ip in self._local_networks
