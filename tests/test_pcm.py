from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from reelbench.pcm import api as pcm


class TestPCM(unittest.TestCase):
    def test_native_roundtrip_retains_signed_extreme_and_low_bits(self):
        samples = (-32768, -1234, -1, 0, 257, 1264, 32767)
        raw = pcm.encode(samples, 12000, 'native')
        audio = pcm.decode(raw)
        self.assertEqual(audio.samples(), samples)
        self.assertEqual(audio.summary()['payload_bytes'], len(samples) * 2)
        self.assertEqual(audio.rate, 12000)

    def test_listen_converts_to_unsigned_eight_bit_with_all_frames(self):
        raw = pcm.encode((-32768, -1, 0, 255, 256, 32767), 8000, 'listen')
        audio = pcm.decode(raw)
        self.assertEqual(audio.samples(), (-32768, -256, 0, 0, 256, 32512))
        self.assertEqual(audio.payload, bytes([0, 127, 128, 128, 129, 255]))
        self.assertEqual(audio.frames, 6)
        self.assertEqual(audio.width, 1)

    def test_incomplete_audio_is_not_silently_zero_filled(self):
        raw = pcm.encode([2, 1, 0, -45], 8000, 'native')
        with self.assertRaisesRegex(pcm.Invalid, 'incomplete PCM'):
            pcm.decode(raw[:-3])
        for candidate in (b'', b'not-a-wav', raw[:16]):
            with self.subTest(candidate=candidate), self.assertRaises(pcm.Invalid):
                pcm.decode(candidate)

    def test_json_rejects_duplicate_members_and_non_json_numbers(self):
        samples = (b'{"probe":{"count":1,"count":2}}', b'{"frames":NaN}', b'[not-json]')
        for body in samples:
            with self.subTest(body=body), self.assertRaises(pcm.Invalid):
                pcm.unpack(body)
        self.assertEqual(pcm.unpack(b'{"count":0}'), {'count': 0})
        self.assertEqual(pcm.identity({'a': 1, 'b': 2}), pcm.identity({'b': 2, 'a': 1}))

    def test_pcm_recording_card_counts_both_clips_and_silence(self):
        encoded = pcm.encode((-32768, -3, 0, 0, 5, 32767), 8000, 'native')
        report = pcm.recording_card(pcm.decode(encoded))
        self.assertEqual(report['clipped_frames'], 2)
        self.assertEqual(report['range'], {'positive': 2, 'negative': 2, 'zero': 2})
        self.assertEqual(report['peak'], 32768)

    def test_output_file_is_created_once_without_replacing_audio(self):
        with TemporaryDirectory() as folder:
            source = pcm.encode([4, 5, 6], 8000, 'native')
            path = Path(folder) / 'test.wav'
            existing = pcm.write_new_audio(path, source)
            self.assertEqual(existing['file_bytes'], len(source))
            self.assertEqual(path.read_bytes(), source)
            with self.assertRaisesRegex(pcm.Invalid, 'already exists'):
                pcm.write_new_audio(path, b'other')
            self.assertEqual(path.read_bytes(), source)

    def test_strict_fields_fail_invalid_type_and_out_of_range_input(self):
        for value in (True, 0.0, '3', 11, -1):
            with self.subTest(value=value), self.assertRaises(pcm.Invalid):
                pcm.integer(value, 0, 10, 'positive')
        self.assertEqual(pcm.integer(10, 0, 10, 'positive'), 10)
        with self.assertRaises(pcm.Invalid):
            pcm.expected_width(['listen'])

    def test_true_boundary_frame_count_bit_depth_and_rate_are_serializable(self):
        native = pcm.encode([0] * pcm.MAX_FRAMES, pcm.RATE_RANGE[1], 'native')
        report = pcm.decode(native).summary()
        self.assertEqual(report['frames'], pcm.MAX_FRAMES)
        self.assertEqual(report['payload_bytes'], pcm.MAX_FRAMES * 2)
        self.assertEqual(report['rate_hz'], pcm.RATE_RANGE[1])
        self.assertEqual(report['sample_width'], 2)
        with self.assertRaisesRegex(pcm.Invalid, 'frame count'):
            pcm.encode([], pcm.RATE_RANGE[0], 'native')
