"""Small SIP and SDP parsing helpers for UDP registration and calls."""
import hashlib
import re
import secrets
from dataclasses import dataclass


@dataclass
class SipMessage:
    start: str
    headers: dict[str, list[str]]
    body: str
    raw_headers: list[tuple[str, str]]

    def get(self, name: str, default: str = '') -> str:
        return next(iter(self.headers.get(name.lower(), [])), default)


def parse_sip(data: bytes) -> SipMessage:
    text = data.decode('utf-8', 'replace')
    head, _, body = text.partition('\r\n\r\n')
    lines = head.split('\r\n')
    if not lines or not lines[0]:
        raise ValueError('Empty SIP message')
    headers: dict[str, list[str]] = {}
    raw_headers: list[tuple[str, str]] = []
    aliases = {'v': 'via', 'f': 'from', 't': 'to', 'i': 'call-id', 'm': 'contact', 'l': 'content-length', 'c': 'content-type'}
    for line in lines[1:]:
        if line.startswith((' ', '\t')) and raw_headers:
            key, raw = raw_headers[-1]
            raw_headers[-1] = (key, raw + '\r\n' + line)
            headers[key][-1] += ' ' + line.strip()
            continue
        if ':' not in line:
            continue
        key, value = line.split(':', 1)
        key = aliases.get(key.lower().strip(), key.lower().strip())
        headers.setdefault(key, []).append(value.strip())
        raw_headers.append((key, line))
    return SipMessage(lines[0], headers, body, raw_headers)


def caller_number(msg: SipMessage) -> str | None:
    """Extract a usable caller identity, respecting presentation restrictions."""
    privacy = ','.join(msg.headers.get('privacy', [])).lower()
    if set(re.split(r'[,;\s]+', privacy)) & {'id', 'user', 'header'}:
        return None
    origin = msg.get('from')
    if re.search(r'(?i)\b(?:sip|sips):anonymous(?:@|;|>)', origin):
        return None
    remote = msg.headers.get('remote-party-id', [])
    if any(re.search(r'(?i);\s*privacy\s*=\s*(?:full|uri)(?:[;\s,>]|$)', value) for value in remote):
        return None
    for key in ('p-asserted-identity', 'remote-party-id', 'from'):
        for value in msg.headers.get(key, []):
            match = re.search(r'(?i)(?:\b(?:sip|sips):([+]?\d{7,15})(?=@)|\btel:([+]?\d{7,15})(?=[;>,\s]|$))', value)
            if match:
                return match.group(1) or match.group(2)
    return None


def parse_sdp(body: str) -> tuple[str, int, int]:
    session_ip = None
    media_ip = None
    port = None
    codecs = []
    in_audio = False
    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith('m='):
            parts = line[2:].split()
            in_audio = bool(parts and parts[0] == 'audio' and port is None)
            if in_audio:
                if len(parts) < 4 or parts[2].upper() != 'RTP/AVP':
                    raise ValueError('Unsupported audio transport')
                port = int(parts[1]); codecs = [int(x) for x in parts[3:] if x.isdigit()]
        elif line.startswith('c=IN IP4 '):
            ip = line.split()[2].split('/')[0]
            if in_audio:
                media_ip = ip
            elif port is None:
                session_ip = ip
    ip = media_ip or session_ip
    codec = next((pt for pt in codecs if pt in (0, 8)), None)
    if not ip or not port or not 1 <= port <= 65535 or codec is None:
        raise ValueError('No supported G.711 audio offered')
    return ip, port, codec


def digest_authorization(challenge: str, username: str, password: str, method: str, uri: str) -> str:
    if not challenge.lower().startswith('digest '):
        raise ValueError('Unsupported authentication scheme')
    fields = {k.lower(): (a or b).strip() for k, a, b in re.findall(r'(\w+)\s*=\s*(?:"([^"]*)"|([^,\s]+))', challenge[7:])}
    realm, nonce = fields['realm'], fields['nonce']
    algorithm = fields.get('algorithm', 'MD5').upper()
    if algorithm != 'MD5':
        raise ValueError('Unsupported digest algorithm')
    digest = lambda s: hashlib.md5(s.encode()).hexdigest()
    ha1 = digest(f'{username}:{realm}:{password}')
    ha2 = digest(f'{method}:{uri}')
    qops = [q.strip() for q in fields.get('qop', '').split(',') if q.strip()]
    if qops and 'auth' not in qops:
        raise ValueError('Unsupported digest qop')
    cnonce = secrets.token_hex(8)
    value = digest(f'{ha1}:{nonce}:00000001:{cnonce}:auth:{ha2}') if qops else digest(f'{ha1}:{nonce}:{ha2}')
    result = f'Digest username="{username}", realm="{realm}", nonce="{nonce}", uri="{uri}", response="{value}", algorithm=MD5'
    if qops:
        result += f', qop=auth, nc=00000001, cnonce="{cnonce}"'
    if fields.get('opaque'):
        result += f', opaque="{fields["opaque"]}"'
    return result
