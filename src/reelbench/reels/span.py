"""A contiguous source recording and its edition-specific detector count."""
from dataclasses import dataclass

from reelbench.gauges import api as gauges
from reelbench.pcm import api as pcm


@dataclass(frozen=True)
class Span:
    name: str
    reel: str
    start: int
    rate: int
    detector: str
    positive: int
    samples: tuple

    @classmethod
    def parse(cls, doc):
        fields = pcm.obj(doc, ('name', 'reel', 'start', 'rate', 'detector', 'positive', 'samples'), 'span')
        key = pcm.key(fields['name'], 'span name')
        samples = tuple(
            pcm.integer(sample, -32768, 32767, 'PCM sample')
            for sample in pcm.sequence(fields['samples'], 1, pcm.MAX_FRAMES, 'samples')
        )
        start = pcm.integer(fields['start'], 0, pcm.MAX_FRAMES - len(samples), 'start frame')
        rate = pcm.integer(fields['rate'], *pcm.RATE_RANGE, 'sample rate')
        positive = pcm.integer(fields['positive'], 0, len(samples), 'detector positives')
        return cls(
            key, pcm.key(fields['reel'], 'reel'), start, rate,
            pcm.key(fields['detector'], 'detector edition'), positive, samples,
        )

    @property
    def end(self):
        return self.start + len(self.samples)

    def reading(self):
        return gauges.Reading(self.name, self.detector, self.positive, len(self.samples))

    def document(self):
        return {
            'name': self.name,
            'reel': self.reel,
            'start': self.start,
            'rate': self.rate,
            'detector': self.detector,
            'positive': self.positive,
            'samples': list(self.samples),
        }

    def metadata(self):
        return {
            'name': self.name,
            'start': self.start,
            'end': self.end,
            'detector': self.detector,
            'positive': self.positive,
            'source_digest': pcm.identity(self.document()),
        }
