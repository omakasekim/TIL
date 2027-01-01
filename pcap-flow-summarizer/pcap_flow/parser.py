import socket
import struct
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterator, List, Optional, Set, Tuple


class TCPState(Enum):
    LISTEN = "LISTEN"
    SYN_SENT = "SYN_SENT"
    SYN_RECEIVED = "SYN_RECEIVED"
    ESTABLISHED = "ESTABLISHED"
    FIN_WAIT = "FIN_WAIT"
    CLOSED = "CLOSED"


@dataclass
class FlowKey:
    src_ip: str
    dst_ip: str
    src_port: int
    dst_port: int
    protocol: str

    def canonical(self) -> Tuple[str, str, int, int, str]:
        endpoint_a = (self.src_ip, self.src_port)
        endpoint_b = (self.dst_ip, self.dst_port)
        if endpoint_a <= endpoint_b:
            return (self.src_ip, self.dst_ip, self.src_port, self.dst_port, self.protocol)
        return (self.dst_ip, self.src_ip, self.dst_port, self.src_port, self.protocol)


@dataclass
class FlowStats:
    packet_count: int = 0
    total_bytes: int = 0
    start_ts: float = 0.0
    end_ts: float = 0.0
    tcp_state: TCPState = TCPState.LISTEN
    packet_sizes: List[int] = field(default_factory=list)
    inter_arrival_times: List[float] = field(default_factory=list)

    def mean_iat(self) -> float:
        if not self.inter_arrival_times:
            return 0.0
        return sum(self.inter_arrival_times) / len(self.inter_arrival_times)

    def variance_iat(self) -> float:
        if len(self.inter_arrival_times) < 2:
            return 0.0
        mean = self.mean_iat()
        return sum((x - mean) ** 2 for x in self.inter_arrival_times) / (len(self.inter_arrival_times) - 1)


@dataclass
class CapturedPacket:
    ts_ns: int
    data: bytes
    wire_length: int  # length on the network; data is shorter when the snap length cut it


@dataclass
class Segment:
    """Network and transport fields of one packet."""
    key: FlowKey
    flags: int = 0
    seq: int = 0
    ack: int = 0
    payload_length: int = 0
    fragment_id: Optional[Tuple] = None  # set when the packet is an IP fragment
    is_later_fragment: bool = False      # a later fragment carries no port numbers


@dataclass
class CaptureSummary:
    flows: Dict[Tuple, FlowStats]
    packet_count: int = 0
    skipped_count: int = 0  # not IPv4 or IPv6, or cut before the addresses
    is_truncated: bool = False  # the file ends in the middle of a record


class PcapReader:
    """Reads classic pcap files: both byte orders, microsecond and nanosecond timestamps."""

    FORMATS = {
        b"\xd4\xc3\xb2\xa1": ("<", 1000),
        b"\xa1\xb2\xc3\xd4": (">", 1000),
        b"\x4d\x3c\xb2\xa1": ("<", 1),
        b"\xa1\xb2\x3c\x4d": (">", 1),
    }

    def __init__(self, filename: str):
        self.filename = filename
        self.link_type = 1
        self.is_truncated = False

    def read_packets(self) -> Iterator[CapturedPacket]:
        """Yields every complete record. Raises ValueError when the file is not a pcap file."""
        self.is_truncated = False
        with open(self.filename, "rb") as f:
            global_header = f.read(24)
            magic = global_header[:4]
            if magic == b"\x0a\x0d\x0d\x0a":
                raise ValueError("pcapng files are not supported; convert with: editcap -F pcap in.pcapng out.pcap")
            if magic not in self.FORMATS or len(global_header) < 24:
                raise ValueError("not a pcap file")
            endian, ns_per_tick = self.FORMATS[magic]
            self.link_type = struct.unpack(endian + "I", global_header[20:24])[0] & 0xFFFF

            while True:
                p_header = f.read(16)
                if not p_header:
                    break
                if len(p_header) < 16:
                    self.is_truncated = True
                    break
                ts_sec, ts_frac, incl_len, orig_len = struct.unpack(endian + "IIII", p_header)
                data = f.read(incl_len)
                if len(data) < incl_len:
                    self.is_truncated = True
                    break
                yield CapturedPacket(ts_sec * 1_000_000_000 + ts_frac * ns_per_tick, data, max(orig_len, incl_len))

    def parse_packets(self) -> Iterator[Tuple[float, bytes]]:
        for packet in self.read_packets():
            yield packet.ts_ns / 1_000_000_000, packet.data


