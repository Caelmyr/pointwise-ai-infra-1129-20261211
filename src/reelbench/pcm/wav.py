"""Read and produce mono integer PCM for the listening station."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import iter_unpack, pack
import wave

from .fields import Invalid, integer


MAX_FRAMES = 32768
RATE_RANGE = (4000, 48000)
MODES = {'native': 2, 'listen': 1}


@dataclass(frozen=True)
class Audio:
    rate: int
    width: int
    frames: int
    payload: bytes

    def summary(self):
        return {
            'rate_hz': self.rate,
            'sample_width': self.width,
            'frames': self.frames,
            'payload_bytes': len(self.payload),
            'payload_sha256': sha256(self.payload).hexdigest(),
        }

    def samples(self):
        if self.width == 1:
            return tuple((value - 128) << 8 for value in self.payload)
        return tuple(value for value, in iter_unpack('<h', self.payload))


def encode(samples, rate, mode):
    integer(rate, *RATE_RANGE, 'sample rate')
    if not 1 <= len(samples) <= MAX_FRAMES:
        raise Invalid('PCM frame count is out of range')
    width = expected_width(mode)
    if width == 2:
        payload = pack(f'<{len(samples)}h', *samples)
    else:
        payload = bytes((sample >> 8) + 128 for sample in samples)
    buffer = BytesIO()
    with wave.open(buffer, 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(width)
        stream.setframerate(rate)
        stream.writeframes(payload)
    return buffer.getvalue()


def decode(raw):
    try:
        with wave.open(BytesIO(raw), 'rb') as stream:
            if stream.getnchannels() != 1:
                raise Invalid('listening station requires mono WAVE')
            width = stream.getsampwidth()
            if width not in MODES.values():
                raise Invalid('unsupported PCM sample width')
            rate = integer(stream.getframerate(), *RATE_RANGE, 'sample rate')
            frames = integer(stream.getnframes(), 1, MAX_FRAMES, 'audio frames')
            payload = stream.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise Invalid('invalid PCM WAVE document') from exc
    if len(payload) != frames * width:
        raise Invalid('incomplete PCM audio payload')
    return Audio(rate, width, frames, payload)


def recording_card(audio):
    """Report properties a listener needs before opening a compiled turn."""
    positive = 0
    negative = 0
    silence = 0
    peak = 0
    clipped = 0
    for value in audio.samples():
        peak = max(peak, abs(value))
        if value == 0:
            silence += 1
        elif value < 0:
            negative += 1
        else:
            positive += 1
        top = 32512 if audio.width == 1 else 32767
        if value in (-32768, top):
            clipped += 1
    return {
        **audio.summary(),
        'range': {'positive': positive, 'negative': negative, 'zero': silence},
        'peak': peak,
        'clipped_frames': clipped,
    }


def expected_width(mode):
    from .fields import choice

    return MODES[choice(mode, MODES, 'transfer mode')]
