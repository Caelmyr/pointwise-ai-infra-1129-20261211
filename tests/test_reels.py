import unittest

from reelbench.demo import FIXTURE, span
from reelbench.pcm import api as pcm
from reelbench.reels import api as reels


class TestReels(unittest.TestCase):
    def test_out_of_order_log_read_preserves_positions_and_digest(self):
        a = span('story', detector='floor')
        b = span('story', key='story-end', start=8, detector='gate')
        assembled = reels.Reel.parse('story', [b, a])
        saved = reels.Reel.parse('story', [a, b])
        self.assertEqual(assembled.identity, saved.identity)
        self.assertEqual(assembled.samples(), tuple(FIXTURE * 2))
        self.assertEqual(assembled.frames, 16)

    def test_new_continuation_changes_scope_and_records_switch_frame(self):
        first = span('story', detector='floor')
        original = reels.Reel.parse('story', [first])
        next_doc = span('story', key='story-end', start=8, detector='gate')
        changed = reels.Reel.parse('story', [first, next_doc])
        self.assertNotEqual(changed.identity, original.identity)
        transitions = changed.acquisition_card()['edition_changes']
        self.assertEqual(transitions, [{'frame': 8, 'prev_edition': 'floor', 'next_edition': 'gate'}])

    def test_gaps_overlaps_and_foreign_reel_fail_before_joining(self):
        reel = reels.Reel.parse('story', [span('story')])
        for start in (7, 9):
            extra = reels.Span.parse(span('story', key='next-a', start=start))
            with self.assertRaisesRegex(pcm.Conflict, 'first frame'):
                reel.ensure_append(extra)
        foreign = reels.Span.parse(span('other', start=8))
        with self.assertRaisesRegex(pcm.Conflict, 'different reel'):
            reel.ensure_append(foreign)

    def test_rate_change_has_no_implicit_resampling(self):
        reel = reels.Reel.parse('story', [span('story')])
        new = dict(span('story', key='later', start=8), rate=16000)
        with self.assertRaisesRegex(pcm.Conflict, 'sample rate changes'):
            reel.ensure_append(reels.Span.parse(new))
        self.assertEqual(reel.rate, 8000)
        self.assertEqual(reel.frames, len(FIXTURE))

    def test_window_can_cross_source_boundary_without_duplicate_frames(self):
        first = span('story', positive=0, samples=[1, 2, 3])
        second = span('story', key='tail', start=3, positive=0, samples=[-5, -6, -7])
        reel = reels.Reel.parse('story', [first, second])
        self.assertEqual(reel.frame_slice(2, 5), (3, -5, -6))
        self.assertEqual(reel.frame_slice(3, 3), ())
        with self.assertRaises(pcm.Invalid):
            reel.frame_slice(0, 7)

    def test_audio_extent_and_counter_are_validated_on_import(self):
        for doc in (span('long', start=pcm.MAX_FRAMES), span('noisy', positive=9),
                    span('bad', positive=0, samples=[-32769])):
            with self.subTest(reel=doc['reel']), self.assertRaises(pcm.Invalid):
                reels.Span.parse(doc)
        maximum = reels.Span.parse(span('last', start=pcm.MAX_FRAMES - 8))
        self.assertEqual(maximum.end, pcm.MAX_FRAMES)

    def test_inspection_keeps_exact_duration_and_requested_prefix(self):
        source = span('turn', samples=[-256, 0, 100, 200], positive=1)
        reel = reels.Reel.parse('turn', [source])
        view = reels.inspection(reel)
        self.assertEqual(view['duration_seconds'], {'numerator': 1, 'denominator': 2000})
        self.assertEqual(view['peak'], 256)
        self.assertEqual(reels.audition_card(reel, 2), {
            'end_frame': 2, 'minimum': -256, 'maximum': 0, 'zero_count': 1,
        })
