import asyncio
import math
import struct
from unittest.mock import AsyncMock

import pytest

from voice_agent.audio import AudioConverter, make_rtp, parse_rtp
from voice_agent.bridge import Call, invoke_tool, setup_message
from voice_agent.sip import caller_number, digest_authorization, parse_sdp, parse_sip


@pytest.mark.parametrize('codec', [0, 8])
def test_audio_roundtrip(codec):
    converter = AudioConverter(codec)
    pcm24 = b''.join(struct.pack('<h', int(10000 * math.sin(2 * math.pi * 440 * i / 24000))) for i in range(480))
    encoded = converter.from_gemini(pcm24)
    assert len(encoded) == 160
    pcm16 = converter.to_gemini(encoded)
    assert 636 <= len(pcm16) <= 640
    assert max(abs(x[0]) for x in struct.iter_unpack('<h', pcm16)) > 5000


def test_rtp_headers_extensions_and_padding():
    packet = make_rtp(b'abc', 0, 65537, 2**32 + 3, 5)
    assert parse_rtp(packet, 0) == b'abc'
    assert parse_rtp(packet, 8) is None
    assert parse_rtp(b'\x90\x00' + b'\x00'*10 + b'\x00\x00\x00\x01' + b'abcd' + b'xyz', 0) == b'xyz'
    assert parse_rtp(b'\xb0\x00' + b'\x00'*10 + b'\x00\x00\x00\x01' + b'abcd' + b'x\x00\x02', 0) == b'x'
    assert parse_rtp(b'\x90\x00' + b'\x00'*10, 0) is None


def test_sip_and_sdp_parsing():
    sip = parse_sip(b'INVITE sip:me@example SIP/2.0\r\nv: first\r\nVia: second\r\ni: abc\r\nContent-Length: 0\r\n\r\n')
    assert sip.start.startswith('INVITE')
    assert sip.headers['via'] == ['first', 'second']
    assert sip.get('call-id') == 'abc'
    sdp = 'v=0\r\nc=IN IP4 192.0.2.1\r\nm=audio 4000 RTP/AVP 8 0\r\nc=IN IP4 192.0.2.2\r\na=rtpmap:8 PCMA/8000\r\n'
    assert parse_sdp(sdp) == ('192.0.2.2', 4000, 8)
    with pytest.raises(ValueError):
        parse_sdp('v=0\r\nc=IN IP4 192.0.2.1\r\nm=audio 4000 RTP/AVP 111\r\n')


@pytest.mark.parametrize(('headers', 'expected'), [
    ('From: <sip:+15551234567@carrier.example>\r\n', '+15551234567'),
    ('From: <sip:15550000000@carrier.example>\r\nRemote-Party-ID: <sip:15551112222@carrier.example>;privacy=off\r\n', '15551112222'),
    ('From: <sip:15550000000@carrier.example>\r\nP-Asserted-Identity: <tel:+15553334444>\r\n', '+15553334444'),
    ('From: <sip:anonymous@anonymous.invalid>\r\nRemote-Party-ID: <sip:15551112222@carrier.example>\r\n', None),
    ('From: <sip:15550000000@carrier.example>\r\nPrivacy: id\r\n', None),
    ('From: <sip:15550000000@carrier.example>\r\nRemote-Party-ID: <sip:15551112222@carrier.example>;privacy=full\r\n', None),
    ('From: <sip:gateway@carrier.example>\r\n', None),
    ('From: <sip:12345@carrier.example>\r\n', None),
])
def test_caller_id_extraction_and_privacy(headers, expected):
    invite = parse_sip(('INVITE sip:service@example SIP/2.0\r\n' + headers + '\r\n').encode())
    assert caller_number(invite) == expected


def test_digest_rfc_example(monkeypatch):
    monkeypatch.setattr('voice_agent.sip.secrets.token_hex', lambda n: '0a4f113b')
    auth = digest_authorization('Digest realm="testrealm@host.com", qop="auth,auth-int", nonce="dcd98b7102dd2f0e8b11d0f600bfb0c093", opaque="5ccc069c403ebaf9f0171e9517f40e41"', 'Mufasa', 'Circle Of Life', 'GET', '/dir/index.html')
    assert 'response="6629fae49393a05397450978507c4ef1"' in auth


@pytest.mark.asyncio
async def test_lead_tool_reuses_call_id(monkeypatch):
    save = AsyncMock(return_value={'saved': True})
    monkeypatch.setattr('voice_agent.bridge.save_customer_lead_for_voice', save)
    assert await invoke_tool('save_customer_lead_for_voice', {'name': 'Alex', 'phone': '123456789', 'lang': 'ku'}, 'call-uuid') == {'saved': True}
    assert save.await_args.kwargs['call_id'] == 'call-uuid'
    assert save.await_args.kwargs['customer_name'] == 'Alex'


