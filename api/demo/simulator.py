"""A scripted caller that places a real SIP call to the local LiveKit SIP service.

INVITE, ACK, BYE and G.711 audio over RTP are genuine, so the trunk, dispatch rule, room, agent, tools and trace all run
as they would for a carrier. The caller's words are not speech: each line is sent as a short two-digit tone pattern
that the demo worker's recognizer looks up in demo/simulated_calls.json. Nothing leaves this machine.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import math
import re
import secrets
import socket
import struct
from uuid import uuid4

from demo.store import FIXTURES

SCRIPT = json.loads((FIXTURES / "simulated_calls.json").read_text())
FRAME = 160  # 20 ms at 8 kHz
KEYS = {key: (low, high) for low, row in zip((697, 770, 852, 941), ("123", "456", "789", "*0#"))
        for high, key in zip((1209, 1336, 1477), row)}


def encode_ulaw(sample):
    sign = 0x80 if sample < 0 else 0
    sample = min(abs(sample), 32635) + 132
    exponent = sample.bit_length() - 8
    return ~(sign | exponent << 4 | (sample >> (exponent + 3)) & 0x0F) & 0xFF


def decode_ulaw(byte):
    byte = ~byte & 0xFF
    value = (((byte & 0x0F) << 3) + 132 << (byte >> 4 & 7)) - 132
    return -value if byte & 0x80 else value


DECODED = [decode_ulaw(b) for b in range(256)]


def line_audio(code):
    """The two-digit line code, sent twice so the recognizer can reject a partial read."""
    pcm = []
    for key in code * 2:
        low, high = KEYS[key]
        pcm += [int(7000 * (math.sin(2 * math.pi * low * n / 8000) + math.sin(2 * math.pi * high * n / 8000))) for n in range(800)]
        pcm += [0] * 400
    audio = bytes(map(encode_ulaw, pcm))
    return [audio[i:i + FRAME].ljust(FRAME, b"\xff") for i in range(0, len(audio), FRAME)]


class CallFailed(Exception):
    pass


class Datagrams(asyncio.DatagramProtocol):
    def __init__(self, receive):
        self.receive = receive

    def datagram_received(self, data, address):
        self.receive(data, address)


def parse_message(data):
    head, _, body = data.decode("utf-8", "replace").partition("\r\n\r\n")
    first, *lines = head.split("\r\n")
    headers = [(name.strip(), value.strip()) for name, _, value in (line.partition(":") for line in lines)]
    return first, headers, body


def header(headers, name):
    return next((value for key, value in headers if key.lower() == name.lower()), "")


class SimulatedCall:
    def __init__(self, scenario, host, port):
        self.id, self.scenario, self.script = str(uuid4()), scenario, SCRIPT["scenarios"][scenario]
        self.host, self.port = host, port
        self.state, self.error, self.trace_id = "dialing", None, None
        self.started_at = datetime.now(timezone.utc)
        self.events = []
        self.tag, self.sip_call_id = secrets.token_hex(6), secrets.token_hex(12)
        self.answer = None
        self.target, self.remote_to = f"sip:{SCRIPT['called_number']}@{host}", ""
        self.hung_up = asyncio.Event()
        self.outgoing = asyncio.Queue()
        self.voice_started = self.voice_seen = None

    def note(self, speaker, text):
        elapsed = (datetime.now(timezone.utc) - self.started_at).total_seconds()
        self.events.append({"at": round(elapsed, 1), "speaker": speaker, "text": text})

    def public(self):
        return {"id": self.id, "scenario": self.scenario, "caller": self.script["caller"], "state": self.state,
                "error": self.error, "events": self.events, "trace_id": self.trace_id}

    # SIP signaling

    def send(self, method, sequence, body="", branch=None):
        content = "Content-Type: application/sdp\r\n" if body else ""
        to = self.remote_to or f"<{self.target}>"
        self.sip.sendto((
            f"{method} {self.target} SIP/2.0\r\n"
            f"Via: SIP/2.0/UDP {self.address}:{self.sip_port};branch={branch or 'z9hG4bK' + secrets.token_hex(8)};rport\r\n"
            f"Max-Forwards: 70\r\nFrom: \"{self.script['caller']['name']}\" <sip:{self.script['caller']['phone']}@{self.address}>;tag={self.tag}\r\n"
            f"To: {to}\r\nCall-ID: {self.sip_call_id}\r\nCSeq: {sequence} {method}\r\n"
            f"Contact: <sip:caller@{self.address}:{self.sip_port}>\r\nUser-Agent: ClinicLine call simulator\r\n"
            f"{content}Content-Length: {len(body)}\r\n\r\n{body}").encode())

    def on_sip(self, data, _):
        first, headers, body = parse_message(data)
        if header(headers, "Call-ID") != self.sip_call_id:
            return
        if not first.startswith("SIP/2.0"):
            # The agent side ends calls with BYE. Other in-dialog requests need no action here.
            copied = "".join(f"{k}: {v}\r\n" for k, v in headers if k.lower() in ("via", "from", "to", "call-id", "cseq"))
            self.sip.sendto(f"SIP/2.0 200 OK\r\n{copied}Content-Length: 0\r\n\r\n".encode())
            if first.startswith("BYE"):
                self.hung_up.set()
            return
        status = int(first.split()[1])
        if not header(headers, "CSeq").endswith("INVITE"):
            return
        if status in (180, 183) and self.state == "dialing":
            self.state = "ringing"
        if status < 200:
            self.provisional.set()
            return
        self.remote_to = header(headers, "To")
        if status < 300:
            if contact := re.search(r"<(sip:[^>]+)>", header(headers, "Contact")):
                self.target = contact[1]
            self.send("ACK", 1)
        else:
            self.send("ACK", 1, branch=self.invite_branch)
        if not self.answer.done():
            self.answer.set_result((status, first, body))

    async def dial(self, media_port):
        sdp = "\r\n".join(["v=0", f"o=- {secrets.randbelow(10**9)} 1 IN IP4 {self.address}", "s=ClinicLine simulator",
                           f"c=IN IP4 {self.address}", "t=0 0", f"m=audio {media_port} RTP/AVP 0", "a=rtpmap:0 PCMU/8000",
                           "a=ptime:20", "a=sendrecv", ""])
        self.invite_branch = "z9hG4bK" + secrets.token_hex(8)
        for wait in (0.5, 1, 2, 4):  # UDP retransmission until the service acknowledges the INVITE.
            self.send("INVITE", 1, sdp, self.invite_branch)
            try:
                await asyncio.wait_for(self.provisional.wait(), wait)
                break
            except TimeoutError:
                if self.answer.done():
                    break
        else:
            raise CallFailed("The local SIP service did not answer. Start the full stack with docker compose up.")
        try:
            status, reason, body = await asyncio.wait_for(asyncio.shield(self.answer), 30)
        except TimeoutError:
            raise CallFailed("The call rang but no receptionist joined. Check that the agent service is running.") from None
        if status >= 300:
            raise CallFailed(f"The SIP service refused the call ({reason.partition(' ')[2]}).")
        return int(re.search(r"m=audio (\d+)", body)[1])

    # RTP audio

    def on_rtp(self, data, _):
        if len(data) <= 12 or data[1] & 0x7F:
            return
        samples = [DECODED[b] for b in data[12:]]
        if math.sqrt(sum(s * s for s in samples) / len(samples)) >= 250:
            now = asyncio.get_running_loop().time()
            if self.voice_started is None:
                self.voice_started = now
            self.voice_seen = now

    async def stream_audio(self, port):
        loop = asyncio.get_running_loop()
        sequence, stamp, source, due = secrets.randbelow(2**15), secrets.randbelow(2**31), secrets.randbits(32), loop.time()
        silence = b"\xff" * FRAME
        while True:
            payload = silence if self.outgoing.empty() else self.outgoing.get_nowait()
            self.rtp.sendto(struct.pack("!BBHII", 0x80, 0, sequence & 0xFFFF, stamp & 0xFFFFFFFF, source) + payload, (self.sip_address, port))
            sequence, stamp, due = sequence + 1, stamp + FRAME, due + 0.02
            await asyncio.sleep(max(0, due - loop.time()))

    async def until(self, condition, seconds, problem):
        try:
            async with asyncio.timeout(seconds):
                while not condition():
                    if self.hung_up.is_set():
                        raise CallFailed("The receptionist hung up before the script finished.")
                    await asyncio.sleep(0.02)
        except TimeoutError:
            raise CallFailed(problem) from None

    async def converse(self):
        now = asyncio.get_running_loop().time
        for line in self.script["lines"]:
            if line.get("interrupt"):
                await self.until(lambda: self.voice_started and now() - self.voice_started >= 1.2, 20, "The receptionist never spoke.")
            else:
                await self.until(lambda: self.voice_seen and now() - self.voice_seen >= 1, 40, "The receptionist did not reply.")
            self.voice_started = self.voice_seen = None
            self.note("Caller", line["text"])
            for frame in line_audio(line["code"]):
                self.outgoing.put_nowait(frame)
            await self.until(self.outgoing.empty, 5, "Caller audio could not be sent.")
            self.voice_started = self.voice_seen = None  # Ignore the tail of an interrupted reply.
        try:
            await asyncio.wait_for(self.hung_up.wait(), 20)
        except TimeoutError:
            raise CallFailed("The receptionist did not end the call after goodbye.") from None

    async def run(self, find_trace):
        loop = asyncio.get_running_loop()
        self.answer, self.provisional = loop.create_future(), asyncio.Event()
        self.sip = self.rtp = media = None
        connected = False
        try:
            try:
                self.sip_address = (await loop.getaddrinfo(self.host, self.port, family=socket.AF_INET))[0][4][0]
                self.sip, _ = await loop.create_datagram_endpoint(lambda: Datagrams(self.on_sip), remote_addr=(self.sip_address, self.port))
            except OSError:
                raise CallFailed("The local SIP service was not found. Start the full stack with docker compose up.") from None
            self.address, self.sip_port = self.sip.get_extra_info("sockname")
            self.rtp, _ = await loop.create_datagram_endpoint(lambda: Datagrams(self.on_rtp), local_addr=(self.address, 0))
            remote_port = await self.dial(self.rtp.get_extra_info("sockname")[1])
            connected, self.state = True, "in-call"
            self.note("Line", "Receptionist answered")
            media = asyncio.create_task(self.stream_audio(remote_port))
            await self.converse()
            self.note("Line", "Receptionist ended the call")
            self.state = "saving"
            for _ in range(100):
                if trace := find_trace(self):
                    self.trace_id, self.state = trace, "completed"
                    return
                await asyncio.sleep(0.2)
            raise CallFailed("The call ended but its trace was not saved.")
        except CallFailed as exc:
            self.state, self.error = "failed", str(exc)
            if connected and not self.hung_up.is_set():
                self.send("BYE", 2)
        except Exception:
            self.state, self.error = "failed", "The simulated call stopped unexpectedly."
            raise
        finally:
            if media:
                media.cancel()
            for transport in (self.sip, self.rtp):
                if transport:
                    transport.close()


class Simulator:
    """Runs one call at a time; the local RTP port range is small."""
    def __init__(self, traces, host, port):
        self.traces, self.host, self.port = traces, host, port
        self.calls, self.task = {}, None

    def scenarios(self):
        return [{"id": key, "title": s["title"], "summary": s["summary"], "caller": s["caller"],
                 "lines": [line["text"] for line in s["lines"]]} for key, s in SCRIPT["scenarios"].items()]

    def busy(self):
        return self.task is not None and not self.task.done()

    def start(self, scenario):
        call = SimulatedCall(scenario, self.host, self.port)
        self.calls = {**dict(list(self.calls.items())[-19:]), call.id: call}
        self.task = asyncio.create_task(call.run(self.find_trace))
        return call

    def find_trace(self, call):
        for row in self.traces.list(20, 0):
            if (row["source"] == "sip" and row["ended_at"] and row["caller_phone"] == call.script["caller"]["phone"]
                    and datetime.fromisoformat(row["started_at"]) >= call.started_at - timedelta(seconds=1)):
                return row["id"]
        return None

    async def close(self):
        if self.busy():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
