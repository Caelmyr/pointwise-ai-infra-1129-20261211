"""Physical parcel creation and listener intake."""
from reelbench.pcm import api as pcm

from .envelope import Envelope, token
from .listener import accept, receipt_view, stage, verify_source


def receipt_summary(receipt):
    checked = receipt_view(receipt)
    return {
        'receipt': checked['receipt'],
        'authorization': checked['authorization'],
        'reel': checked['reel'],
        'source_digest': checked['source_digest'],
        'recording': checked['recording'],
        'declared_payload_bytes': declared_size(checked),
    }

from .listener import prepared_card, unpack_recording, verify_package


def deliver_file(package, destination):
    audio, raw = unpack_recording(package)
    written = pcm.write_new_audio(destination, raw)
    return {**written, 'recording': audio}


def index(receipts):
    summaries = [receipt_summary(row) for row in receipts]
    return {
        'items': summaries,
        'audio_frames': sum(row['recording']['frames'] for row in summaries),
        'payload_bytes': sum(row['recording']['payload_bytes'] for row in summaries),
    }


def receipt_audio(receipt):
    checked = receipt_view(receipt)
    return pcm.decode(Envelope.parse(checked['envelope']).wav)


def bound_receipt(reel_name, receipt):
    checked = receipt_view(receipt)
    if checked['reel'] != reel_name:
        raise pcm.Conflict('receipt does not represent this reel')
    return checked


def declared_size(receipt):
    checked = receipt_view(receipt)
    frames = checked['recording']['frames']
    return frames * pcm.expected_width(checked['declared_mode'])