def test_live_setup_includes_expected_tools():
    setup = setup_message('gemini-live-1')['setup']
    assert setup['model'] == 'models/gemini-live-1'
    assert 'Tehran Persian' in setup['systemInstruction']['parts'][0]['text']
    for tool in setup['tools'][0]['functionDeclarations'][:2]:
        assert 'fa' in tool['parameters']['properties']['lang']['enum']
    assert {t['name'] for t in setup['tools'][0]['functionDeclarations']} == {'search_catalog_for_voice', 'save_customer_lead_for_voice', 'end_call'}


def test_caller_id_is_per_call_and_requires_confirmation():
    prompt = setup_message('gemini-live-1', '+15551234567')['setup']['systemInstruction']['parts'][0]['text']
    assert '+15551234567' in prompt
    assert 'only if the caller confirms' in prompt
    no_id_prompt = setup_message('gemini-live-1')['setup']['systemInstruction']['parts'][0]['text']
    assert '+15551234567' not in no_id_prompt


@pytest.mark.asyncio
async def test_interruption_flushes_buffer():
    class Socket:
        def __aiter__(self):
            self.items = iter(['{"serverContent":{"interrupted":true}}'])
            return self
        async def __anext__(self):
            try:
                return next(self.items)
            except StopIteration:
                raise StopAsyncIteration
    call = object.__new__(Call)
    call.ws = Socket()
    call.outgoing = bytearray(b'hello')
    call.converter = AudioConverter(0)
    call.converter.output_state = ('stale',)
    await call.receive()
    assert not call.outgoing
    assert call.converter.output_state is None


@pytest.mark.asyncio
async def test_invite_ack_and_bye(monkeypatch):
    from voice_agent.bridge import SipBridge
    monkeypatch.setenv('SIP_USERNAME', 'caller')
    monkeypatch.setenv('SIP_PASSWORD', 'secret')
    monkeypatch.setenv('GEMINI_API_KEY', 'key')
    monkeypatch.setattr('voice_agent.bridge.socket.gethostbyname', lambda host: '127.0.0.1')
    bridge = SipBridge()
    class Transport:
        def __init__(self): self.sent, self.destinations = [], []
        def sendto(self, data, addr):
            self.sent.append(data.decode())
            self.destinations.append(addr)
    transport = Transport()
    bridge.transport = transport
    source = ('127.0.0.1', 5060)
    common = ('Via: SIP/2.0/UDP 127.0.0.1:5060;branch=z9hG4bK1\r\n'
              'v: SIP/2.0/UDP proxy.example;branch=z9hG4bK2\r\n'
              'Record-Route: <sip:one.example;lr>\r\n'
              'Record-Route: <sip:two.example;lr>\r\n'
              'From: <sip:a@example>;tag=remote\r\nTo: <sip:b@example>\r\nCall-ID: call-1\r\n')
    sdp = 'v=0\r\nc=IN IP4 127.0.0.1\r\nm=audio 20000 RTP/AVP 0\r\n'
    invite = parse_sip(('INVITE sip:b@example SIP/2.0\r\n' + common + 'CSeq: 1 INVITE\r\n\r\n' + sdp).encode())
    await bridge.accept(invite, source)
    assert transport.sent[0].startswith('SIP/2.0 180')
    assert transport.sent[1].startswith('SIP/2.0 200')
    assert transport.destinations[:2] == [source, source]
    assert ('Via: SIP/2.0/UDP 127.0.0.1:5060;branch=z9hG4bK1\r\n'
            'v: SIP/2.0/UDP proxy.example;branch=z9hG4bK2\r\n'
            'Record-Route: <sip:one.example;lr>\r\n'
            'Record-Route: <sip:two.example;lr>\r\n') in transport.sent[1]
    assert 'Contact: <sip:caller@103.75.197.89:5060>\r\n' in transport.sent[1]
    assert 'From: <sip:a@example>;tag=remote\r\n' in transport.sent[1]
    assert 'Call-ID: call-1\r\nCSeq: 1 INVITE\r\n' in transport.sent[1]
    import re
    assert re.search(r'To: .*;tag=(\w+)', transport.sent[0]).group(1) == re.search(r'To: .*;tag=(\w+)', transport.sent[1]).group(1)
    call = bridge.calls['call-1']
    started = []
    monkeypatch.setattr(call, 'start', lambda: started.append(True))
    ack_headers = (f'Via: SIP/2.0/UDP proxy.example;branch=z9hG4bK-new\r\n'
                   f'From: <sip:a@example>;tag=remote\r\nTo: <sip:b@example>;tag={call.tag}\r\n'
                   'Call-ID: call-1\r\nCSeq: 1 ACK\r\n\r\n')
    bridge.datagram_received(('ACK sip:b@example SIP/2.0\r\n' + ack_headers.replace(call.tag, 'wrong-tag')).encode(), source)
    assert not started
    # A different proxy can deliver the 2xx ACK, with a different Via branch.
    bridge.datagram_received(('ACK sip:b@example SIP/2.0\r\n' + ack_headers).encode(), ('192.0.2.3', 5090))
    assert started == [True]
    bridge.datagram_received(('BYE sip:b@example SIP/2.0\r\n' + common + 'CSeq: 2 BYE\r\n\r\n').encode(), source)
    assert transport.sent[-1].startswith('SIP/2.0 200')
    assert not bridge.calls


