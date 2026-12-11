"""Plan the work that the staging bay can actually ship."""
from .offer import Offer, Request, available, for_reel, offer_summary
from .plan import Load, choose, compare, validate_request, waiting_report


def plan(entries, request):
    options = tuple(available(reel, proof) for reel, proof in entries)
    load = choose(options, request.budget)
    validate_request(request, options, load)
    candidates = waiting_report(load, options)
    return {
        **load.view(),
        'available_payload_bytes': compare(options),
        'input_order': list(request.reels),
        'deferred_reels': candidates,
        'manifest': [offer_summary(offer) for offer in load.chosen],
    }, load.chosen


def plan_summary(records):
    modes = {'native': 0, 'listen': 0}
    total = 0
    for record in records:
        modes[record['mode']] += 1
        total += record['payload_bytes']
    return {'parcel_count': sum(modes.values()), 'by_mode': modes, 'payload_bytes': total}
