"""G.711 and RTP helpers for the telephone bridge."""
import audioop
import struct


class AudioConverter:
    def __init__(self, payload_type: int):
        if payload_type not in (0, 8):
            raise ValueError('Only PCMU and PCMA are supported')
        self.payload_type = payload_type
        self.input_state = None
        self.output_state = None

    def to_gemini(self, data: bytes) -> bytes:
        pcm = audioop.ulaw2lin(data, 2) if self.payload_type == 0 else audioop.alaw2lin(data, 2)
        pcm, self.input_state = audioop.ratecv(pcm, 2, 1, 8000, 16000, self.input_state)
        return pcm

    def from_gemini(self, data: bytes) -> bytes:
        if len(data) % 2:
            raise ValueError('PCM16 must contain complete samples')
        pcm, self.output_state = audioop.ratecv(data, 2, 1, 24000, 8000, self.output_state)
        return audioop.lin2ulaw(pcm, 2) if self.payload_type == 0 else audioop.lin2alaw(pcm, 2)


def parse_rtp(data: bytes, payload_type: int) -> bytes | None:
    if len(data) < 12 or data[0] >> 6 != 2 or (data[1] & 127) != payload_type:
        return None
    offset = 12 + (data[0] & 15) * 4
    if offset > len(data):
        return None
    if data[0] & 16:
        if offset + 4 > len(data):
            return None
        extension_words = struct.unpack_from('!H', data, offset + 2)[0]
        offset += 4 + 4 * extension_words
        if offset > len(data):
            return None
    end = len(data)
    if data[0] & 32:
        padding = data[-1]
        if not padding or padding > end - offset:
            return None
        end -= padding
    return data[offset:end]


def make_rtp(payload: bytes, payload_type: int, sequence: int, timestamp: int, ssrc: int) -> bytes:
    return struct.pack('!BBHII', 0x80, payload_type, sequence & 0xffff, timestamp & 0xffffffff, ssrc) + payload
