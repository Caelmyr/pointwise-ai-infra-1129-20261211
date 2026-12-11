import unittest
from unittest.mock import patch

from reelbench.dispatch import api as dispatch
from reelbench.pcm import api as pcm

from common import measured, recorded


class TestDispatch(unittest.TestCase):
    def entries(self, *names):
        sources = [recorded(name) for name in names]
        return [(reel, measured(reel)) for reel in sources]

    def test_native_and_listen_charges_use_actual_pcm_width(self):
        reel = recorded()
        native, listen = dispatch.available(reel, measured(reel))
        self.assertEqual((native.charge, listen.charge), (16, 8))
        self.assertEqual(native.view()['frames'], listen.view()['frames'])
        self.assertEqual(listen.view()['sample_width'], 1)
        self.assertEqual(native.source_digest, reel.identity)

    def test_exact_budget_exposes_deferred_reel_and_its_least_charge(self):
        request = dispatch.Request.parse({'reels': ['first', 'second'], 'payload_budget': 16})
        report, offers = dispatch.plan(self.entries('first', 'second'), request)
        self.assertEqual(report['used_payload_bytes'], 16)
        self.assertEqual(report['waiting'], ['second'])
        self.assertEqual(report['deferred_reels'][0]['least_allowed_payload_bytes'], 8)
        self.assertEqual([offer.reel for offer in offers], ['first'])

    def test_high_observation_blocks_compact_offer_and_preserves_native(self):
        reel = recorded(positive=4)
        proof = measured(reel)
        with self.assertRaisesRegex(pcm.Conflict, 'native precision'):
            dispatch.for_reel(reel, proof, 'listen')
        choices = dispatch.available(reel, proof)
        self.assertEqual([offer.mode for offer in choices], ['native'])
        self.assertEqual(choices[0].witness['speech_fraction'], [1, 2])

    def test_invalid_load_cannot_double_spend_or_double_list_a_reel(self):
        reel = recorded()
        one, two = dispatch.available(reel, measured(reel))
        with self.assertRaisesRegex(pcm.Conflict, 'exceeds'):
            dispatch.Load((one,), (), 15)
        with self.assertRaisesRegex(pcm.Conflict, 'twice'):
            dispatch.Load((one, two), (), 24)
        with self.assertRaisesRegex(pcm.Conflict, 'also be waiting'):
            dispatch.Load((one,), (reel.name,), 16)

    def test_custom_selector_must_decide_each_reel_using_eligible_offer(self):
        req = dispatch.Request.parse({'reels': ['first', 'second'], 'payload_budget': 24})
        first = recorded('first')
        offer = dispatch.for_reel(first, measured(first), 'native')
        with patch('reelbench.dispatch.api.choose', return_value=dispatch.Load((offer,), (), 24)):
            with self.assertRaisesRegex(pcm.Conflict, 'decide every'):
                dispatch.plan(self.entries('first', 'second'), req)
        with patch('reelbench.dispatch.api.choose', return_value=dispatch.Load((offer,), ('second',), 25)):
            with self.assertRaisesRegex(pcm.Conflict, 'changed the byte budget'):
                dispatch.plan(self.entries('first', 'second'), req)

    def test_one_reel_can_be_decided_once_and_budget_must_be_integer(self):
        for body in ({'reels': ['sample', 'sample'], 'payload_budget': 64},
                     {'reels': ['sample'], 'payload_budget': True},
                     {'reels': [], 'payload_budget': 64}):
            with self.subTest(body=body), self.assertRaises(pcm.Invalid):
                dispatch.Request.parse(body)
        valid = dispatch.Request.parse({'reels': ['sample'], 'payload_budget': 16})
        self.assertEqual(valid.reels, ('sample',))
        self.assertEqual(valid.budget, 16)

    def test_shipping_breakdown_reconstructs_manifest_budget(self):
        first = recorded('first')
        second = recorded('second')
        offers = (dispatch.for_reel(first, measured(first), 'native').view(),
                  dispatch.for_reel(second, measured(second), 'listen').view())
        self.assertEqual(dispatch.plan_summary(offers), {
            'parcel_count': 2, 'by_mode': {'native': 1, 'listen': 1}, 'payload_bytes': 24,
        })

    def test_deferral_remains_visible_when_no_format_fits_the_request(self):
        request = dispatch.Request.parse({'reels': ['first'], 'payload_budget': 3})
        report, choices = dispatch.plan(self.entries('first'), request)
        self.assertEqual(choices, ())
        self.assertEqual(report['used_payload_bytes'], 0)
        self.assertEqual(report['free_payload_bytes'], 3)
        self.assertFalse(report['deferred_reels'][0]['would_fit_remaining_capacity'])
        self.assertEqual(report['deferred_reels'][0]['modes'], ['native', 'listen'])
