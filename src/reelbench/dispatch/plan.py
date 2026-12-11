"""Account for the staging bay in PCM bytes, independent of WAV headers."""
from dataclasses import dataclass

from reelbench.pcm import api as pcm


@dataclass(frozen=True)
class Load:
    chosen: tuple
    waiting: tuple
    budget: int

    def __post_init__(self):
        if self.charge > self.budget:
            raise pcm.Conflict('shipping plan exceeds the payload budget')
        names = [offer.reel for offer in self.chosen]
        if len(set(names)) != len(names):
            raise pcm.Conflict('shipping plan includes a reel twice')
        if set(names) & set(self.waiting):
            raise pcm.Conflict('shipped reels cannot also be waiting')

    @property
    def charge(self):
        return sum(offer.charge for offer in self.chosen)

    def view(self):
        return {
            'chosen': [offer.view() for offer in self.chosen],
            'waiting': list(self.waiting),
            'budget': self.budget,
            'used_payload_bytes': self.charge,
            'free_payload_bytes': self.budget - self.charge,
        }


def choose(options, budget):
    """Attended work uses native media in the order recorded by the clerk."""
    delivered = []
    waiting = []
    left = budget
    for candidates in options:
        native = candidates[0]
        if native.charge > left:
            waiting.append(native.reel)
            continue
        left -= native.charge
        delivered.append(native)
    return Load(tuple(delivered), tuple(waiting), budget)


def choose_coverage(options, budget):
    """Shift policy that maximizes the number of complete recordings heard.

    Candidates arrive in the clerk's request order; each reel's cheapest
    representation allowed by its calibrated witness is selected (8-bit
    ``listen`` when the estimated speech share is below one half, otherwise
    the only permissible 16-bit ``native``).  The reel ships when that charge
    fits the remaining PCM budget and is deferred to the next shift otherwise.
    Every requested reel is still decided exactly once by ``Load``.
    """
    delivered = []
    waiting = []
    left = budget
    for candidates in options:
        chosen = min(candidates, key=lambda offer: (offer.charge, offer.mode))
        if chosen.charge > left:
            waiting.append(chosen.reel)
            continue
        left -= chosen.charge
        delivered.append(chosen)
    return Load(tuple(delivered), tuple(waiting), budget)


def compare(options):
    return {
        rows[0].reel: {row.mode: row.charge for row in rows}
        for rows in options
    }


def validate_request(request, options, load):
    offered = {group[0].reel: group for group in options}
    actual = set(load.waiting)
    for offer in load.chosen:
        if offer not in offered.get(offer.reel, ()):
            raise pcm.Conflict('shipment selected a representation outside the eligible set')
        actual.add(offer.reel)
    if len(set(load.waiting)) != len(load.waiting):
        raise pcm.Conflict('a waiting reel was listed twice')
    if actual != set(request.reels):
        raise pcm.Conflict('shipping plan must decide every requested reel')
    if load.budget != request.budget:
        raise pcm.Conflict('shipping plan changed the byte budget')


def waiting_report(load, options):
    lookup = {group[0].reel: group for group in options}
    free = load.budget - load.charge
    result = []
    for name in load.waiting:
        candidates = lookup[name]
        least = min(item.charge for item in candidates)
        result.append({
            'reel': name,
            'least_allowed_payload_bytes': least,
            'would_fit_remaining_capacity': least <= free,
            'modes': [item.mode for item in candidates],
        })
    return result