def test_sip_logging_omits_authentication_and_uri_passwords(caplog):
    import logging
    from voice_agent.bridge import log_sip
    msg = parse_sip(b'REGISTER sip:example SIP/2.0\r\nCall-ID: call-1\r\n'
                    b'CSeq: 1 REGISTER\r\nContact: <sip:user:secret@example>\r\n'
                    b'Authorization: Digest password="secret"\r\n\r\n')
    with caplog.at_level(logging.INFO):
        log_sip('sent', msg, ('127.0.0.1', 5060))
    assert 'secret' not in caplog.text
    assert 'call-1' in caplog.text


def test_outbound_bye_dialog_and_routes(monkeypatch):
    from types import SimpleNamespace
    from voice_agent.bridge import SipBridge
    bridge = object.__new__(SipBridge)
    bridge.public_ip, bridge.port = '192.0.2.10', 5060
    sent = []
    bridge.send_sip = lambda packet, addr: sent.append((parse_sip(packet), addr))
    invite = parse_sip(b'INVITE sip:service@example SIP/2.0\r\n'
        b'From: <sip:caller@example>;tag=remote\r\nTo: <sip:service@example>\r\n'
        b'Call-ID: abc\r\nCSeq: 42 INVITE\r\nContact: <sip:caller@192.0.2.20:5070>\r\n'
        b'Record-Route: <sip:proxy1.example;lr>, <sip:proxy2.example;lr>\r\n\r\n')
    call = SimpleNamespace(invite=invite, tag='local', source=('192.0.2.1', 5060))
    bridge.end_dialog(call)
    bye, destination = sent[0]
    assert bye.start == 'BYE sip:caller@192.0.2.20:5070 SIP/2.0'
    assert bye.get('from') == '<sip:service@example>;tag=local'
    assert bye.get('to') == '<sip:caller@example>;tag=remote'
    assert bye.get('call-id') == 'abc'
    assert bye.get('cseq') == '43 BYE'
    assert bye.headers['route'] == ['<sip:proxy1.example;lr>', '<sip:proxy2.example;lr>']
    assert destination == call.source


@pytest.mark.asyncio
async def test_end_call_waits_for_audio_and_cleans_up():
    from types import SimpleNamespace
    from unittest.mock import Mock
    invite = parse_sip(b'INVITE sip:b@example SIP/2.0\r\nFrom: <sip:a@example>;tag=a\r\n'
                       b'To: <sip:b@example>\r\nCall-ID: test\r\nCSeq: 1 INVITE\r\n\r\n')
    bridge = SimpleNamespace(calls={}, end_dialog=Mock())
    transport = SimpleNamespace(close=Mock(), sendto=Mock())
    call = Call(bridge, invite, ('127.0.0.1', 5060), ('127.0.0.1', 10000), 0, 10002,
                transport, SimpleNamespace(call=None))
    bridge.calls['test'] = call
    call.ws = SimpleNamespace(send=AsyncMock())
    call.outgoing.extend(b'a' * 320)
    player = asyncio.create_task(call.play_audio())
    await call.handle_tools({'functionCalls': [{'id': '1', 'name': 'end_call', 'args': {}}]})
    assert call.pending_hangup
    assert 'ending_call' in call.ws.send.await_args.args[0]
    assert not bridge.end_dialog.called
    call.farewell_complete = True
    await asyncio.wait_for(call.hangup_task, 2)
    player.cancel()
    await asyncio.gather(player, return_exceptions=True)
    assert transport.sendto.call_count == 2
    bridge.end_dialog.assert_called_once_with(call)
    transport.close.assert_called_once()
    assert not bridge.calls
