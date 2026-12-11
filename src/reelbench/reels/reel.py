"""Maintain continuous media while keeping detector provenance per span."""
from dataclasses import dataclass

from reelbench.pcm import api as pcm

from .span import Span


@dataclass(frozen=True)
class Reel:
    name: str
    spans: tuple

    @classmethod
    def parse(cls, name, docs):
        reel = cls(pcm.key(name, 'reel'), ())
        spans = sorted((Span.parse(doc) for doc in docs), key=lambda item: item.start)
        expected = 0
        rate = None
        for span in spans:
            if span.reel != name or span.start != expected:
                raise pcm.Conflict('stored audio is not a contiguous reel')
            if rate is not None and rate != span.rate:
                raise pcm.Conflict('sample rate changes cannot be joined')
            expected = span.end
            rate = span.rate
        return cls(reel.name, tuple(spans))

    @property
    def rate(self):
        return self.spans[0].rate if self.spans else None

    @property
    def frames(self):
        return self.spans[-1].end if self.spans else 0

    @property
    def identity(self):
        return pcm.identity([span.metadata() for span in self.spans])

    def ensure_append(self, span):
        if span.reel != self.name:
            raise pcm.Conflict('continuation belongs to a different reel')
        if span.start != self.frames:
            raise pcm.Conflict('continuation must start at the first frame after the current reel')
        if self.spans and self.rate != span.rate:
            raise pcm.Conflict('sample rate changes cannot be joined')

    def readings(self):
        return tuple(span.reading() for span in self.spans)

    def samples(self):
        return tuple(sample for span in self.spans for sample in span.samples)

    def view(self):
        return {
            'reel': self.name,
            'source_digest': self.identity,
            'rate_hz': self.rate,
            'frames': self.frames,
            'spans': [span.metadata() for span in self.spans],
        }

    def frame_slice(self, start, end):
        """Read a local audition interval in source coordinates."""
        pcm.integer(start, 0, self.frames, 'start frame')
        pcm.integer(end, start, self.frames, 'end frame')
        result = []
        for span in self.spans:
            left = max(start, span.start)
            right = min(end, span.end)
            if left < right:
                result.extend(span.samples[left - span.start:right - span.start])
        return tuple(result)

    def acquisition_card(self):
        transitions = []
        for left, right in zip(self.spans, self.spans[1:]):
            if left.detector != right.detector:
                transitions.append({
                    'frame': right.start,
                    'prev_edition': left.detector,
                    'next_edition': right.detector,
                })
        return {'source_spans': len(self.spans), 'edition_changes': transitions}
