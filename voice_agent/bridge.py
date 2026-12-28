"""Standalone SIP/UDP to Gemini Live bridge."""
import asyncio
import base64
import json
import logging
import os
import re
import secrets
import socket
import time
import uuid
import websockets

from .audio import AudioConverter, make_rtp, parse_rtp
from .prompts import VOICE_SYSTEM_PROMPT
from .sip import caller_number, digest_authorization, parse_sdp, parse_sip
from .tools import get_voice_knowledge, save_customer_lead_for_voice, search_catalog_for_voice

log = logging.getLogger('concierge.voice')
LIVE_URL = 'wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent'
LANG = {'type': 'STRING', 'enum': ['en', 'ar', 'ku', 'fa']}
STRING = {'type': 'STRING'}
TOOLS = [{'functionDeclarations': [
    {'name': 'search_catalog_for_voice', 'description': 'Search the catalog for a caller.',
     'parameters': {'type': 'OBJECT', 'properties': {'query': STRING, 'lang': LANG}, 'required': ['query']}},
    {'name': 'save_customer_lead_for_voice', 'description': 'Save details only after the caller agrees to follow-up.',
     'parameters': {'type': 'OBJECT', 'properties': {'name': STRING, 'phone': STRING, 'interest': STRING,
       'preferred_style': STRING, 'city': STRING, 'lang': LANG}, 'required': ['name', 'phone']}},
    {'name': 'end_call', 'description': 'End the call after a short spoken farewell.',
     'parameters': {'type': 'OBJECT', 'properties': {'reason': STRING}}}
]}]


def log_sip(direction, msg, addr):
    # Do not log SIP Authorization or URI passwords, even if supplied by a peer.
    def safe(value):
        value = re.sub(r'(?i)(sips?:[^:@\s<>]+):[^@\s<>]+@', r'\1:***@', value)
        return ''.join(c if c.isprintable() else ' ' for c in value)[:2048]
    log.info('SIP %s remote=%s:%s start=%s call-id=%s cseq=%s contact=%s record-route=%s',
             direction, addr[0], addr[1], safe(msg.start), safe(msg.get('call-id')),
             safe(msg.get('cseq')), safe(' | '.join(msg.headers.get('contact', []))),
             safe(' | '.join(msg.headers.get('record-route', []))))


def to_tag(value):
    match = re.search(r'(?:^|;)\s*tag\s*=\s*([^;\s>]+)', value, re.I)
    return match.group(1) if match else None


def setup_message(model: str, caller_id: str | None = None, knowledge: dict | None = None) -> dict:
    prompt = VOICE_SYSTEM_PROMPT
    if knowledge:
        prompt += "\nShared backend facts (use only relevant details; speak them concisely): " + json.dumps(knowledge, ensure_ascii=False)
    else:
        prompt += "\nCompany facts are unavailable; do not guess addresses, hours, or other facts.\n"
    if caller_id:
        prompt += (f'\nThe carrier supplied this unverified caller ID: {caller_id}. '
                   'If follow-up is requested, ask whether this is the best callback number; '
                   'use it only if the caller confirms, and use any corrected number instead. '
                   'Do not assume the number is verified or announce it during the greeting.\n')
    return {'setup': {'model': f'models/{model}', 'generationConfig': {'responseModalities': ['AUDIO']},
                      'systemInstruction': {'parts': [{'text': prompt}]}, 'tools': TOOLS}}


async def invoke_tool(name: str, args: dict, call_id: str) -> dict:
    lang = args.get('lang', 'en')
    lang = lang if lang in ('en', 'ar', 'ku', 'fa') else 'en'
    if name == 'search_catalog_for_voice':
        return await search_catalog_for_voice(str(args.get('query', '')), lang=lang)
    if name == 'save_customer_lead_for_voice':
        return await save_customer_lead_for_voice(customer_name=str(args.get('name', '')), phone=str(args.get('phone', '')),
            interest=str(args.get('interest', '')), preferred_style=str(args.get('preferred_style', '')),
            city=str(args.get('city', '')), lang=lang, call_id=call_id)
    return {'error': 'Unknown tool'}


