"""Describe the source revision that a transfer represents."""
from reelbench.pcm import api as pcm

from .reel import Reel
from .span import Span


def require_audio(reel):
    if not reel.spans:
        raise pcm.Absent(f'{reel.name} has no registered audio')
    return reel


def duration(reel):
    if not reel.spans:
        return None
    from fractions import Fraction

    seconds = Fraction(reel.frames, reel.rate)
    return {'numerator': seconds.numerator, 'denominator': seconds.denominator}


def inspection(reel):
    samples = reel.samples()
    return {
        **reel.view(),
        'duration_seconds': duration(reel),
        'acquisition': reel.acquisition_card(),
        'opening_frames': audition_card(reel),
        'peak': max(map(abs, samples), default=None),
        'detector_editions': sorted({row.detector for row in reel.spans}),
    }


def audition_card(reel, cap=128):
    end = min(cap, reel.frames)
    samples = reel.frame_slice(0, end)
    return {
        'end_frame': end,
        'minimum': min(samples, default=None),
        'maximum': max(samples, default=None),
        'zero_count': samples.count(0),
    }
