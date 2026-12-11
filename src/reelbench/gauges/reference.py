"""Separately measured outcomes of detector editions on known audio."""
from dataclasses import dataclass
from fractions import Fraction

from reelbench.pcm import api as pcm


@dataclass(frozen=True)
class Count:
    positive: int
    frames: int

    @classmethod
    def parse(cls, doc, label):
        fields = pcm.obj(doc, ('positive', 'frames'), label)
        frames = pcm.integer(fields['frames'], 0, 1_000_000, f'{label} frames')
        positive = pcm.integer(fields['positive'], 0, frames, f'{label} positive')
        return cls(positive, frames)

    @property
    def fraction(self):
        return Fraction(self.positive, self.frames) if self.frames else None

    def document(self):
        return {'positive': self.positive, 'frames': self.frames}


@dataclass(frozen=True)
class Reference:
    edition: str
    speech: Count
    background: Count

    @classmethod
    def parse(cls, doc):
        fields = pcm.obj(doc, ('edition', 'speech', 'background'), 'reference calibration')
        return cls(
            pcm.key(fields['edition'], 'detector edition'),
            Count.parse(fields['speech'], 'known speech'),
            Count.parse(fields['background'], 'known background'),
        )

    def document(self):
        return {
            'edition': self.edition,
            'speech': self.speech.document(),
            'background': self.background.document(),
        }

    def view(self):
        sensitivity, false_alarm = self.speech.fraction, self.background.fraction
        status = 'ready'
        if sensitivity is None or false_alarm is None:
            status = 'missing-reference-class'
        elif sensitivity <= false_alarm:
            status = 'not-separating'
        return {
            **self.document(),
            'detected_speech_fraction': pair(sensitivity),
            'false_alarm_fraction': pair(false_alarm),
            'status': status,
        }


def pair(value):
    return [value.numerator, value.denominator] if value is not None else None


def distinguishing_power(reference):
    speech = reference.speech.fraction
    background = reference.background.fraction
    if speech is None or background is None:
        return None
    return speech - background


def reference_diagnostics(reference):
    view = reference.view()
    view['separation_fraction'] = pair(distinguishing_power(reference))
    view['support'] = {
        'total': reference.speech.frames + reference.background.frames,
        'positive': reference.speech.positive + reference.background.positive,
    }
    return view
