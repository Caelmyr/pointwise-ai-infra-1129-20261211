"""Observed detector counts and edition-scoped calibration inventory."""
from dataclasses import dataclass
from fractions import Fraction

from .reference import pair


HALF = Fraction(1, 2)

CALIBRATION_MODEL = {
    'kind': 'edition-mixture-inversion',
    'equation': (
        'observed_positive_rate = '
        'span_speech_share * speech_detection_rate + '
        '(1 - span_speech_share) * background_positive_rate'
    ),
    'inversion': (
        'span_speech_share = '
        '(observed_positive_rate - background_rate) / '
        '(speech_rate - background_rate)'
    ),
    'attribution': (
        'each registered source span is inverted with its own detector edition '
        'gold standard; inferred speech frame amounts are summed inside the '
        'original span attribution and divided by the reel frame total'
    ),
    'bit_depth_rule': {
        'listen_bits': 8,
        'native_bits': 16,
        'listen_allowed_when': 'calibrated whole-reel speech fraction is strictly below 1/2',
        'native_required_when': 'evidence is insufficient or the estimate is at or above 1/2',
    },
}


@dataclass(frozen=True)
class Reading:
    span: str
    detector: str
    observed: int
    frames: int

    def view(self):
        return {
            'span': self.span,
            'detector': self.detector,
            'observed_positive': self.observed,
            'frames': self.frames,
        }


@dataclass(frozen=True)
class ProbeReport:
    rows: tuple
    references: dict
    estimate: Fraction | None
    method: str
    reasons: tuple = ()
    attribution: tuple = ()

    @property
    def observed(self):
        return sum(row.observed for row in self.rows)

    @property
    def frames(self):
        return sum(row.frames for row in self.rows)

    @property
    def needs_native(self):
        return self.estimate is None or self.estimate >= HALF

    @property
    def evidence_status(self):
        return 'calibrated' if self.estimate is not None else 'insufficient'

    def legacy_dashboard(self):
        """The original clerk convention: observed positives over all frames."""
        observed_rate = Fraction(self.observed, self.frames) if self.frames else None
        return {
            'method': 'observed-positive',
            'speech_fraction': pair(observed_rate),
            'native_required': observed_rate is None or observed_rate >= HALF,
        }

    def view(self):
        return {
            'method': self.method,
            'evidence_status': self.evidence_status,
            'observed': {'positive': self.observed, 'frames': self.frames},
            'speech_fraction': pair(self.estimate),
            'native_required': self.needs_native,
            'half_threshold': pair(HALF),
            'reasons': list(self.reasons),
            'calibration_model': CALIBRATION_MODEL,
            'attribution': [item.view() for item in self.attribution],
            'legacy_dashboard': self.legacy_dashboard(),
            'detectors': dict(self.references),
            'spans': [row.view() for row in self.rows],
            'observed_by_edition': edition_totals(self.rows),
        }


def reference_scope(rows, inventory):
    names = {row.detector for row in rows}
    return {name: inventory[name].view() if name in inventory else None for name in sorted(names)}


def observed_report(rows, inventory):
    """Report positive counts with the convention of attended local transfers."""
    measurements = tuple(rows)
    frames = sum(row.frames for row in measurements)
    positive = sum(row.observed for row in measurements)
    return ProbeReport(
        measurements,
        reference_scope(measurements, inventory),
        Fraction(positive, frames) if frames else None,
        'observed-positive',
    )


def edition_totals(rows):
    editions = {}
    for row in rows:
        positive, frames = editions.get(row.detector, (0, 0))
        editions[row.detector] = (positive + row.observed, frames + row.frames)
    return {
        name: {
            'positive': editions[name][0],
            'frames': editions[name][1],
            'positive_fraction': pair(Fraction(*editions[name])) if editions[name][1] else None,
        }
        for name in sorted(editions)
    }