class TCPTracker:
    """Follows one TCP conversation from the segments of both directions."""

    FIN, SYN, RST, ACK = 0x01, 0x02, 0x04, 0x10

    def __init__(self) -> None:
        self.state = TCPState.LISTEN
        self.fin_end: Dict[Tuple[str, int], int] = {}  # sender -> sequence number after its FIN
        self.fin_acked: Set[Tuple[str, int]] = set()

    def update(self, seg: Segment) -> TCPState:
        sender = (seg.key.src_ip, seg.key.src_port)
        receiver = (seg.key.dst_ip, seg.key.dst_port)
        if seg.flags & self.RST:
            self.state = TCPState.CLOSED
        elif seg.flags & self.SYN:
            if not seg.flags & self.ACK:
                # A repeated SYN changes nothing; after a close it opens a new connection.
                if self.state in (TCPState.LISTEN, TCPState.FIN_WAIT, TCPState.CLOSED):
                    self.fin_end.clear()
                    self.fin_acked.clear()
                    self.state = TCPState.SYN_SENT
            elif self.state in (TCPState.LISTEN, TCPState.SYN_SENT):
                self.state = TCPState.SYN_RECEIVED
        elif self.state is not TCPState.CLOSED:
            if seg.flags & self.ACK and self.state in (TCPState.LISTEN, TCPState.SYN_SENT, TCPState.SYN_RECEIVED):
                # From LISTEN: the capture started in the middle of the connection.
                self.state = TCPState.ESTABLISHED
            if seg.flags & self.FIN:
                self.fin_end[sender] = (seg.seq + seg.payload_length + 1) & 0xFFFFFFFF
                self.state = TCPState.FIN_WAIT
            if seg.flags & self.ACK and receiver in self.fin_end:
                if (seg.ack - self.fin_end[receiver]) & 0xFFFFFFFF < 0x80000000:
                    self.fin_acked.add(receiver)
            if len(self.fin_acked) == 2:
                self.state = TCPState.CLOSED
        return self.state


