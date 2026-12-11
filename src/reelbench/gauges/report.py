"""Observed detector counts and edition-scoped calibration inventory."""
from dataclasses import dataclass
from fractions import Fraction

from .reference import pair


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

    @property
    def observed(self):
        return sum(row.observed for row in self.rows)

    @property
    def frames(self):
        return sum(row.frames for row in self.rows)

    @property
    def needs_native(self):
        return self.estimate is None or self.estimate >= Fraction(1, 2)

    def view(self):
        return {
            'method': self.method,
            'observed': {'positive': self.observed, 'frames': self.frames},
            'speech_fraction': pair(self.estimate),
            'native_required': self.needs_native,
            'reasons': list(self.reasons),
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
