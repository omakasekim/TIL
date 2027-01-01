import re
import secrets
import socket
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Tuple

@dataclass
class DNSRecord:
    name: str
    record_type: str
    ttl: int
    data: str

@dataclass
class DNSResponse:
    rcode: int
    answers: List[DNSRecord] = field(default_factory=list)
    authorities: List[DNSRecord] = field(default_factory=list)
    additionals: List[DNSRecord] = field(default_factory=list)
    truncated: bool = False

@dataclass
class ResolverResult:
    resolver: str
    address: str
    ok: bool
    detail: str
    a_records: FrozenSet[str] = frozenset()

class RFC1035Dissector:
    """
    Pure Python RFC 1035 wire-format DNS dissector.
    Handles message compression pointer chasing (0xC0) and
    Type A (IPv4), AAAA (IPv6), CNAME, NS, MX, SOA and TXT records;
    the data of any other type is given as hex.
    Raises ValueError for malformed or cut-off packets.
    """
    TYPE_NAMES = {1: "A", 2: "NS", 5: "CNAME", 6: "SOA", 15: "MX", 16: "TXT", 28: "AAAA"}

    @staticmethod
    def _label_text(raw: bytes) -> str:
        # RFC 1035 section 5.1: '.' and '\' are escaped, other unprintable bytes are \DDD.
        return "".join(
            "\\" + chr(b) if b in b".\\" else chr(b) if 0x21 <= b <= 0x7E else f"\\{b:03d}" for b in raw)

    @classmethod
    def decode_name(cls, buffer: bytes, offset: int) -> Tuple[str, int]:
        """Returns the name at offset and the number of bytes it takes up there."""
        labels = []
        initial_offset = offset
        consumed = None
        segment_start = offset
        wire_length = 1

        while True:
            if offset >= len(buffer):
                raise ValueError("DNS name runs past the end of the packet")
            length = buffer[offset]
            if length == 0:
                if consumed is None:
                    consumed = offset + 1 - initial_offset
                return ".".join(labels), consumed
            if (length & 0xC0) == 0xC0:
                # Compression pointer
                if offset + 2 > len(buffer):
                    raise ValueError("DNS name runs past the end of the packet")
                pointer = struct.unpack("!H", buffer[offset:offset + 2])[0] & 0x3FFF
                # A pointer refers to a prior name, so each jump must go further
                # back than the last one. This also rules out pointer loops.
                if pointer >= segment_start:
                    raise ValueError("DNS compression pointer does not point backwards")
                if consumed is None:
                    consumed = offset + 2 - initial_offset
                offset = segment_start = pointer
            elif length & 0xC0:
                raise ValueError(f"unknown DNS label type 0x{length & 0xC0:02x}")
            else:
                raw = buffer[offset + 1:offset + 1 + length]
                if len(raw) < length:
                    raise ValueError("DNS name runs past the end of the packet")
                wire_length += length + 1
                if wire_length > 255:
                    raise ValueError("DNS name is longer than 255 bytes")
                labels.append(cls._label_text(raw))
                offset += 1 + length

    @classmethod
    def _rdata_text(cls, packet: bytes, rtype: int, start: int, rdlength: int) -> str:
        raw = packet[start:start + rdlength]

        def name_at(pos: int) -> Tuple[str, int]:
            name, used = cls.decode_name(packet, pos)
            return name or ".", pos + used

        if rtype == 1 and rdlength == 4:  # A
            return socket.inet_ntoa(raw)
        if rtype == 28 and rdlength == 16:  # AAAA
            return socket.inet_ntop(socket.AF_INET6, raw)
        end = start + rdlength
        if rtype in (2, 5):  # NS, CNAME
            text, pos = name_at(start)
        elif rtype == 15 and rdlength >= 3:  # MX
            host, pos = name_at(start + 2)
            text = f"{struct.unpack('!H', raw[:2])[0]} {host}"
        elif rtype == 6:  # SOA
            mname, pos = name_at(start)
            rname, pos = name_at(pos)
            if pos + 20 != end:
                raise ValueError("malformed SOA record")
            text = " ".join([mname, rname, *map(str, struct.unpack("!5I", packet[pos:end]))])
            pos = end
        elif rtype == 16:  # TXT: one or more length-prefixed strings
            strings = []
            pos = start
            while pos < end:
                strings.append(packet[pos + 1:min(end, pos + 1 + packet[pos])])
                pos += 1 + packet[pos]
            text = b"".join(strings).decode("utf-8", errors="backslashreplace")
        else:
            return raw.hex()
        if pos != end:
            raise ValueError(f"malformed {cls.TYPE_NAMES[rtype]} record")
        return text

    @classmethod
    def parse_packet(cls, packet: bytes) -> DNSResponse:
        if len(packet) < 12:
            raise ValueError("DNS packet too short for 12-byte header")
        _, flags, qdcount, ancount, nscount, arcount = struct.unpack("!HHHHHH", packet[:12])
        rcode = flags & 0x0F
        truncated = bool(flags & 0x0200)

        offset = 12
        # Skip questions
        for _ in range(qdcount):
            _, consumed = cls.decode_name(packet, offset)
            offset += consumed + 4  # QTYPE (2) + QCLASS (2)

        def parse_rr_section(count: int) -> List[DNSRecord]:
            nonlocal offset
            records = []
            for _ in range(count):
                if offset >= len(packet) and truncated:
                    break  # the server left whole records out and said so
                name, consumed = cls.decode_name(packet, offset)
                offset += consumed
                if offset + 10 > len(packet):
                    raise ValueError("DNS record runs past the end of the packet")
                rtype, rclass, ttl, rdlength = struct.unpack("!HHIH", packet[offset:offset + 10])
                offset += 10
                if offset + rdlength > len(packet):
                    raise ValueError("DNS record runs past the end of the packet")
                type_str = cls.TYPE_NAMES.get(rtype, f"TYPE_{rtype}")
                data_str = cls._rdata_text(packet, rtype, offset, rdlength)
                offset += rdlength
                records.append(DNSRecord(name=name, record_type=type_str, ttl=ttl, data=data_str))
            return records

        answers = parse_rr_section(ancount)
        auths = parse_rr_section(nscount)
        adds = parse_rr_section(arcount)

        return DNSResponse(rcode=rcode, answers=answers, authorities=auths, additionals=adds, truncated=truncated)

