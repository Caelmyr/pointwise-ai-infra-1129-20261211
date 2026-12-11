"""Source registration and physical transfer flows shared by both entrances."""
from reelbench.courier import api as courier
from reelbench.dispatch import api as dispatch
from reelbench.gauges import api as gauges
from reelbench.ledger.api import Vault
from reelbench.meter import api as meter
from reelbench.pcm import api as pcm
from reelbench.reels import api as reels


class Workbench:
    WRITES = {'calibrate', 'append', 'stage', 'dispatch', 'collect'}

    def __init__(self, database):
        self.vault = Vault(database)

    def do(self, operation, address=None, body=None):
        name = operation.replace('-', '_')
        action = getattr(self, f'_{name}')
        with self.vault.open(writing=operation in self.WRITES) as records:
            return action(records, address, body)

    def _healthz(self, records, _address, _body):
        return records.health()

    def _calibrate(self, records, _address, body):
        reference = gauges.Reference.parse(body)
        return dict(reference.view(), created=records.calibrate(reference.document()))

    def _calibrations(self, records, _address, _body):
        return gauges.calibration_card(self.inventory(records))

    def _append(self, records, _address, body):
        span = reels.Span.parse(body)
        old = records.span(span.name)
        if old == span.document():
            return dict(self.load(records, span.reel).view(), created=False)
        reel = self.load(records, span.reel, missing=True)
        reel.ensure_append(span)
        created = records.append(span.document())
        return dict(self.load(records, span.reel).view(), created=created)

    def _inspect(self, records, name, _body):
        reel = self.load(records, name)
        return dict(reels.inspection(reel), witness=self.proof(records, reel).view())

    def _reels(self, records, _address, _body):
        return {'reels': records.inventory()}

    def _dispatch(self, records, _address, body):
        request = dispatch.Request.parse(body)
        inventory = self.inventory(records)
        entries = []
        for name in request.reels:
            self.require_open(records, name)
            reel = self.load(records, name)
            entries.append((reel, gauges.calibrated_report(reel.readings(), inventory)))
        report, chosen = dispatch.plan_coverage(entries, request)
        source = {reel.name: reel for reel, _ in entries}
        staged = [self.write_parcel(records, source[offer.reel], offer) for offer in chosen]
        return {
            'plan': report,
            'parcels': staged,
            'shipping': dispatch.plan_summary([parcel['offer'] for parcel in staged]),
        }

    def _stage(self, records, name, body):
        fields = pcm.obj(body, ('mode',), 'stage request')
        self.require_open(records, name)
        reel = self.load(records, name)
        offer = dispatch.for_reel(reel, self.proof(records, reel), fields['mode'])
        return self.write_parcel(records, reel, offer)

    def _parcel(self, records, identifier, _body):
        package = records.package(courier.token(identifier))
        if package is None:
            raise pcm.Absent('no package for this authorization')
        return courier.verify_package(package)

    def _prepared(self, records, name, _body):
        reel = self.load(records, name)
        digest = reel.identity
        return {
            **records.prepared_summary(name),
            'source_digest': digest,
            'parcels': [courier.prepared_card(parcel, digest) for parcel in records.prepared_for(name)],
        }

    def _receipts(self, records, _name, _body):
        return courier.index(records.completed())

    def _integrity(self, records, _name, _body):
        return records.check()

    def _collect(self, records, _address, body):
        envelope = courier.Envelope.parse(body)
        package = self._parcel(records, envelope.authorization, None)
        permit = package['offer']
        previous = records.receipt_for(permit['reel'])
        if previous is not None:
            if previous['envelope'] != envelope.view():
                raise pcm.Conflict('a different recording already closed this reel')
            return courier.receipt_view(previous)
        # The authorization freezes the source identity the offer was staged
        # against; intake must represent the reel as it exists now, so a parcel
        # prepared before a legal continuation cannot close the updated reel.
        current = self.load(records, permit['reel'])
        courier.verify_source(permit, current.identity)
        received = courier.accept(permit, envelope)
        records.receive(received)
        return received

    def _receipt(self, records, name, _body):
        pcm.key(name, 'reel')
        receipt = records.receipt_for(name)
        if receipt is None:
            raise pcm.Absent('the listener has no receipt for this reel')
        return courier.bound_receipt(name, receipt)

    def _check_media(self, records, name, _body):
        receipt = self._receipt(records, name, None)
        reel = self.load(records, name)
        audio = courier.receipt_audio(receipt)
        report = meter.readout(reel, audio)
        return dict(report, findings=meter.review_status(report), receipt=receipt['receipt'])

    @staticmethod
    def load(records, name, missing=False):
        reel = reels.Reel.parse(name, records.spans(name))
        return reel if missing else reels.require_audio(reel)

    @staticmethod
    def inventory(records):
        return gauges.calibration_inventory(records.calibrations())

    def proof(self, records, reel):
        return gauges.calibrated_report(reel.readings(), self.inventory(records))

    @staticmethod
    def write_parcel(records, reel, offer):
        package = courier.stage(reel, offer)
        records.stage(package)
        return package

    @staticmethod
    def require_open(records, name):
        pcm.key(name, 'reel')
        if records.receipt_for(name) is not None:
            raise pcm.Conflict('the listener already closed this reel')
