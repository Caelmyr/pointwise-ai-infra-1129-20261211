from fractions import Fraction
import unittest

from reelbench.demo import span
from reelbench.meter import api as meter
from reelbench.pcm import api as pcm
from reelbench.reels import api as reels


class TestMeter(unittest.TestCase):
    def source(self):
        left = span('voice', 'floor', positive=0, samples=[12, -7, 0, 32767])
        right = span('voice', 'gate', positive=0, start=4, key='voice-end', samples=[1, -2, 7, -32])
        return reels.Reel.parse('voice', [right, left])

    def test_native_audio_matches_across_all_source_spans(self):
        reel = self.source()
        audio = pcm.decode(pcm.encode(reel.samples(), reel.rate, 'native'))
        card = meter.readout(reel, audio)
        self.assertTrue(card['same_samples'])
        self.assertEqual(card['incomplete_spans'], [])
        self.assertEqual(meter.review_status(card), ['same-recording'])
        self.assertEqual(card['source_spans'][1]['intake']['start_frame'], 4)

    def test_compact_audio_uses_expected_quantization_with_known_loss(self):
        reel = self.source()
        audio = pcm.decode(pcm.encode(reel.samples(), reel.rate, 'listen'))
        card = meter.readout(reel, audio)
        self.assertFalse(card['same_samples'])
        self.assertEqual(card['quantization']['deviations_from_encode'], 0)
        self.assertEqual(card['source_spans'][0]['differences']['changed_frames'], 3)
        self.assertEqual(meter.review_status(card), ['sample-values-changed'])

    def test_partial_overlap_never_credits_the_unheard_frames(self):
        reel = self.source()
        audio = pcm.decode(pcm.encode(reel.samples()[:5], reel.rate, 'native'))
        card = meter.readout(reel, audio)
        self.assertEqual(card['missing_source_frames'], 3)
        self.assertEqual(card['incomplete_spans'], ['voice-end'])
        self.assertEqual(card['source_spans'][1]['intake']['compared_frames'], 1)
        self.assertEqual(card['source_spans'][1]['intake']['missing_frames'], 3)

    def test_distinct_rate_disables_comparison_in_source_coordinates(self):
        reel = self.source()
        audio = pcm.decode(pcm.encode(reel.samples(), 16000, 'native'))
        card = meter.readout(reel, audio)
        self.assertFalse(card['same_rate'])
        self.assertEqual(card['samples']['compared_frames'], 0)
        self.assertIsNone(card['source_spans'][0]['intake'])
        self.assertEqual(card['unmatched_received_frames'], 8)
        self.assertIn('different-rate', meter.review_status(card))

    def test_zero_source_power_has_no_claimed_relative_energy(self):
        error = meter.Differences()
        self.assertIsNone(error.view()['signed_bias'])
        error.update(0, 7)
        error.update(0, -5)
        self.assertEqual(error.bias, Fraction(1))
        self.assertEqual(error.error_power, Fraction(37))
        self.assertIsNone(error.energy_ratio)
        self.assertEqual(error.view()['changed_frames'], 2)

    def test_substituted_frames_are_distinguished_from_expected_rounding(self):
        reel = self.source()
        altered = pcm.decode(pcm.encode([0] * 8, reel.rate, 'listen'))
        actual = meter.readout(reel, altered)['quantization']
        self.assertEqual(actual['deviations_from_encode'], 4)
        self.assertEqual(actual['first_deviation'], 1)
        self.assertEqual(actual['largest_deviation_run'], 1)

    def test_an_entire_missing_span_reports_no_overlapping_sample_range(self):
        reel = self.source()
        partial = pcm.decode(pcm.encode(reel.samples()[:4], reel.rate, 'native'))
        card = meter.readout(reel, partial)
        self.assertIsNone(card['source_spans'][1]['intake'])
        self.assertEqual(card['source_spans'][1]['source_start'], 4)
        self.assertEqual(card['source_spans'][1]['source_end'], 8)
        self.assertEqual(card['source_spans'][1]['differences']['compared_frames'], 0)

    def test_receipt_can_contain_extra_frames_without_crediting_them_to_any_span(self):
        reel = self.source()
        encoded = pcm.encode(reel.samples() + (-100, 100), reel.rate, 'native')
        card = meter.readout(reel, pcm.decode(encoded))
        self.assertEqual(card['unmatched_received_frames'], 2)
        self.assertEqual(card['missing_source_frames'], 0)
        self.assertEqual(card['samples']['compared_frames'], 8)
        self.assertEqual(card['incomplete_spans'], [])
        self.assertEqual(meter.review_status(card), ['extra-intake'])

    def test_substitution_warning_is_distinct_from_ordinary_quantization(self):
        reel = self.source()
        native_replacement = pcm.encode([1] * reel.frames, reel.rate, 'native')
        card = meter.readout(reel, pcm.decode(native_replacement))
        self.assertEqual(card['samples']['changed_frames'], 7)
        self.assertEqual(card['quantization']['first_deviation'], 0)
        self.assertEqual(meter.review_status(card), ['sample-values-changed', 'outside-declared-quantization'])
