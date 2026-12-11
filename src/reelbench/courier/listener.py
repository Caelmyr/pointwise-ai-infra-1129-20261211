"""Inspect recorded media and persist the listener's actual intake."""
from reelbench.pcm import api as pcm

from .envelope import Envelope


def stage(reel, offer):
    document = offer.view()
    authorization = pcm.identity(document)
    rendered = pcm.encode(reel.samples(), reel.rate, offer.mode)
    parcel = Envelope.make(authorization, rendered)
    return {
        'authorization': authorization,
        'offer': document,
        'envelope': parcel.view(),
    }


def verify_source(permit, source_digest):
    if permit['source_digest'] != source_digest:
        raise pcm.Conflict('source spans have changed since the offer was staged')


def verify_audio(permit, audio):
    """The current listener checks the complete media extent and mode label."""
    if audio.frames != permit['frames'] or audio.rate != permit['rate_hz']:
        raise pcm.Conflict('received media extent differs from the offer')
    expected_width = pcm.expected_width(permit['mode'])
    if audio.width != expected_width:
        raise pcm.Conflict(
            f'received WAV bit depth is {audio.width * 8}-bit but the '
            f'{permit["mode"]} authorization requires {expected_width * 8}-bit'
        )


def accept(permit, envelope):
    audio = pcm.decode(envelope.wav)
    verify_audio(permit, audio)
    report = {
        'authorization': envelope.authorization,
        'reel': permit['reel'],
        'source_digest': permit['source_digest'],
        'declared_mode': permit['mode'],
        'recording': audio.summary(),
        'envelope': envelope.view(),
    }
    return dict(report, receipt=pcm.identity(report))


def receipt_view(receipt):
    document = {name: value for name, value in receipt.items() if name != 'receipt'}
    if pcm.identity(document) != receipt['receipt']:
        raise pcm.Conflict('stored receipt digest differs from the intake')
    audio = pcm.decode(Envelope.parse(receipt['envelope']).wav)
    if audio.summary() != receipt['recording']:
        raise pcm.Conflict('stored PCM metadata differs from the intake')
    return receipt


def verify_package(package):
    fields = pcm.obj(package, ('authorization', 'offer', 'envelope'), 'staged parcel')
    envelope = Envelope.parse(fields['envelope'])
    authorization = pcm.identity(fields['offer'])
    if any(value != authorization for value in (fields['authorization'], envelope.authorization)):
        raise pcm.Conflict('staged parcel disagrees with the stored offer')
    audio = pcm.decode(envelope.wav)
    verify_audio(fields['offer'], audio)
    if len(audio.payload) != fields['offer']['payload_bytes']:
        raise pcm.Conflict('staged PCM disagrees with its payload charge')
    return fields


def prepared_card(package, source_digest):
    checked = verify_package(package)
    offer = checked['offer']
    return {
        'authorization': checked['authorization'],
        'mode': offer['mode'],
        'source_is_current': offer['source_digest'] == source_digest,
        'frames': offer['frames'],
        'bytes_reserved': offer['payload_bytes'],
    }


def unpack_recording(package):
    if 'receipt' in package:
        checked = receipt_view(package)
    else:
        checked = verify_package(package)
    envelope = Envelope.parse(checked['envelope'])
    return pcm.recording_card(pcm.decode(envelope.wav)), envelope.wav
