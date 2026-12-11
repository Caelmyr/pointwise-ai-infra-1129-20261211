"""A local audio comparison card for a receipt and its current source."""
from .coverage import missing_span_names, span_coverage
from .error import Differences, compare, quantization_check


def readout(reel, audio):
    source = reel.samples()
    heard = audio.samples()
    same_rate = reel.rate == audio.rate
    shared = min(len(heard), len(source)) if same_rate else 0
    comparison = compare(source[:shared], heard[:shared])
    spans = [span_coverage(span, heard, same_rate) for span in reel.spans]
    return {
        'reel': reel.name,
        'source_frames': reel.frames,
        'received_frames': audio.frames,
        'source_rate_hz': reel.rate,
        'received_rate_hz': audio.rate,
        'missing_source_frames': reel.frames - shared,
        'unmatched_received_frames': audio.frames - shared,
        'received_width': audio.width,
        'same_rate': same_rate,
        'same_samples': shared == reel.frames == audio.frames and comparison.changed == 0,
        'samples': comparison.view(),
        'source_spans': spans,
        'incomplete_spans': missing_span_names(spans),
        'quantization': quantization_check(source[:shared], heard[:shared], audio.width),
    }


def review_status(card):
    result = []
    if not card['same_rate']:
        result.append('different-rate')
    if card['missing_source_frames']:
        result.append('missing-source')
    if card['unmatched_received_frames']:
        result.append('extra-intake')
    if card['samples']['changed_frames']:
        result.append('sample-values-changed')
    if card['quantization']['deviations_from_encode']:
        result.append('outside-declared-quantization')
    return result or ['same-recording']
