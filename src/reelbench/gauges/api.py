"""Workstation probe reports and independent calibration references."""
from .calibrate import (
    CALIBRATED_METHOD,
    INSUFFICIENT_METHOD,
    SpanAttribution,
    attribute_span,
    calibrated_report,
)
from .reference import Count, Reference, pair, reference_diagnostics
from .report import ProbeReport, Reading, observed_report, reference_scope


def calibration_inventory(records):
    result = {}
    for document in records:
        ref = Reference.parse(document)
        result[ref.edition] = ref
    return result


def calibration_card(inventory):
    ready = []
    review = []
    cards = [reference_diagnostics(item) for _, item in sorted(inventory.items())]
    for result in cards:
        destination = ready if result['status'] == 'ready' else review
        destination.append(result['edition'])
    return {
        'references': cards,
        'ready': ready,
        'review': review,
    }
