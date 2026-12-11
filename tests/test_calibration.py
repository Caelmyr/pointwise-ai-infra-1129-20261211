"""Targeted tests for edition mixture calibration and the shift dispatch rule.

These encode the task's core accounting: the same four-positive/eight-frame
observation means all-speech for the gate edition but all-background for the
floor edition, plus the support-scaling invariant and the two dispatch
strategies' different receipts.
"""
import json
from fractions import Fraction
from pathlib import Path
import unittest

from reelbench.dispatch import api as dispatch
from reelbench.gauges import api as gauges
from reelbench.gauges.calibrate import calibrated_report
from reelbench.reels import api as reels

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'examples'


def example(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


FLOOR = example('floor.json')
GATE = example('gate.json')
SHIFT_REQUEST = example('shift-dispatch.json')
INVENTORY = gauges.calibration_inventory([FLOOR, GATE])


def readings(*specs):
    return tuple(gauges.Reading(span, edition, positive, frames) for span, edition, positive, frames in specs)


def reel_from_example(name):
    doc = example(name)
    return reels.Reel.parse(doc['reel'], [doc])


def proof_for(reel, inventory=INVENTORY):
    return calibrated_report(reel.readings(), inventory)


class TestMixtureCalibration(unittest.TestCase):
    def test_gate_anchor_four_of_eight_inverts_to_full_speech(self):
        report = calibrated_report(readings(('anchor-a', 'gate', 4, 8)), INVENTORY)
        view = report.view()
        self.assertEqual(report.estimate, Fraction(1, 1))
        self.assertEqual(view['speech_fraction'], [1, 1])
        self.assertTrue(view['native_required'])
        self.assertEqual(view['evidence_status'], 'calibrated')
        self.assertEqual(view['method'], 'calibrated-mixture')
        self.assertEqual(view['reasons'], [])
        attribution = view['attribution'][0]
        self.assertEqual(attribution['status'], 'calibrated')
        self.assertEqual(attribution['observed_rate'], [1, 2])
        self.assertEqual(attribution['speech_detection_rate'], [1, 2])
        self.assertEqual(attribution['background_false_alarm_rate'], [0, 1])
        self.assertEqual(attribution['span_speech_fraction'], [1, 1])
        self.assertEqual(attribution['span_speech_frames'], [8, 1])

    def test_floor_broad_four_of_eight_inverts_to_no_speech(self):
        report = calibrated_report(readings(('broad-a', 'floor', 4, 8)), INVENTORY)
        view = report.view()
        self.assertEqual(report.estimate, Fraction(0, 1))
        self.assertEqual(view['speech_fraction'], [0, 1])
        self.assertFalse(view['native_required'])
        attribution = view['attribution'][0]
        self.assertEqual(attribution['span_speech_fraction'], [0, 1])
        self.assertEqual(attribution['span_speech_frames'], [0, 1])

    def test_same_observed_share_diverges_under_calibration_but_legacy_agrees(self):
        anchor = calibrated_report(readings(('anchor-a', 'gate', 4, 8)), INVENTORY).view()
        broad = calibrated_report(readings(('broad-a', 'floor', 4, 8)), INVENTORY).view()
        # The old dashboard saw the identical 1/2 share for both probes.
        self.assertEqual(anchor['legacy_dashboard']['speech_fraction'], [1, 2])
        self.assertEqual(broad['legacy_dashboard']['speech_fraction'], [1, 2])
        self.assertTrue(anchor['legacy_dashboard']['native_required'])
        self.assertTrue(broad['legacy_dashboard']['native_required'])
        # Calibration separates the two reference-backed conclusions.
        self.assertEqual(anchor['speech_fraction'], [1, 1])
        self.assertEqual(broad['speech_fraction'], [0, 1])
        self.assertTrue(anchor['native_required'])
        self.assertFalse(broad['native_required'])

    def test_mixed_edition_shift_append_lands_exactly_on_half_and_needs_native(self):
        rows = readings(('shift-a', 'floor', 4, 8), ('shift-b', 'gate', 4, 8))
        report = calibrated_report(rows, INVENTORY)
        view = report.view()
        self.assertEqual(report.estimate, Fraction(1, 2))
        self.assertEqual(view['speech_fraction'], [1, 2])
        # The half threshold is inclusive: at or above half only 16-bit.
        self.assertTrue(view['native_required'])
        self.assertEqual([item['span_speech_fraction'] for item in view['attribution']],
                         [[0, 1], [1, 1]])
        self.assertEqual(sum(item['span_speech_frames'][0] / item['span_speech_frames'][1]
                             for item in view['attribution']), 8)

    def test_exact_fractions_are_retained_for_non_trivial_counts(self):
        ref = {'edition': 'odd',
               'speech': {'positive': 6, 'frames': 8},
               'background': {'positive': 2, 'frames': 8}}
        inventory = gauges.calibration_inventory([ref])
        report = calibrated_report(readings(('odd-a', 'odd', 3, 8)), inventory)
        # q = (3/8 - 2/8) / (6/8 - 2/8) = 1/4 -> 2 speech frames of 8.
        self.assertEqual(report.estimate, Fraction(1, 4))
        self.assertEqual(report.view()['speech_fraction'], [1, 4])
        self.assertEqual(report.view()['attribution'][0]['span_speech_frames'], [2, 1])
        self.assertFalse(report.needs_native)

    def test_missing_own_edition_reference_marks_reel_insufficient(self):
        report = calibrated_report(readings(('first', 'mystery', 2, 8)), INVENTORY)
        view = report.view()
        self.assertIsNone(report.estimate)
        self.assertEqual(view['evidence_status'], 'insufficient')
        self.assertEqual(view['method'], 'calibrated-mixture-insufficient')
        self.assertTrue(view['native_required'])
        self.assertEqual(view['attribution'][0]['status'], 'missing-reference')
        self.assertIn('mystery', view['reasons'][0])
        self.assertEqual(view['detectors'], {'mystery': None})

    def test_zero_frame_reference_class_is_support_insufficient(self):
        broken = {'edition': 'hollow',
                  'speech': {'positive': 0, 'frames': 0},
                  'background': {'positive': 3, 'frames': 8}}
        inventory = gauges.calibration_inventory([broken])
        report = calibrated_report(readings(('hollow-a', 'hollow', 1, 8)), inventory)
        self.assertIsNone(report.estimate)
        self.assertEqual(report.view()['attribution'][0]['status'],
                         'missing-reference-class')
        self.assertTrue(report.needs_native)

    def test_non_separating_edition_even_with_rates_is_insufficient(self):
        equal = {'edition': 'flat',
                 'speech': {'positive': 6, 'frames': 12},
                 'background': {'positive': 6, 'frames': 12}}
        reversed_ref = {'edition': 'reverse',
                        'speech': {'positive': 2, 'frames': 8},
                        'background': {'positive': 6, 'frames': 8}}
        for doc, status in ((equal, 'not-separating'), (reversed_ref, 'not-separating')):
            with self.subTest(edition=doc['edition']):
                inventory = gauges.calibration_inventory([doc])
                report = calibrated_report(
                    readings((f'{doc["edition"]}-a', doc['edition'], 3, 8)), inventory)
                self.assertIsNone(report.estimate)
                self.assertEqual(report.view()['attribution'][0]['status'], status)
                self.assertTrue(report.needs_native)

    def test_inversion_outside_physical_range_is_insufficient(self):
        floor_low = calibrated_report(readings(('story-a', 'floor', 1, 8)), INVENTORY)
        self.assertIsNone(floor_low.estimate)
        item = floor_low.view()['attribution'][0]
        self.assertEqual(item['status'], 'out-of-range')
        self.assertEqual(item['span_speech_fraction'], [-3, 4])
        self.assertIn('-3/4', floor_low.view()['reasons'][0])

        gate_high = calibrated_report(readings(('gate-high', 'gate', 5, 8)), INVENTORY)
        self.assertIsNone(gate_high.estimate)
        item = gate_high.view()['attribution'][0]
        self.assertEqual(item['status'], 'out-of-range')
        self.assertEqual(item['span_speech_fraction'], [5, 4])

    def test_one_uncalibrated_span_poisons_whole_reel_without_borrowing(self):
        rows = readings(('shift-a', 'floor', 4, 8),
                        ('shift-b', 'gate', 4, 8),
                        ('shift-c', 'ghost', 0, 8))
        report = calibrated_report(rows, INVENTORY)
        self.assertIsNone(report.estimate)
        statuses = [item['status'] for item in report.view()['attribution']]
        self.assertEqual(statuses, ['calibrated', 'calibrated', 'missing-reference'])
        self.assertTrue(report.needs_native)

    def test_empty_readings_are_insufficient_and_distinct(self):
        report = calibrated_report((), INVENTORY)
        self.assertIsNone(report.estimate)
        self.assertTrue(report.needs_native)
        self.assertEqual(report.view()['observed'], {'positive': 0, 'frames': 0})


class TestSupportScalingInvariance(unittest.TestCase):
    def scaled(self, base, speech_scale=1, background_scale=1):
        doc = json.loads(json.dumps(base))
        sp = doc['speech']
        bg = doc['background']
        doc['speech'] = {'positive': sp['positive'] * speech_scale,
                         'frames': sp['frames'] * speech_scale}
        doc['background'] = {'positive': bg['positive'] * background_scale,
                             'frames': bg['frames'] * background_scale}
        return doc

    def assert_same_decision(self, base, row_spec, scaled_docs):
        base_inventory = gauges.calibration_inventory([base])
        base_report = calibrated_report(readings(row_spec), base_inventory)
        base_reel = reels.Reel.parse(base['edition'], [self._span_doc(base['edition'], row_spec)])
        base_modes = [(o.mode, o.charge, o.view()['sample_width'])
                      for o in dispatch.available(base_reel, base_report)]
        for scaled in scaled_docs:
            inventory = gauges.calibration_inventory([scaled])
            report = calibrated_report(readings(row_spec), inventory)
            self.assertEqual(report.estimate, base_report.estimate)
            self.assertEqual(report.needs_native, base_report.needs_native)
            reel = reels.Reel.parse(scaled['edition'], [self._span_doc(scaled['edition'], row_spec)])
            modes = [(o.mode, o.charge, o.view()['sample_width'])
                     for o in dispatch.available(reel, report)]
            self.assertEqual(modes, base_modes)

    @staticmethod
    def _span_doc(edition, row_spec):
        _span, detector, positive, frames = row_spec
        return {'name': f'{edition}-a', 'reel': edition, 'start': 0, 'rate': 8000,
                'detector': detector, 'positive': positive,
                'samples': [1] * frames}

    def test_uniformly_scaled_single_edition_support_keeps_estimate_and_bits(self):
        gate_row = ('anchor-a', 'gate', 4, 8)
        self.assert_same_decision(
            GATE, gate_row,
            [self.scaled(GATE, 7, 7), self.scaled(GATE, 1, 7), self.scaled(GATE, 3, 5)])
        floor_row = ('broad-a', 'floor', 4, 8)
        self.assert_same_decision(
            FLOOR, floor_row,
            [self.scaled(FLOOR, 2, 2), self.scaled(FLOOR, 1, 4), self.scaled(FLOOR, 5, 3)])


class TestShiftShipmentRules(unittest.TestCase):
    def entries(self):
        entries = []
        for name in SHIFT_REQUEST['reels']:
            reel = reel_from_example(f'{name}.json')
            entries.append((reel, proof_for(reel)))
        return entries

    def test_deployed_coverage_rule_fits_all_three_reels_in_budget_32(self):
        request = dispatch.Request.parse(SHIFT_REQUEST)
        report, chosen = dispatch.plan_coverage(self.entries(), request)
        self.assertEqual(report['rule'], dispatch.RULE_COVERAGE_FIRST)
        self.assertEqual(report['used_payload_bytes'], 32)
        self.assertEqual(report['free_payload_bytes'], 0)
        self.assertEqual(report['waiting'], [])
        self.assertEqual([(offer.reel, offer.mode, offer.charge) for offer in chosen],
                         [('anchor', 'native', 16),
                          ('broad', 'listen', 8),
                          ('spare', 'listen', 8)])
        self.assertEqual([item['bits_per_sample'] for item in report['manifest']],
                         [16, 8, 8])
        self.assertEqual(report['deferred_reels'], [])

    def test_precision_first_alternative_receipts_differ(self):
        request = dispatch.Request.parse(SHIFT_REQUEST)
        report, chosen = dispatch.plan(self.entries(), request)
        self.assertEqual(report['rule'], dispatch.RULE_PRECISION_FIRST)
        self.assertEqual([(offer.reel, offer.mode, offer.charge) for offer in chosen],
                         [('anchor', 'native', 16), ('broad', 'native', 16)])
        self.assertEqual(report['waiting'], ['spare'])
        deferred = report['deferred_reels'][0]
        self.assertEqual(deferred['reel'], 'spare')
        self.assertEqual(deferred['least_allowed_payload_bytes'], 8)
        self.assertEqual(deferred['modes'], ['native', 'listen'])
        self.assertFalse(deferred['would_fit_remaining_capacity'])


if __name__ == '__main__':
    unittest.main()
