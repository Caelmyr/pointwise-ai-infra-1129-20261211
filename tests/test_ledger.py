from concurrent.futures import ThreadPoolExecutor
import unittest

from reelbench.demo import span
from reelbench.gateway.work import Workbench
from reelbench.pcm import api as pcm

from common import FLOOR, GATE, desk


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.desk = desk(self)
        self.desk.do('calibrate', body=FLOOR)
        self.desk.do('calibrate', body=GATE)
        # Four positives on eight floor-edition frames calibrate to a zero
        # speech share (floor detects all speech but also half of background),
        # so both native and listen representations are permissible.
        self.desk.do('append', body=span('story', detector='floor', positive=4))

    def test_calibration_cannot_be_silently_changed_for_a_bound_edition(self):
        same = self.desk.do('calibrate', body=FLOOR)
        self.assertFalse(same['created'])
        with self.assertRaisesRegex(pcm.Conflict, 'different content'):
            self.desk.do('calibrate', body=dict(FLOOR, speech={'positive': 7, 'frames': 8}))
        self.assertEqual(self.desk.do('calibrations')['ready'], ['floor', 'gate'])
        self.assertEqual(self.desk.do('inspect', 'story')['witness']['detectors']['floor']['speech'], FLOOR['speech'])

    def test_intake_atomically_persists_actual_audio_once_across_threads(self):
        package = self.desk.do('stage', 'story', {'mode': 'native'})
        envelope = package['envelope']
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(self.desk.do, 'collect', body=envelope) for _ in range(2)]
            receipts = [future.result(timeout=5) for future in results]
        self.assertEqual(receipts[0], receipts[1])
        box = Workbench(self.desk.vault.database)
        self.assertEqual(box.do('receipt', 'story'), receipts[0])
        self.assertEqual(box.do('healthz')['received'], 1)

    def test_closed_reel_replays_original_span_and_rejects_late_source_change(self):
        parcel = self.desk.do('stage', 'story', {'mode': 'native'})
        self.desk.do('collect', body=parcel['envelope'])
        same = self.desk.do('append', body=span('story', detector='floor', positive=4))
        self.assertFalse(same['created'])
        with self.assertRaisesRegex(pcm.Conflict, 'already closed'):
            self.desk.do('append', body=span('story', key='last', start=8))
        self.assertEqual(self.desk.do('inspect', 'story')['frames'], 8)
        self.assertEqual(self.desk.do('prepared', 'story')['staged'], 1)

    def test_conflicting_reference_write_rolls_back_entire_transaction(self):
        with self.assertRaises(pcm.Conflict):
            with self.desk.vault.open(writing=True) as records:
                records.calibrate(dict(FLOOR, edition='new-edition'))
                records.calibrate(dict(FLOOR, speech={'positive': 0, 'frames': 8}))
        with self.desk.vault.open() as records:
            self.assertIsNone(records.calibration('new-edition'))
            self.assertEqual(records.calibration('floor'), FLOOR)
            self.assertEqual(records.check()['records']['references_by_edition'], 2)

    def test_cold_read_lists_staged_versions_without_counting_them_as_intake(self):
        short = self.desk.do('stage', 'story', {'mode': 'listen'})
        self.desk.do('append', body=span('story', 'gate', key='last', start=8))
        long = self.desk.do('stage', 'story', {'mode': 'native'})
        fresh = Workbench(self.desk.vault.database)
        inventory = {row['authorization']: row for row in fresh.do('prepared', 'story')['parcels']}
        self.assertFalse(inventory[short['authorization']]['source_is_current'])
        self.assertTrue(inventory[long['authorization']]['source_is_current'])
        self.assertEqual(fresh.do('healthz')['received'], 0)

    def test_native_and_listen_offers_cannot_both_close_one_reel(self):
        native = self.desk.do('stage', 'story', {'mode': 'native'})
        listen = self.desk.do('stage', 'story', {'mode': 'listen'})
        receipt = self.desk.do('collect', body=native['envelope'])
        with self.assertRaisesRegex(pcm.Conflict, 'different recording already closed'):
            self.desk.do('collect', body=listen['envelope'])
        self.assertEqual(self.desk.do('receipt', 'story'), receipt)
        self.assertEqual(self.desk.do('receipts')['audio_frames'], 8)

    def test_inventory_retains_real_open_and_closed_flags(self):
        self.desk.do('append', body=span('unheard', 'floor', positive=2))
        parcel = self.desk.do('stage', 'story', {'mode': 'native'})
        self.desk.do('collect', body=parcel['envelope'])
        self.assertEqual(self.desk.do('reels'), {'reels': [
            {'reel': 'story', 'spans': 1, 'received': True},
            {'reel': 'unheard', 'spans': 1, 'received': False},
        ]})
        self.assertEqual(self.desk.do('integrity')['records']['intake'], 1)
