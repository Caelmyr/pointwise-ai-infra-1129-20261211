"""End-to-end Workbench chain tests for the shift continuation and intake checks.

These exercise the same delivery chain the CLI and HTTP entrance use:
calibrated evidence drives bit-depth eligibility, a legal continuation changes
the evidence and source identity, stale authorizations cannot close the
updated reel, and collect independently verifies actual WAV frames, source and
bit depth even under a ledger-valid native authorization.
"""
import json
from pathlib import Path
import tempfile
import unittest

from reelbench.courier import api as courier
from reelbench.courier.envelope import Envelope
from reelbench.gateway.work import Workbench
from reelbench.pcm import api as pcm

from common import desk

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'examples'


def example(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


class ShiftChainTest(unittest.TestCase):
    def setUp(self):
        self.desk = desk(self)
        self.desk.do('calibrate', body=example('floor.json'))
        self.desk.do('calibrate', body=example('gate.json'))
        self.start = example('shift-start.json')
        self.end = example('shift-end.json')

    def test_start_listen_is_playable_then_append_reopens_evidence_and_blocks_old_auth(self):
        desk = self.desk
        desk.do('append', body=self.start)

        start_witness = desk.do('inspect', 'shift')['witness']
        self.assertEqual(start_witness['speech_fraction'], [0, 1])
        self.assertFalse(start_witness['native_required'])

        old_parcel = desk.do('stage', 'shift', {'mode': 'listen'})
        self.assertEqual(old_parcel['offer']['frames'], 8)
        self.assertEqual(old_parcel['offer']['sample_width'], 1)
        old_envelope = old_parcel['envelope']
        # The prepared compact file is a real, complete, decodable WAV.
        old_audio = pcm.decode(Envelope.parse(old_envelope).wav)
        self.assertEqual((old_audio.frames, old_audio.width), (8, 1))

        # Legal adjacent, same-rate continuation while the reel is open.
        append_result = desk.do('append', body=self.end)
        self.assertTrue(append_result['created'])
        self.assertEqual(append_result['frames'], 16)

        # A brand-new process opens the same journal and sees updated evidence.
        fresh = Workbench(desk.vault.database)
        witness = fresh.do('inspect', 'shift')['witness']
        self.assertEqual(witness['speech_fraction'], [1, 2])
        self.assertTrue(witness['native_required'])
        self.assertEqual(witness['method'], 'calibrated-mixture')
        prepared = fresh.do('prepared', 'shift')
        self.assertEqual(prepared['staged'], 1)
        old_card = next(card for card in prepared['parcels']
                        if card['authorization'] == old_parcel['authorization'])
        self.assertFalse(old_card['source_is_current'])

        # The previous authorization addresses the frozen 8-frame source and
        # must not close the now 16-frame reel.
        with self.assertRaisesRegex(pcm.Conflict, 'source spans have changed'):
            fresh.do('collect', body=old_envelope)
        with self.assertRaises(pcm.Absent):
            fresh.do('receipt', 'shift')
        self.assertEqual(fresh.do('healthz')['received'], 0)

        # The complete updated reel reaches exactly one half speech, so only
        # the 16-bit native representation is allowed.
        with self.assertRaisesRegex(pcm.Conflict, 'native precision'):
            fresh.do('stage', 'shift', {'mode': 'listen'})
        native = fresh.do('stage', 'shift', {'mode': 'native'})
        self.assertEqual(native['offer']['frames'], 16)
        self.assertEqual(native['offer']['sample_width'], 2)
        self.assertEqual(native['offer']['payload_bytes'], 32)
        receipt = fresh.do('collect', body=native['envelope'])
        self.assertEqual(receipt['reel'], 'shift')
        self.assertEqual(receipt['recording']['frames'], 16)
        self.assertEqual(receipt['recording']['sample_width'], 2)
        self.assertEqual(receipt['recording']['payload_bytes'], 32)

        # Exact envelope replay returns the same durable receipt.
        self.assertEqual(fresh.do('collect', body=native['envelope']), receipt)
        self.assertEqual(Workbench(desk.vault.database).do('receipt', 'shift'), receipt)

        # wav-out reads the real accepted WAV, not a re-encode.
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / 'shift-receipt.wav'
            written = courier.deliver_file(fresh.do('receipt', 'shift'), first)
            decoded = pcm.decode(first.read_bytes())
            self.assertEqual(decoded.summary(), receipt['recording'])
            self.assertEqual(written['recording']['payload_sha256'],
                             receipt['recording']['payload_sha256'])
            second = Path(folder) / 'shift-receipt-again.wav'
            courier.deliver_file(fresh.do('receipt', 'shift'), second)
            self.assertEqual(first.read_bytes(), second.read_bytes())

        # The existing close boundary still rejects further source changes.
        replay = fresh.do('append', body=self.end)
        self.assertFalse(replay['created'])
        extra = {'name': 'shift-c', 'reel': 'shift', 'start': 16, 'rate': 8000,
                 'detector': 'gate', 'positive': 0,
                 'samples': [1, 2, 3, 4, 5, 6, 7, 8]}
        with self.assertRaisesRegex(pcm.Conflict, 'already closed'):
            fresh.do('append', body=extra)

        media = fresh.do('check-media', 'shift')
        self.assertTrue(media['same_samples'])
        self.assertEqual(media['findings'], ['same-recording'])
        self.assertEqual(media['incomplete_spans'], [])


class CollectForgeryTest(unittest.TestCase):
    def setUp(self):
        self.desk = desk(self)
        self.desk.do('calibrate', body=example('floor.json'))
        self.desk.do('calibrate', body=example('gate.json'))
        self.start = example('shift-start.json')
        self.end = example('shift-end.json')
        self.desk.do('append', body=self.start)
        self.desk.do('append', body=self.end)
        self.native = self.desk.do('stage', 'shift', {'mode': 'native'})

    def forge(self, wav_bytes):
        # Recompute the transport checksum so only the media claims are wrong.
        return Envelope.make(self.native['authorization'], wav_bytes).view()

    def test_eight_bit_eight_frame_file_in_native_shell_cannot_form_receipt(self):
        old_compact_wav = pcm.encode(self.start['samples'], self.start['rate'], 'listen')
        forged = self.forge(old_compact_wav)
        with self.assertRaisesRegex(pcm.Conflict, 'media extent'):
            self.desk.do('collect', body=forged)
        self.assertEqual(self.desk.do('healthz')['received'], 0)
        with self.assertRaises(pcm.Absent):
            self.desk.do('receipt', 'shift')

    def test_same_frame_count_eight_bit_payload_still_fails_native_width_check(self):
        full_samples = tuple(self.start['samples']) + tuple(self.end['samples'])
        compact_wav = pcm.encode(full_samples, 8000, 'listen')
        forged = self.forge(compact_wav)
        with self.assertRaisesRegex(pcm.Conflict, 'bit depth'):
            self.desk.do('collect', body=forged)
        self.assertEqual(self.desk.do('healthz')['received'], 0)

    def test_genuine_native_envelope_passes_and_ledger_readback_is_closed(self):
        receipt = self.desk.do('collect', body=self.native['envelope'])
        self.assertEqual(receipt['recording']['sample_width'], 2)
        self.assertEqual(self.desk.do('receipts')['audio_frames'], 16)
        reopened = Workbench(self.desk.vault.database)
        self.assertEqual(reopened.do('receipt', 'shift'), receipt)
        self.assertEqual(reopened.do('integrity')['integrity'], 'ok')


class ShiftDispatchChainTest(unittest.TestCase):
    def setUp(self):
        self.desk = desk(self)
        self.desk.do('calibrate', body=example('floor.json'))
        self.desk.do('calibrate', body=example('gate.json'))
        for name in ('anchor', 'broad', 'spare'):
            self.desk.do('append', body=example(f'{name}.json'))

    def test_deployed_coverage_dispatch_produces_collectible_receipts(self):
        response = self.desk.do('dispatch', body=example('shift-dispatch.json'))
        plan = response['plan']
        self.assertEqual(plan['rule'], 'coverage-first-cheapest')
        self.assertEqual(plan['used_payload_bytes'], 32)
        self.assertEqual(plan['waiting'], [])
        self.assertEqual(len(response['parcels']), 3)

        widths = {}
        for parcel in response['parcels']:
            receipt = self.desk.do('collect', body=parcel['envelope'])
            widths[receipt['reel']] = receipt['recording']['sample_width']
        self.assertEqual(widths, {'anchor': 2, 'broad': 1, 'spare': 1})

        receipts = self.desk.do('receipts')
        self.assertEqual(
            sorted((item['reel'], item['recording']['sample_width'])
                   for item in receipts['items']),
            [('anchor', 2), ('broad', 1), ('spare', 1)])
        self.assertEqual(receipts['audio_frames'], 24)
        self.assertEqual(receipts['payload_bytes'], 32)

        anchor_media = self.desk.do('check-media', 'anchor')
        self.assertEqual(anchor_media['findings'], ['same-recording'])
        for name in ('broad', 'spare'):
            media = self.desk.do('check-media', name)
            self.assertEqual(media['received_width'], 1)
            self.assertEqual(media['incomplete_spans'], [])
            self.assertEqual(media['quantization']['deviations_from_encode'], 0)


if __name__ == '__main__':
    unittest.main()