class DNSTracker:
    RESOLVERS = {
        "Cloudflare": "1.1.1.1",
        "Google": "8.8.8.8",
        "Quad9": "9.9.9.9",
        "OpenDNS": "208.67.222.222",
    }
    RCODE_NAMES = {1: "FORMERR", 2: "SERVFAIL", 3: "NXDOMAIN", 4: "NOTIMP", 5: "REFUSED"}
    LABEL_RE = re.compile(rb"[A-Za-z0-9_-]{1,63}|\*")

    def __init__(self, timeout: float = 2.0, attempts: int = 2):
        self.timeout = timeout
        self.attempts = attempts

    @classmethod
    def build_a_query(cls, hostname: str, query_id: Optional[int] = None) -> bytes:
        """Builds a recursive A query. Without query_id a random one is used."""
        if query_id is None:
            query_id = secrets.randbelow(1 << 16)
        header = struct.pack("!HHHHHH", query_id, 0x0100, 1, 0, 0, 0)
        name = hostname[:-1] if hostname.endswith(".") else hostname
        try:
            labels = name.encode("idna").split(b".")
        except UnicodeError as exc:
            raise ValueError(f"invalid host name {hostname!r}: {exc}") from exc
        if not all(cls.LABEL_RE.fullmatch(label) for label in labels):
            raise ValueError(f"invalid host name {hostname!r}")
        qname = b"".join(bytes([len(label)]) + label for label in labels) + b"\x00"
        if len(qname) > 255:
            raise ValueError(f"invalid host name {hostname!r}: longer than 255 bytes")
        question = qname + struct.pack("!HH", 1, 1)
        return header + question

    @staticmethod
    def _answers_query(packet: bytes, query: bytes) -> bool:
        """True if packet is a response with the ID and the question of query."""
        if len(packet) < 12 or packet[:2] != query[:2] or not packet[2] & 0x80:
            return False
        if packet[4:6] == b"\x00\x00":
            return packet[3] & 0x0F != 0  # an error reply may leave the question out
        return packet[12:len(query)].lower() == query[12:].lower()

    def _exchange(self, query: bytes, resolver_ip: str, port: int) -> DNSResponse:
        family = socket.AF_INET6 if ":" in resolver_ip else socket.AF_INET
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            sock.connect((resolver_ip, port))  # the kernel then drops datagrams from other hosts
            for _ in range(self.attempts):
                sock.send(query)
                deadline = time.monotonic() + self.timeout
                while True:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        break
                    sock.settimeout(left)
                    try:
                        packet = sock.recv(65535)
                    except socket.timeout:
                        break
                    if self._answers_query(packet, query):
                        return RFC1035Dissector.parse_packet(packet)
        raise TimeoutError(f"no answer after {self.attempts} attempt(s) of {self.timeout:g} s")

    def lookup(self, hostname: str, resolver_ip: str, port: int = 53) -> DNSResponse:
        """Asks one resolver for the A records of hostname over UDP. Raises
        ValueError for a bad host name or packet and OSError (which includes
        TimeoutError) if no answer arrives."""
        return self._exchange(self.build_a_query(hostname), resolver_ip, port)

    def inspect(self, hostname: str, resolver_ip: str, port: int = 53, resolver: str = "") -> ResolverResult:
        """Like lookup, but turns every failure except a bad host name into a result."""
        query = self.build_a_query(hostname)

        def result(ok, detail, a_records=frozenset()):
            return ResolverResult(resolver or resolver_ip, resolver_ip, ok, detail, a_records)

        try:
            response = self._exchange(query, resolver_ip, port)
        except ValueError as exc:
            return result(False, f"malformed answer: {exc}")
        except OSError as exc:
            return result(False, str(exc))
        if response.rcode:
            return result(False, self.RCODE_NAMES.get(response.rcode, f"RCODE {response.rcode}"))
        if response.truncated:
            return result(False, "answer too long for a UDP datagram")
        a_records = frozenset(r.data for r in response.answers if r.record_type == "A")
        if not a_records:
            return result(False, "no A record")
        return result(True, f"Answer Count: {len(response.answers)}", a_records)

    def query_resolver(self, hostname: str, resolver_ip: str, port: int = 53) -> Tuple[bool, str]:
        """Returns (True, 'Answer Count: N') or (False, reason)."""
        result = self.inspect(hostname, resolver_ip, port)
        return result.ok, result.detail

    def check_all(self, hostname: str) -> List[ResolverResult]:
        """Asks every resolver in RESOLVERS at the same time; results are in that order."""
        self.build_a_query(hostname)  # a bad name fails here, before any packet is sent
        with ThreadPoolExecutor(max_workers=max(1, len(self.RESOLVERS))) as pool:
            jobs = [pool.submit(self.inspect, hostname, ip, 53, name) for name, ip in self.RESOLVERS.items()]
            return [job.result() for job in jobs]

    @staticmethod
    def group_by_answer(results: List[ResolverResult]) -> Dict[FrozenSet[str], List[str]]:
        """Maps each distinct set of A records to the resolvers that gave it.
        More than one group means that the resolvers disagree."""
        groups: Dict[FrozenSet[str], List[str]] = {}
        for r in results:
            if r.ok:
                groups.setdefault(r.a_records, []).append(r.resolver)
        return groups
