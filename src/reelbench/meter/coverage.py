"""Map playable frames back to the acquired recording spans."""
from dataclasses import dataclass

from .error import compare


@dataclass(frozen=True)
class Coverage:
    start: int
    end: int
    reference_frames: int

    def document(self):
        return {
            'start_frame': self.start,
            'end_frame': self.end,
            'compared_frames': self.end - self.start,
            'missing_frames': self.reference_frames - (self.end - self.start),
        }


def usable(span, heard):
    stop = len(heard)
    start = min(span.start, stop)
    end = min(span.end, stop)
    return Coverage(start, end, len(span.samples))


def span_coverage(span, heard, same_rate):
    available = usable(span, heard if same_rate else ())
    count = available.end - available.start
    sample = heard[available.start:available.end] if count else ()
    meter = compare(span.samples[:count], sample)
    return {
        'span': span.name,
        'detector': span.detector,
        'source_start': span.start,
        'source_end': span.end,
        'intake': available.document() if count else None,
        'differences': meter.view(),
    }


def missing_span_names(rows):
    return [
        row['span']
        for row in rows
        if row['intake'] is None or row['intake']['missing_frames']
    ]
