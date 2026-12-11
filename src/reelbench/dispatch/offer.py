"""Eligible recording representations and their transfer charges."""
from dataclasses import dataclass

from reelbench.pcm import api as pcm


MAX_REELS = 48
MAX_PAYLOAD_BUDGET = MAX_REELS * pcm.MAX_FRAMES * 2


@dataclass(frozen=True)
class Request:
    reels: tuple
    budget: int

    @classmethod
    def parse(cls, document):
        fields = pcm.obj(document, ('reels', 'payload_budget'), 'shift request')
        names = tuple(pcm.key(name, 'reel') for name in pcm.sequence(fields['reels'], 1, MAX_REELS, 'reels'))
        if len(set(names)) != len(names):
            raise pcm.Invalid('a reel may appear only once per plan')
        budget = pcm.integer(fields['payload_budget'], 1, MAX_PAYLOAD_BUDGET, 'payload budget')
        return cls(names, budget)


@dataclass(frozen=True)
class Offer:
    reel: str
    mode: str
    frames: int
    rate: int
    source_digest: str
    witness: dict

    @property
    def charge(self):
        return self.frames * pcm.MODES[self.mode]

    def view(self):
        return {
            'reel': self.reel,
            'mode': self.mode,
            'frames': self.frames,
            'rate_hz': self.rate,
            'source_digest': self.source_digest,
            'sample_width': pcm.MODES[self.mode],
            'payload_bytes': self.charge,
            'witness': self.witness,
        }


def for_reel(reel, proof, mode):
    pcm.choice(mode, pcm.MODES, 'transfer mode')
    if mode == 'listen' and proof.needs_native:
        raise pcm.Conflict('the current witness requires native precision')
    return Offer(reel.name, mode, reel.frames, reel.rate, reel.identity, proof.view())


def available(reel, proof):
    formats = ('native',) if proof.needs_native else ('native', 'listen')
    return tuple(for_reel(reel, proof, mode) for mode in formats)


def offer_summary(offer):
    return {
        'reel': offer.reel,
        'mode': offer.mode,
        'frames': offer.frames,
        'payload_bytes': offer.charge,
        'bits_per_sample': pcm.expected_width(offer.mode) * 8,
        'rate_hz': offer.rate,
    }
