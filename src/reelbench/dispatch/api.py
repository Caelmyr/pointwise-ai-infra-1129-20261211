"""Plan the work that the staging bay can actually ship."""
from .offer import Offer, Request, available, for_reel, offer_summary
from .plan import Load, choose, choose_coverage, compare, validate_request, waiting_report

RULE_PRECISION_FIRST = 'precision-first-native'
RULE_COVERAGE_FIRST = 'coverage-first-cheapest'


def build_plan(entries, request, selector, rule):
    options = tuple(available(reel, proof) for reel, proof in entries)
    load = selector(options, request.budget)
    validate_request(request, options, load)
    candidates = waiting_report(load, options)
    return {
        **load.view(),
        'rule': rule,
        'rule_description': (
            'every requested reel is decided in request order; the selector '
            'uses the eligible representation with the smallest PCM charge and '
            'defers a reel whose charge exceeds the remaining budget'
            if rule == RULE_COVERAGE_FIRST else
            'every requested reel is decided in request order; always select '
            'the original 16-bit native offer and first-fit it into the budget'
        ),
        'available_payload_bytes': compare(options),
        'input_order': list(request.reels),
        'deferred_reels': candidates,
        'manifest': [offer_summary(offer) for offer in load.chosen],
    }, load.chosen


def plan(entries, request):
    """Original precision-first shift rule (native in clerk order)."""
    return build_plan(entries, request, choose, RULE_PRECISION_FIRST)


def plan_coverage(entries, request):
    """Deployed shift rule: fit the most complete recordings this shift."""
    return build_plan(entries, request, choose_coverage, RULE_COVERAGE_FIRST)


def plan_summary(records):
    modes = {'native': 0, 'listen': 0}
    total = 0
    for record in records:
        modes[record['mode']] += 1
        total += record['payload_bytes']
    return {'parcel_count': sum(modes.values()), 'by_mode': modes, 'payload_bytes': total}
