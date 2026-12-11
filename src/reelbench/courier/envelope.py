"""A transport envelope wraps playable WAVE and a staged authorization."""
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from dataclasses import dataclass
from hashlib import sha256

from reelbench.pcm import api as pcm


TOKEN_LENGTH = 64


def token(value):
    if not isinstance(value, str) or len(value) != TOKEN_LENGTH:
        raise pcm.Invalid('authorization must be a SHA256 token')
    if any(item not in '0123456789abcdef' for item in value):
        raise pcm.Invalid('authorization is not normalized hex')
    return value


@dataclass(frozen=True)
class Envelope:
    authorization: str
    wav: bytes
    digest: str

    @classmethod
    def parse(cls, document):
        fields = pcm.obj(document, ('authorization', 'wav_base64', 'wave_sha256'), 'delivery envelope')
        value = fields['wav_base64']
        if not isinstance(value, str) or len(value) > pcm.MAX_FRAMES * 3 + 4096:
            raise pcm.Invalid('large or unsupported WAVE encoding')
        try:
            wav = b64decode(value, validate=True)
        except (ValueError, Base64Error) as exc:
            raise pcm.Invalid('WAVE is not strict base64') from exc
        digest = token(fields['wave_sha256'])
        if sha256(wav).hexdigest() != digest:
            raise pcm.Conflict('envelope WAVE checksum mismatch')
        return cls(token(fields['authorization']), wav, digest)

    @classmethod
    def make(cls, authorization, wav):
        return cls(token(authorization), wav, sha256(wav).hexdigest())

    def view(self):
        return {
            'authorization': self.authorization,
            'wav_base64': b64encode(self.wav).decode('ascii'),
            'wave_sha256': self.digest,
        }