class RtpEndpoint(asyncio.DatagramProtocol):
    def __init__(self, call):
        self.call = call
        self.transport = None

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        first = not self.call.first_rtp_received and len(data) >= 2
        if first:
            self.call.first_rtp_received = True
            log.info('First RTP received call-id=%s source=%s:%s payload-type=%s',
                     self.call.invite.get('call-id'), addr[0], addr[1], data[1] & 127)
        if addr[0] != self.call.remote_rtp[0]:
            if first:
                log.warning('RTP source does not match SDP address; packet ignored')
            return
        payload = parse_rtp(data, self.call.codec)
        if payload:
            self.call.last_rtp = time.monotonic()
        if payload and self.call.ws is not None:
            try:
                self.call.incoming.put_nowait(self.call.converter.to_gemini(payload))
            except asyncio.QueueFull:
                pass


class Call:
    def __init__(self, bridge, invite, source, remote_rtp, codec, port, transport, endpoint):
        self.bridge, self.invite, self.source = bridge, invite, source
        self.remote_rtp, self.codec, self.port = remote_rtp, codec, port
        self.transport, self.endpoint = transport, endpoint
        self.endpoint.call = self
        self.id = str(uuid.uuid4())
        self.caller_id = caller_number(invite)
        self.tag = secrets.token_hex(8)
        self.converter = AudioConverter(codec)
        self.incoming = asyncio.Queue(maxsize=100)
        self.outgoing = bytearray()
        self.sequence, self.timestamp, self.ssrc = secrets.randbits(16), secrets.randbits(32), secrets.randbits(32)
        self.ws = None
        self.task = None
        self.tool_tasks = set()
        self.timeout_task = None
        self.final_response = None
        self.ended = False
        self.first_rtp_received = False
        self.first_rtp_sent = False
        self.last_rtp = time.monotonic()
        self.pending_hangup = False
        self.farewell_complete = False
        self.hangup_task = None
        self.last_output = time.monotonic()

    def start(self):
        if not self.task and not self.ended:
            if self.timeout_task:
                self.timeout_task.cancel()
            self.task = asyncio.create_task(self.run(), name='voice-call')

    def stop(self):
        if self.ended:
            return
        self.ended = True
        if self.timeout_task:
            self.timeout_task.cancel()
        if self.hangup_task and self.hangup_task is not asyncio.current_task():
            self.hangup_task.cancel()
        self.transport.close()
        if self.task and self.task is not asyncio.current_task():
            self.task.cancel()
        self.bridge.calls.pop(self.invite.get('call-id'), None)

    async def send_audio(self):
        while True:
            pcm = await self.incoming.get()
            await self.ws.send(json.dumps({'realtimeInput': {'audio': {'mimeType': 'audio/pcm;rate=16000',
                'data': base64.b64encode(pcm).decode()}}}))

    async def play_audio(self):
        loop = asyncio.get_running_loop()
        next_packet = loop.time()
        while True:
            if len(self.outgoing) < 160:
                await asyncio.sleep(.01)
                next_packet = loop.time()
                continue
            payload = bytes(self.outgoing[:160]); del self.outgoing[:160]
            self.transport.sendto(make_rtp(payload, self.codec, self.sequence, self.timestamp, self.ssrc), self.remote_rtp)
            self.last_output = time.monotonic()
            if not self.first_rtp_sent:
                self.first_rtp_sent = True
                log.info('First RTP sent call-id=%s destination=%s:%s payload-type=%s',
                         self.invite.get('call-id'), *self.remote_rtp, self.codec)
            self.sequence = (self.sequence + 1) & 0xffff
            self.timestamp = (self.timestamp + 160) & 0xffffffff
            next_packet += .02
            await asyncio.sleep(max(0, next_packet - loop.time()))
            if next_packet < loop.time() - .1:
                next_packet = loop.time()

    async def handle_tools(self, message):
        responses = []
        for call in message.get('functionCalls', []):
            name = call.get('name', '')
            try:
                args = call.get('args') or {}
                if not isinstance(args, dict):
                    raise ValueError('Invalid tool arguments')
                if name == 'end_call':
                    result = {'status': 'ending_call'}
                    self.pending_hangup = True
                else:
                    result = await invoke_tool(name, args, self.id)
            except Exception:
                log.exception('Voice tool failed')
                result = {'error': 'Tool unavailable'}
            responses.append({'id': call.get('id', ''), 'name': name, 'response': result})
        if responses:
            await self.ws.send(json.dumps({'toolResponse': {'functionResponses': responses}}))
        if self.pending_hangup and not self.hangup_task:
            self.hangup_task = asyncio.create_task(self.drain_and_hangup())

    async def drain_and_hangup(self):
        deadline = time.monotonic() + 4
        self.last_output = time.monotonic()
        while time.monotonic() < deadline:
            if self.outgoing and len(self.outgoing) < 160:
                silence = 0xff if self.codec == 0 else 0xd5
                self.outgoing.extend(bytes([silence]) * (160 - len(self.outgoing)))
            if self.farewell_complete and not self.outgoing and time.monotonic() - self.last_output >= .5:
                break
            await asyncio.sleep(.02)
        if not self.ended:
            try:
                self.bridge.end_dialog(self)
            finally:
                self.stop()

    async def watch_inactivity(self):
        while True:
            await asyncio.sleep(1)
            if time.monotonic() - self.last_rtp >= 20:
                log.info('Call ended: RTP inactivity')
                try:
                    self.bridge.end_dialog(self)
                finally:
                    self.stop()
                return

    async def receive(self):
        async for raw in self.ws:
            message = json.loads(raw)
            content = message.get('serverContent', {})
            if content.get('interrupted'):
                self.outgoing.clear()
                self.converter.output_state = None
            for part in content.get('modelTurn', {}).get('parts', []):
                audio = part.get('inlineData', {})
                if audio.get('data') and audio.get('mimeType', '').startswith('audio/pcm'):
                    converted = self.converter.from_gemini(base64.b64decode(audio['data']))
                    # Limit queued speech to 10 seconds rather than accumulating indefinitely.
                    if len(self.outgoing) + len(converted) <= 80000:
                        self.outgoing.extend(converted)
                        self.last_output = time.monotonic()
            if content.get('turnComplete') and getattr(self, 'pending_hangup', False):
                self.farewell_complete = True
            if content.get('turnComplete') and len(self.outgoing) % 160:
                silence = 0xff if self.codec == 0 else 0xd5
                self.outgoing.extend(bytes([silence]) * (160 - len(self.outgoing) % 160))
            if 'toolCall' in message:
                task = asyncio.create_task(self.handle_tools(message['toolCall']))
                self.tool_tasks.add(task)
                task.add_done_callback(self.tool_tasks.discard)
            if 'goAway' in message:
                log.warning('Gemini requested session closure')

    async def run(self):
        workers = []
        try:
            async with websockets.connect(LIVE_URL, additional_headers={'x-goog-api-key': self.bridge.gemini_key},
                                          open_timeout=15, close_timeout=3, max_size=2**22) as ws:
                self.ws = ws
                await ws.send(json.dumps(setup_message(self.bridge.model, self.caller_id, await get_voice_knowledge())))
                setup = json.loads(await asyncio.wait_for(ws.recv(), 15))
                if 'setupComplete' not in setup:
                    raise RuntimeError('Gemini setup did not complete')
                log.info('Gemini Live session ready')
                await ws.send(json.dumps({'clientContent': {'turns': [{'role': 'user', 'parts': [
                    {'text': 'Greet the caller briefly in English and invite them to speak in English, Arabic, Sorani Kurdish, or Persian.'}]}], 'turnComplete': True}}))
                workers = [asyncio.create_task(self.send_audio()), asyncio.create_task(self.play_audio()),
                           asyncio.create_task(self.watch_inactivity())]
                await self.receive()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.error('Voice session ended: %s', type(exc).__name__)
        finally:
            self.ws = None
            for task in workers:
                task.cancel()
            for task in self.tool_tasks:
                task.cancel()
            if workers:
                await asyncio.gather(*workers, return_exceptions=True)
            if self.tool_tasks:
                await asyncio.gather(*self.tool_tasks, return_exceptions=True)
            if not self.ended:
                self.bridge.end_dialog(self)
                self.stop()

