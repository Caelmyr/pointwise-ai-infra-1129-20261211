import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.request import Request, urlopen

from reelbench.__main__ import parser, run
from reelbench.demo import span
from reelbench.gateway import interface
from reelbench.gateway.http import Server
from reelbench.pcm import api as pcm

from common import GATE, desk


class TestGateway(unittest.TestCase):
    def setUp(self):
        self.desk = desk(self)

    def invoke(self, method, path, document=None):
        route, address = interface.locate(method, path)
        return interface.execute(self.desk, route, address, document)

    def test_route_discovery_names_document_and_address_requirements(self):
        listing = self.invoke('GET', '/routes')['routes']
        self.assertIn({'method': 'POST', 'path': '/stage/<reel>', 'json': True}, listing)
        self.assertIn({'method': 'GET', 'path': '/check-media/<reel>', 'json': False}, listing)
        self.assertEqual(self.invoke('GET', '/healthz')['status'], 'ok')

    def test_path_and_method_failures_are_independent(self):
        with self.assertRaises(interface.WrongMethod) as error:
            self.invoke('GET', '/stage/one')
        self.assertEqual(error.exception.allowed, 'POST')
        with self.assertRaises(pcm.Absent):
            self.invoke('POST', '/stage/one/unexpected')
        with self.assertRaises(pcm.Invalid):
            self.invoke('GET', '/receipt/one?compact=true')

    def test_actual_listener_output_matches_cli_extract_file(self):
        self.invoke('POST', '/append', span('tale'))
        package = self.invoke('POST', '/stage/tale', {'mode': 'native'})
        accepted = self.invoke('POST', '/collect', package['envelope'])
        self.assertEqual(self.invoke('GET', '/receipt/tale'), accepted)
        with TemporaryDirectory() as output:
            path = Path(output) / 'listener.wav'
            text = ['--db', str(self.desk.vault.database), 'wav-out', 'receipt', 'tale', str(path)]
            written = run(parser().parse_args(text))
            self.assertEqual(written['recording']['frames'], 8)
            self.assertEqual(pcm.decode(path.read_bytes()).summary(), accepted['recording'])

    def test_dispatch_uses_one_charge_budget_and_returns_actual_packages(self):
        self.invoke('POST', '/append', span('near'))
        self.invoke('POST', '/append', span('far'))
        request = {'reels': ['near', 'far'], 'payload_budget': 16}
        response = self.invoke('POST', '/dispatch', request)
        self.assertEqual(response['plan']['waiting'], ['far'])
        self.assertEqual(response['shipping']['payload_bytes'], 16)
        package, = response['parcels']
        self.assertEqual(package['offer']['reel'], 'near')
        self.assertEqual(self.invoke('GET', '/parcel/' + package['authorization']), package)
        self.assertEqual(self.invoke('GET', '/healthz')['staged'], 1)

    def test_media_route_compares_receipt_bytes_to_source(self):
        # GATE gold standard (speech 4/8, background 0/8) calibrates the
        # gate span with one positive of eight to a speech share of 1/4,
        # which is below one half and therefore permits the 8-bit listen mode.
        self.invoke('POST', '/calibrate', GATE)
        self.invoke('POST', '/append', span('tale', positive=1))
        package = self.invoke('POST', '/stage/tale', {'mode': 'listen'})
        self.invoke('POST', '/collect', package['envelope'])
        checked = self.invoke('GET', '/check-media/tale')
        self.assertEqual(checked['received_width'], 1)
        self.assertFalse(checked['same_samples'])
        self.assertEqual(checked['quantization']['deviations_from_encode'], 0)
        self.assertEqual(checked['source_spans'][0]['intake']['compared_frames'], 8)

    def test_failed_early_receipt_does_not_change_staged_status(self):
        self.invoke('POST', '/calibrate', GATE)
        self.invoke('POST', '/append', span('tale'))
        self.invoke('POST', '/stage/tale', {'mode': 'native'})
        with self.assertRaisesRegex(pcm.Absent, 'no receipt'):
            self.invoke('GET', '/receipt/tale')
        prepared = self.invoke('GET', '/prepared/tale')
        self.assertFalse(prepared['received'])
        self.assertEqual(prepared['staged'], 1)

    def test_local_tcp_listener_uses_same_durable_receipt(self):
        self.invoke('POST', '/append', span('tale'))
        item = self.invoke('POST', '/stage/tale', {'mode': 'native'})
        with Server(('127.0.0.1', 0), self.desk.vault.database) as service:
            thread = Thread(target=service.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
            thread.start()
            try:
                host = f'http://127.0.0.1:{service.server_port}'
                request = Request(host + '/collect', json.dumps(item['envelope']).encode('ascii'),
                                  headers={'Content-Type': 'application/json'}, method='POST')
                with urlopen(request, timeout=3) as response:
                    collected = json.load(response)
                with urlopen(host + '/receipt/tale', timeout=3) as response:
                    loaded = json.load(response)
            finally:
                service.shutdown()
                thread.join(3)
        self.assertEqual(collected, loaded)
        self.assertEqual(loaded, self.invoke('GET', '/receipt/tale'))
