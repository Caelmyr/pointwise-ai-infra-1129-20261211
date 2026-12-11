from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reelbench.courier import api as courier
from reelbench.dispatch import api as dispatch
from reelbench.pcm import api as pcm

from common import measured, recorded


class TestCourier(unittest.TestCase):
    def parcel(self, mode='native'):
        reel = recorded()
        offer = dispatch.for_reel(reel, measured(reel), mode)
        return courier.stage(reel, offer)

    def test_staged_audio_is_playable_at_manifest_sample_width(self):
        item = self.parcel('listen')
        envelope = courier.Envelope.parse(item['envelope'])
        audio = pcm.decode(envelope.wav)
        self.assertEqual(audio.width, 1)
        self.assertEqual(audio.frames, item['offer']['frames'])
        self.assertEqual(len(audio.payload), item['offer']['payload_bytes'])
        self.assertEqual(courier.verify_package(item), item)

    def test_bad_base64_and_altered_checksum_fail_before_audio_read(self):
        envelope = self.parcel()['envelope']
        with self.assertRaisesRegex(pcm.Invalid, 'base64'):
            courier.Envelope.parse(dict(envelope, wav_base64='bad?!'))
        with self.assertRaisesRegex(pcm.Conflict, 'checksum mismatch'):
            courier.Envelope.parse(dict(envelope, wave_sha256='1' * 64))
        with self.assertRaises(pcm.Invalid):
            courier.Envelope.parse(dict(envelope, authorization='not-a-token'))

    def test_stored_offer_cannot_get_relabelled_under_original_authorization(self):
        original = self.parcel()
        forged = dict(original, offer=dict(original['offer'], reel='foreign'))
        with self.assertRaisesRegex(pcm.Conflict, 'stored offer'):
            courier.verify_package(forged)
        self.assertEqual(courier.verify_package(original), original)

    def test_audio_extent_is_checked_against_the_offer(self):
        staged = self.parcel()
        authorization = staged['authorization']
        for samples, rate in (([0] * 8, 16000), ([7] * 7, 8000)):
            envelope = courier.Envelope.make(authorization, pcm.encode(samples, rate, 'native'))
            with self.subTest(samples=samples, rate=rate), self.assertRaisesRegex(pcm.Conflict, 'media extent'):
                courier.accept(staged['offer'], envelope)

    def test_actual_audio_and_signature_are_recoverable_from_receipt(self):
        staged = self.parcel()
        envelope = courier.Envelope.parse(staged['envelope'])
        receipt = courier.accept(staged['offer'], envelope)
        self.assertEqual(courier.receipt_view(receipt), receipt)
        self.assertEqual(courier.receipt_audio(receipt).samples(), recorded().samples())
        self.assertEqual(courier.declared_size(receipt), 16)
        self.assertEqual(courier.receipt_summary(receipt)['recording']['payload_bytes'], 16)
        with self.assertRaisesRegex(pcm.Conflict, 'does not represent'):
            courier.bound_receipt('foreign', receipt)

    def test_receipt_digest_does_not_allow_overriding_actual_samples_metadata(self):
        item = self.parcel()
        receipt = courier.accept(item['offer'], courier.Envelope.parse(item['envelope']))
        altered = dict(receipt, recording=dict(receipt['recording'], sample_width=1))
        with self.assertRaisesRegex(pcm.Conflict, 'receipt digest'):
            courier.receipt_view(altered)
        del altered['receipt']
        with self.assertRaisesRegex(pcm.Conflict, 'stored PCM metadata'):
            courier.receipt_view(dict(altered, receipt=pcm.identity(altered)))

    def test_audited_prepared_offer_and_output_file_keep_original_source(self):
        item = self.parcel()
        old = item['offer']['source_digest']
        self.assertTrue(courier.prepared_card(item, old)['source_is_current'])
        new = replace(recorded().spans[0], positive=3).metadata()['source_digest']
        self.assertFalse(courier.prepared_card(item, new)['source_is_current'])
        with self.assertRaisesRegex(pcm.Conflict, 'source spans have changed'):
            courier.verify_source(item['offer'], new)
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'reel.wav'
            outcome = courier.deliver_file(item, path)
            self.assertEqual(outcome['recording']['frames'], 8)
            self.assertEqual(path.read_bytes(), courier.Envelope.parse(item['envelope']).wav)