class SipBridge(asyncio.DatagramProtocol):
    def __init__(self):
        self.server = os.getenv('SIP_SERVER', 'voice.navaphone.com')
        self.username = os.environ['SIP_USERNAME']
        self.password = os.environ['SIP_PASSWORD']
        self.gemini_key = os.environ['GEMINI_API_KEY']
        self.public_ip = os.getenv('SIP_PUBLIC_IP', '103.75.197.89')
        self.model = os.getenv('VOICE_GEMINI_MODEL', 'gemini-live-1')
        self.server_ip = socket.gethostbyname(self.server)
        self.peer = (self.server_ip, int(os.getenv('SIP_PORT', '5060')))
        self.port = int(os.getenv('VOICE_SIP_PORT', '5060'))
        self.transport = None
        self.calls = {}
        self.pending = set()
        self.call_lock = asyncio.Lock()
        self.transactions = {}
        self.register_call_id = secrets.token_hex(12) + '@' + self.public_ip
        self.register_tag = secrets.token_hex(6)
        self.cseq = 0

    def connection_made(self, transport):
        self.transport = transport
        log.info('SIP listening on UDP %s', self.port)

    def datagram_received(self, data, addr):
        try:
            msg = parse_sip(data)
            log_sip('received', msg, addr)
            trusted = addr[0] == self.server_ip
            method = msg.start.split()[0].upper()
            if not trusted:
                # A routed 2xx ACK can arrive via a different proxy. Require the
                # unpredictable local dialog tag before accepting that ACK.
                call = self.calls.get(msg.get('call-id')) if method == 'ACK' else None
                if not call or to_tag(msg.get('to')) != call.tag:
                    log.warning('SIP packet ignored: untrusted source %s:%s', *addr)
                    return
            if msg.start.startswith('SIP/2.0 '):
                cseq = msg.get('cseq').split()
                if len(cseq) == 2 and cseq[1].upper() == 'REGISTER' and msg.get('call-id') == self.register_call_id:
                    future = self.transactions.get(cseq[0])
                    if future and not future.done():
                        future.set_result(msg)
                return
            if method == 'OPTIONS':
                self.reply(msg, addr, 200, 'OK')
            elif method == 'INVITE':
                call_id = msg.get('call-id')
                if not call_id:
                    self.reply(msg, addr, 400, 'Bad Request')
                elif call_id in self.calls:
                    call = self.calls[call_id]
                    if msg.get('cseq') == call.invite.get('cseq'):
                        self.send_sip(call.final_response, addr)
                    else:
                        self.reply(msg, addr, 488, 'Not Acceptable Here', tag=call.tag)
                elif call_id not in self.pending:
                    self.pending.add(call_id)
                    asyncio.create_task(self.accept(msg, addr))
            elif method == 'ACK':
                call = self.calls.get(msg.get('call-id'))
                tag = to_tag(msg.get('to'))
                if call and (tag is None or tag == call.tag):
                    log.info('SIP ACK matched call-id=%s; starting Gemini session', msg.get('call-id'))
                    call.start()
                else:
                    log.warning('SIP ACK ignored: no matching call or To tag')
            elif method == 'BYE':
                call = self.calls.get(msg.get('call-id'))
                self.reply(msg, addr, 200 if call else 481, 'OK' if call else 'Call Does Not Exist')
                if call:
                    log.info('Call ended by remote party')
                    call.stop()
            elif method == 'CANCEL':
                call = self.calls.get(msg.get('call-id'))
                self.reply(msg, addr, 200 if call else 481, 'OK' if call else 'Call Does Not Exist')
            else:
                self.reply(msg, addr, 405, 'Method Not Allowed')
        except Exception as exc:
            log.warning('SIP packet rejected: %s', type(exc).__name__)

    def response(self, msg, code, reason, tag=None, body='', extra=''):
        to = msg.get('to')
        if tag and ';tag=' not in to.lower():
            to += ';tag=' + tag
        routes = ''.join(raw + '\r\n' for key, raw in msg.raw_headers if key in ('via', 'record-route'))
        headers = (f'SIP/2.0 {code} {reason}\r\n{routes}From: {msg.get("from")}\r\nTo: {to}\r\n'
                   f'Call-ID: {msg.get("call-id")}\r\nCSeq: {msg.get("cseq")}\r\n{extra}')
        if body:
            headers += 'Content-Type: application/sdp\r\n'
        return (headers + f'Content-Length: {len(body.encode())}\r\n\r\n' + body).encode()

    def reply(self, msg, addr, code, reason, tag=None, body='', extra=''):
        packet = self.response(msg, code, reason, tag, body, extra)
        self.send_sip(packet, addr)
        return packet

    def send_sip(self, packet, addr):
        log_sip('sent', parse_sip(packet), addr)
        self.transport.sendto(packet, addr)

    async def accept(self, msg, addr):
        call_id = msg.get('call-id')
        try:
            async with self.call_lock:
                if self.calls:
                    self.reply(msg, addr, 486, 'Busy Here')
                    return
                try:
                    ip, port, codec = parse_sdp(msg.body)
                    remote_ip = socket.gethostbyname(ip)
                except (ValueError, OSError):
                    self.reply(msg, addr, 488, 'Not Acceptable Here')
                    return
                tag = secrets.token_hex(8)
                self.reply(msg, addr, 180, 'Ringing', tag=tag)
                loop = asyncio.get_running_loop()
                transport = endpoint = None
                for local_port in range(10000, 10101, 2):
                    try:
                        transport, endpoint = await loop.create_datagram_endpoint(lambda: RtpEndpoint(None), local_addr=('0.0.0.0', local_port))
                        break
                    except OSError:
                        continue
                if transport is None:
                    self.reply(msg, addr, 503, 'Service Unavailable', tag=tag)
                    return
                call = Call(self, msg, addr, (remote_ip, port), codec, local_port, transport, endpoint)
                call.tag = tag
                self.calls[call_id] = call
                name = 'PCMU' if codec == 0 else 'PCMA'
                body = (f'v=0\r\no=- {int(time.time())} {int(time.time())} IN IP4 {self.public_ip}\r\n'
                        f's=Concierge\r\nc=IN IP4 {self.public_ip}\r\nt=0 0\r\nm=audio {local_port} RTP/AVP {codec}\r\n'
                        f'a=rtpmap:{codec} {name}/8000\r\na=ptime:20\r\na=sendrecv\r\n')
                contact = f'Contact: <sip:{self.username}@{self.public_ip}:{self.port}>\r\n'
                call.final_response = self.reply(msg, addr, 200, 'OK', tag=call.tag, body=body, extra=contact)
                call.timeout_task = asyncio.create_task(self.await_ack(call))
                log.info('Incoming call accepted using %s on RTP port %s', name, local_port)
        finally:
            self.pending.discard(call_id)

    async def await_ack(self, call):
        # Retransmit final INVITE response until ACK, per SIP UDP transaction rules.
        delay = .5
        elapsed = 0.0
        while elapsed < 32 and not call.ended:
            await asyncio.sleep(delay)
            elapsed += delay
            self.send_sip(call.final_response, call.source)
            delay = min(delay * 2, 4)
        if not call.ended:
            log.warning('Call ended: ACK timeout')
            call.stop()

    def end_dialog(self, call):
        invite = call.invite
        contact = invite.get('contact')
        match = re.search(r'<\s*([^>]+)>', contact)
        target = match.group(1).strip() if match else contact.split(',', 1)[0].strip().split(';', 1)[0]
        if not target or target == '*':
            target = invite.start.split()[1]
        # For a UAS the route set retains the order of the INVITE's Record-Route.
        routes = []
        for value in invite.headers.get('record-route', []):
            routes.extend(re.split(r',\s*(?=(?:[^"]*"[^"]*")*[^"]*$)', value))
        if routes and not re.search(r'(?:^|[;?])lr(?:[;=>?]|$)', routes[0], re.I):
            first = routes.pop(0).strip()
            route_uri = re.search(r'<\s*([^>]+)>', first)
            routes.append(f'<{target}>')
            target = route_uri.group(1) if route_uri else first
        branch = 'z9hG4bK' + secrets.token_hex(8)
        local = invite.get('to')
        if not to_tag(local):
            local += ';tag=' + call.tag
        cseq = int(invite.get('cseq').split()[0]) + 1
        route_headers = ''.join(f'Route: {route.strip()}\r\n' for route in routes)
        msg = (f'BYE {target} SIP/2.0\r\nVia: SIP/2.0/UDP {self.public_ip}:{self.port};branch={branch};rport\r\n'
               f'Max-Forwards: 70\r\n{route_headers}From: {local}\r\nTo: {invite.get("from")}\r\n'
               f'Call-ID: {invite.get("call-id")}\r\nCSeq: {cseq} BYE\r\nContent-Length: 0\r\n\r\n')
        self.send_sip(msg.encode(), call.source)

    async def register_request(self, authorization=''):
        self.cseq += 1
        cseq = str(self.cseq)
        branch = 'z9hG4bK' + secrets.token_hex(8)
        uri = f'sip:{self.server}'
        request = (f'REGISTER {uri} SIP/2.0\r\nVia: SIP/2.0/UDP {self.public_ip}:{self.port};branch={branch};rport\r\n'
          f'Max-Forwards: 70\r\nFrom: <sip:{self.username}@{self.server}>;tag={self.register_tag}\r\n'
          f'To: <sip:{self.username}@{self.server}>\r\nCall-ID: {self.register_call_id}\r\nCSeq: {cseq} REGISTER\r\n'
          f'Contact: <sip:{self.username}@{self.public_ip}:{self.port};transport=udp>\r\nExpires: 300\r\n'
          f'User-Agent: concierge-voice\r\n{authorization}Content-Length: 0\r\n\r\n').encode()
        future = asyncio.get_running_loop().create_future()
        self.transactions[cseq] = future
        try:
            for delay in (.5, 1, 2, 4):
                self.send_sip(request, self.peer)
                try:
                    msg = await asyncio.wait_for(asyncio.shield(future), delay)
                    return msg
                except asyncio.TimeoutError:
                    continue
            raise TimeoutError('REGISTER timed out')
        finally:
            self.transactions.pop(cseq, None)
            if not future.done(): future.cancel()

    async def register_loop(self):
        while True:
            try:
                response = await self.register_request()
                status = int(response.start.split()[1])
                if status in (401, 407):
                    proxy = status == 407
                    challenge = response.get('proxy-authenticate' if proxy else 'www-authenticate')
                    auth = digest_authorization(challenge, self.username, self.password, 'REGISTER', f'sip:{self.server}')
                    response = await self.register_request(('Proxy-Authorization' if proxy else 'Authorization') + ': ' + auth + '\r\n')
                    status = int(response.start.split()[1])
                if status != 200:
                    log.error('SIP REGISTER failed with status %s', status)
                    await asyncio.sleep(30)
                    continue
                expires = response.get('expires', '')
                if not expires.isdigit():
                    import re
                    match = re.search(r';\s*expires=(\d+)', response.get('contact'), re.I)
                    expires = match.group(1) if match else '300'
                lifetime = max(10, int(expires))
                log.info('SIP REGISTER 200 OK; refresh in %s seconds', max(5, int(lifetime * .8)))
                await asyncio.sleep(max(5, int(lifetime * .8)))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning('SIP registration error: %s', type(exc).__name__)
                await asyncio.sleep(15)


async def main():
    bridge = SipBridge()
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(lambda: bridge, local_addr=('0.0.0.0', bridge.port))
    try:
        await bridge.register_loop()
    finally:
        for call in list(bridge.calls.values()):
            call.stop()
        transport.close()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
