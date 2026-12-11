"""Calibrate probe counts against edition gold standards.

The clerk's old dashboard treats the raw observed-positive share as the speech
signal.  Two probe editions can report the same four-positive/eight-frame
total while behaving very differently on independently verified speech and
background sections.  This module applies the edition mixture model inside
the original source-span attribution:

    observed_rate = q * speech_rate + (1 - q) * background_rate

with ``q`` the true speech share of that span's frames.  Both component rates
come from the span's own detector edition ``speech`` and ``background``
gold-standard records; another edition's reference is never borrowed and no
single frame is labelled as speech.  The span speech amounts (exact
``Fraction`` frame counts) are summed and divided by the reel total to get
the whole-reel estimated speech fraction.

A reel is evidence-insufficient when a reference is missing, a reference
class has no support, the speech rate is not strictly above the background
rate, or an inversion leaves the physical ``[0, 1]`` range.  Such a report
carries ``estimate=None`` and therefore keeps the conservative original
16-bit precision route.
"""
from dataclasses import dataclass
from fractions import Fraction

from .reference import pair
from .report import ProbeReport, reference_scope


CALIBRATED_METHOD = 'calibrated-mixture'
INSUFFICIENT_METHOD = 'calibrated-mixture-insufficient'

STATUS_CALIBRATED = 'calibrated'
STATUS_MISSING_REFERENCE = 'missing-reference'
STATUS_MISSING_CLASS = 'missing-reference-class'
STATUS_NOT_SEPARATING = 'not-separating'
STATUS_OUT_OF_RANGE = 'out-of-range'
STATUS_NO_FRAMES = 'no-valid-frames'


def fraction_text(value):
    """Human-readable exact ratio, e.g. ``-3/4`` or ``1``."""
    return None if value is None else str(value)


@dataclass(frozen=True)
class SpanAttribution:
    """Exact mixture accounting for one registered source span."""

    span: str
    edition: str
    observed_positive: int
    frames: int
    observed_rate: Fraction | None
    speech_rate: Fraction | None
    background_rate: Fraction | None
    speech_share: Fraction | None
    speech_frames: Fraction | None
    status: str
    reasons: tuple = ()

    def view(self):
        return {
            'span': self.span,
            'edition': self.edition,
            'observed_positive': self.observed_positive,
            'frames': self.frames,
            'observed_rate': pair(self.observed_rate),
            'speech_detection_rate': pair(self.speech_rate),
            'background_false_alarm_rate': pair(self.background_rate),
            'span_speech_fraction': pair(self.speech_share),
            'span_speech_frames': pair(self.speech_frames),
            'status': self.status,
            'reasons': list(self.reasons),
        }


def attribute_span(row, inventory):
    """Invert one span's observed rate with its own edition reference."""
    observed_rate = Fraction(row.observed, row.frames) if row.frames else None
    reference = inventory.get(row.detector)

    if reference is None:
        return SpanAttribution(
            row.span, row.detector, row.observed, row.frames,
            observed_rate, None, None, None, None,
            STATUS_MISSING_REFERENCE,
            (f'no independent speech/background gold-standard record is registered '
             f'for detector edition {row.detector!r} (span {row.span}); the span '
             f'cannot be calibrated using its own edition',),
        )

    speech_rate = reference.speech.fraction
    background_rate = reference.background.fraction
    if speech_rate is None or background_rate is None:
        if speech_rate is None:
            label, support = 'speech', reference.speech.frames
        else:
            label, support = 'background', reference.background.frames
        return SpanAttribution(
            row.span, row.detector, row.observed, row.frames,
            observed_rate, speech_rate, background_rate, None, None,
            STATUS_MISSING_CLASS,
            (f'edition {row.detector!r} has no verified {label} reference support '
             f'({support} frames); the mixture requires both component rates',),
        )

    if speech_rate <= background_rate:
        return SpanAttribution(
            row.span, row.detector, row.observed, row.frames,
            observed_rate, speech_rate, background_rate, None, None,
            STATUS_NOT_SEPARATING,
            (f'edition {row.detector!r} speech detection rate '
             f'{fraction_text(speech_rate)} ({pair(speech_rate)}) is not higher '
             f'than its known-background positive rate '
             f'{fraction_text(background_rate)} ({pair(background_rate)}); the '
             f'probe does not separate speech from background on this edition',),
        )

    if observed_rate is None:
        return SpanAttribution(
            row.span, row.detector, row.observed, row.frames,
            None, speech_rate, background_rate, None, None,
            STATUS_NO_FRAMES,
            (f'span {row.span} has no valid probe frames to calibrate',),
        )

    share = (observed_rate - background_rate) / (speech_rate - background_rate)
    speech_frames = share * row.frames
    if share < 0 or share > 1:
        return SpanAttribution(
            row.span, row.detector, row.observed, row.frames,
            observed_rate, speech_rate, background_rate, share, speech_frames,
            STATUS_OUT_OF_RANGE,
            (f'span {row.span} (edition {row.detector!r}) observed rate '
             f'{fraction_text(observed_rate)} ({pair(observed_rate)}) inverts to '
             f'speech share {fraction_text(share)} ({pair(share)}), outside the '
             f'physical [0, 1] range; component rates are speech '
             f'{fraction_text(speech_rate)} ({pair(speech_rate)}) and background '
             f'{fraction_text(background_rate)} ({pair(background_rate)})',),
        )

    return SpanAttribution(
        row.span, row.detector, row.observed, row.frames,
        observed_rate, speech_rate, background_rate, share, speech_frames,
        STATUS_CALIBRATED, (),
    )


def calibrated_report(rows, inventory):
    """Build the delivery witness from per-span edition calibration."""
    measurements = tuple(rows)
    attribution = tuple(attribute_span(row, inventory) for row in measurements)
    reasons = tuple(reason for item in attribution for reason in item.reasons)

    frames = sum(row.frames for row in measurements)
    if not measurements:
        reasons = ('no probe readings are registered for this reel',)
    elif not reasons and frames:
        speech_frames = sum(
            (item.speech_frames for item in attribution), Fraction(0)
        )
        estimate = speech_frames / frames
        return ProbeReport(
            measurements,
            reference_scope(measurements, inventory),
            estimate,
            CALIBRATED_METHOD,
            (),
            attribution,
        )

    if not reasons and frames == 0:
        reasons = ('probe readings carry no valid frames',)
    return ProbeReport(
        measurements,
        reference_scope(measurements, inventory),
        None,
        INSUFFICIENT_METHOD,
        reasons,
        attribution,
    )