class FlowSummarizer:
    VLAN_TYPES = (0x8100, 0x88A8, 0x9100)
    RAW_IP_LINKS = (12, 14, 101, 228, 229)
    # Link types: BSD loopback, Ethernet, raw IP, Linux "any" device (SLL, SLL2).
    LINK_TYPES = (0, 1, 113, 276) + RAW_IP_LINKS

    @classmethod
    def _network_payload(cls, data: bytes, link_type: int) -> bytes:
        """Returns the IPv4 or IPv6 packet inside a frame, or nothing."""
        if link_type == 1:
            offset = 12
            while int.from_bytes(data[offset:offset + 2], "big") in cls.VLAN_TYPES:
                offset += 4
            ether_type, payload = data[offset:offset + 2], data[offset + 2:]
        elif link_type == 113:
            ether_type, payload = data[14:16], data[16:]
        elif link_type == 276:
            ether_type, payload = data[:2], data[20:]
        else:
            payload = data[4:] if link_type == 0 else data
            version = payload[0] >> 4 if payload else 0
            ether_type = {4: b"\x08\x00", 6: b"\x86\xdd"}.get(version, b"")
        return payload if ether_type in (b"\x08\x00", b"\x86\xdd") else b""

    @staticmethod
    def _transport(src: str, dst: str, proto: int, body: bytes, length: int,
                   fragment: Optional[Tuple[int, int]]) -> Segment:
        """body: captured bytes after the IP headers; length: how many there were on the network."""
        name = {6: "TCP", 17: "UDP"}.get(proto, "OTHER")
        seg = Segment(FlowKey(src, dst, 0, 0, name))
        if fragment is not None:
            ident, offset = fragment
            seg.fragment_id = (src, dst, proto, ident)
            seg.is_later_fragment = offset > 0
            if offset > 0:
                return seg
        if name != "OTHER" and len(body) >= 4:
            seg.key.src_port, seg.key.dst_port = struct.unpack("!HH", body[:4])
        if name == "TCP" and len(body) >= 14:
            seg.seq, seg.ack = struct.unpack("!II", body[4:12])
            seg.flags = body[13]
            seg.payload_length = max(0, length - (body[12] >> 4) * 4)
        return seg

    @classmethod
    def _dissect_ipv4(cls, packet: bytes) -> Optional[Segment]:
        if len(packet) < 20 or packet[0] >> 4 != 4 or packet[0] & 0x0F < 5:
            return None
        header_length = (packet[0] & 0x0F) * 4
        total_length, ident, frag = struct.unpack("!HHH", packet[2:8])
        fragment = (ident, frag & 0x1FFF) if frag & 0x3FFF else None
        length = (total_length or len(packet)) - header_length
        return cls._transport(socket.inet_ntoa(packet[12:16]), socket.inet_ntoa(packet[16:20]),
                              packet[9], packet[header_length:], length, fragment)

    @classmethod
    def _dissect_ipv6(cls, packet: bytes) -> Optional[Segment]:
        if len(packet) < 40 or packet[0] >> 4 != 6:
            return None
        length = int.from_bytes(packet[4:6], "big") or len(packet) - 40
        proto, offset = packet[6], 40
        fragment = None
        # Extension headers: hop-by-hop, routing, fragment, authentication, destination options.
        while proto in (0, 43, 44, 51, 60) and len(packet) >= offset + 8:
            size = (packet[offset + 1] + 1) * 8
            if proto == 51:
                size = (packet[offset + 1] + 2) * 4
            elif proto == 44:
                size = 8
                frag, ident = struct.unpack("!HI", packet[offset + 2:offset + 8])
                if frag & 0xFFF9:
                    fragment = (ident, frag >> 3)
            proto = packet[offset]
            offset += size
            if fragment is not None and fragment[1] > 0:
                break
        return cls._transport(socket.inet_ntop(socket.AF_INET6, packet[8:24]),
                              socket.inet_ntop(socket.AF_INET6, packet[24:40]),
                              proto, packet[offset:], length - (offset - 40), fragment)

    @classmethod
    def dissect(cls, data: bytes, link_type: int = 1) -> Optional[Segment]:
        packet = cls._network_payload(data, link_type)
        if not packet:
            return None
        return cls._dissect_ipv4(packet) if packet[0] >> 4 == 4 else cls._dissect_ipv6(packet)

    @classmethod
    def dissect_ipv4_packet(cls, data: bytes) -> Optional[Tuple[FlowKey, int]]:
        """Flow key and TCP flags of an IPv4 packet in an Ethernet frame."""
        packet = cls._network_payload(data, 1)
        seg = cls._dissect_ipv4(packet) if packet else None
        return None if seg is None else (seg.key, seg.flags)

    @classmethod
    def scan(cls, pcap_path: str) -> CaptureSummary:
        reader = PcapReader(pcap_path)
        flows: Dict[Tuple, FlowStats] = {}
        summary = CaptureSummary(flows)
        last_ns: Dict[Tuple, int] = {}
        trackers: Dict[Tuple, TCPTracker] = {}
        fragment_ports: Dict[Tuple, Tuple[int, int]] = {}

        for packet in reader.read_packets():
            if reader.link_type not in cls.LINK_TYPES:
                raise ValueError(f"unsupported link type {reader.link_type}")
            summary.packet_count += 1
            seg = cls.dissect(packet.data, reader.link_type)
            if seg is None:
                summary.skipped_count += 1
                continue
            flow_key = seg.key
            if seg.is_later_fragment:
                flow_key.src_port, flow_key.dst_port = fragment_ports.get(seg.fragment_id, (0, 0))
            elif seg.fragment_id is not None:
                fragment_ports[seg.fragment_id] = (flow_key.src_port, flow_key.dst_port)

            canonical_key = flow_key.canonical()
            ts = packet.ts_ns / 1_000_000_000
            if canonical_key not in flows:
                st = flows[canonical_key] = FlowStats(start_ts=ts)
            else:
                st = flows[canonical_key]
                # Whole nanoseconds: a float since 1970 is only good to about 0.24 microseconds.
                st.inter_arrival_times.append(max(0, packet.ts_ns - last_ns[canonical_key]) / 1_000_000_000)
            last_ns[canonical_key] = packet.ts_ns
            st.packet_count += 1
            st.total_bytes += packet.wire_length
            st.end_ts = ts
            st.packet_sizes.append(packet.wire_length)

            if flow_key.protocol == "TCP" and not seg.is_later_fragment:
                st.tcp_state = trackers.setdefault(canonical_key, TCPTracker()).update(seg)

        summary.is_truncated = reader.is_truncated
        return summary

    @classmethod
    def summarize(cls, pcap_path: str) -> Dict[Tuple, FlowStats]:
        return cls.scan(pcap_path).flows
