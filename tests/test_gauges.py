from fractions import Fraction
import unittest

from reelbench.gauges import api as gauges
from reelbench.pcm import api as pcm

from common import FLOOR, GATE


class TestGauges(unittest.TestCase):
    def test_known_speech_and_background_ratios_stay_distinct(self):
        floor = gauges.Reference.parse(FLOOR)
        report = floor.view()
        self.assertEqual(report['detected_speech_fraction'], [1, 1])
        self.assertEqual(report['false_alarm_fraction'], [1, 2])
        self.assertEqual(report['status'], 'ready')
        self.assertEqual(floor.document(), FLOOR)

    def test_empty_known_class_is_represented_without_division_by_zero(self):
        missing = dict(GATE, speech={'positive': 0, 'frames': 0})
        reference = gauges.Reference.parse(missing)
        report = reference.view()
        self.assertEqual(report['status'], 'missing-reference-class')
        self.assertIsNone(report['detected_speech_fraction'])
        self.assertEqual(report['false_alarm_fraction'], [0, 1])

    def test_equal_reference_rates_are_not_an_identified_detector(self):
        same = dict(FLOOR, speech={'positive': 6, 'frames': 12})
        records = gauges.calibration_inventory([same, GATE])
        ready = gauges.calibration_card(records)
        self.assertEqual(ready['ready'], ['gate'])
        self.assertEqual(ready['review'], ['floor'])
        self.assertEqual(ready['references'][0]['separation_fraction'], [0, 1])

    def test_counts_reject_a_positive_observation_beyond_its_support(self):
        for values in ({'positive': -1, 'frames': 8}, {'positive': 5, 'frames': 4}):
            with self.subTest(values=values), self.assertRaises(pcm.Invalid):
                gauges.Count.parse(values, 'reference')
        valid = gauges.Count.parse({'positive': 0, 'frames': 8}, 'valid class')
        self.assertEqual(valid.fraction, Fraction(0))
        self.assertEqual(valid.document(), {'positive': 0, 'frames': 8})

    def test_probe_report_does_not_move_counts_between_editions(self):
        measurements = (gauges.Reading('long', 'floor', 1, 7), gauges.Reading('short', 'gate', 5, 5))
        evidence = gauges.observed_report(measurements, gauges.calibration_inventory([FLOOR, GATE]))
        view = evidence.view()
        self.assertEqual(view['observed'], {'positive': 6, 'frames': 12})
        self.assertEqual(view['observed_by_edition']['floor']['positive_fraction'], [1, 7])
        self.assertEqual(view['observed_by_edition']['gate']['positive_fraction'], [1, 1])
        self.assertEqual([row['detector'] for row in view['spans']], ['floor', 'gate'])

    def test_unknown_edition_keeps_observed_count_but_no_reference(self):
        rows = [gauges.Reading('first', 'missing', 2, 8)]
        view = gauges.observed_report(rows, gauges.calibration_inventory([GATE])).view()
        self.assertEqual(view['detectors'], {'missing': None})
        self.assertEqual(view['observed'], {'positive': 2, 'frames': 8})
        self.assertEqual(view['speech_fraction'], [1, 4])

    def test_attended_threshold_is_inclusive_and_empty_is_distinct(self):
        report = gauges.observed_report([gauges.Reading('equal', 'floor', 4, 8)], {})
        empty = gauges.observed_report([], {})
        self.assertTrue(report.needs_native)
        self.assertTrue(empty.needs_native)
        self.assertIsNone(empty.view()['speech_fraction'])
        self.assertEqual(empty.view()['observed'], {'positive': 0, 'frames': 0})

    def test_reference_metric_is_invariant_to_uniform_support_scaling(self):
        ordinary = gauges.Reference.parse(GATE)
        repeat = dict(GATE, speech={'positive': 28, 'frames': 56})
        repeated = gauges.Reference.parse(repeat)
        left = ordinary.view()
        right = repeated.view()
        self.assertEqual(left['status'], right['status'])
        self.assertEqual(left['detected_speech_fraction'], right['detected_speech_fraction'])
        self.assertEqual(left['false_alarm_fraction'], right['false_alarm_fraction'])
        self.assertGreater(right['speech']['frames'], left['speech']['frames'])
