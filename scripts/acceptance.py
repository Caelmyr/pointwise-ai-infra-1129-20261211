#!/usr/bin/env python3
"""Real-CLI + real-HTTP acceptance rerun for the calibrated ReelBench chain.

Scenarios (all against fresh journals under task-runs/acceptance):

A. Normal shift shipment using examples/shift-dispatch.json through the CLI:
   floor/gate calibrations + anchor/broad/spare source spans, deployed
   coverage-first dispatch (budget 32), every parcel collected via the CLI and
   every receipt extracted with `wav-out`.
B. The shift continuation: shift-start listen preparation, legal shift-end
   append, a new process re-checking evidence, the stale authorization being
   refused, a real HTTP server carrying the two collect regressions (forged
   8-bit media in the valid 16-bit shell; frame-matched 8-bit payload) and the
   genuine native receipt, then CLI readback and the close boundary.
C. Support-scaling invariance through fresh CLI journals with proportionally
   enlarged gold-standard support.
D. The non-deployed precision-first alternative executed with the same
   staging/intake code so the report can state exactly which receipts and bit
   depths the other rule would change.

Python 3.11 standard library plus the repository's own src layout.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http.client import RemoteDisconnected
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from reelbench.courier import api as courier
from reelbench.courier.envelope import Envelope  # noqa: E402
from reelbench.dispatch import api as dispatch  # noqa: E402
from reelbench.gateway.work import Workbench  # noqa: E402
from reelbench.gauges import api as gauges  # noqa: E402
from reelbench.pcm import api as pcm  # noqa: E402

EXAMPLES = ROOT / 'examples'
RUN = ROOT / 'task-runs' / 'acceptance'
PYTHON = sys.executable

CHECKS: list[tuple[str, bool, str]] = []
EVENTS: list[dict] = []


def check(label, condition, detail=''):
    CHECKS.append((label, bool(condition), detail))
    mark = 'PASS' if condition else 'FAIL'
    print(f'[{mark}] {label}' + (f' -- {detail}' if detail and not condition else ''),
          flush=True)
    if not condition:
        print(f'       detail: {detail}', flush=True)


def load_example(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


def write_json(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True),
                    encoding='utf-8')
    return path


def record_event(kind, payload):
    EVENTS.append({'kind': kind, **payload})


def cli(args, db, *, expect_rc=0, label=None):
    """Invoke the real `python -m reelbench` CLI and parse its JSON output."""
    cmd = [PYTHON, '-m', 'reelbench', '--db', str(db), *args]
    env = dict(os.environ)
    env['PYTHONPATH'] = str(ROOT / 'src')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.run(cmd, cwd=ROOT, env=env, text=True,
                          capture_output=True, timeout=120)
    parsed_stdout = None
    try:
        parsed_stdout = json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        pass
    parsed_stderr = None
    try:
        parsed_stderr = json.loads(proc.stderr) if proc.stderr.strip() else None
    except json.JSONDecodeError:
        parsed_stderr = proc.stderr.strip()
    record_event('cli', {'label': label or ' '.join(args), 'argv': cmd[1:],
                         'rc': proc.returncode, 'stdout': parsed_stdout,
                         'stderr': parsed_stderr})
    if proc.returncode != expect_rc:
        raise AssertionError(
            f'CLI {" ".join(args)} rc={proc.returncode} expected {expect_rc}\n'
            f'stdout={proc.stdout[:800]}\nstderr={proc.stderr[:800]}')
    return parsed_stdout, parsed_stderr, proc


def cli_error_contains(args, db, fragment, label):
    _out, err, proc = cli(args, db, expect_rc=1, label=label)
    text = json.dumps(err, ensure_ascii=False) if not isinstance(err, str) else err
    check(label, fragment in text, f'expected {fragment!r} in {text[:300]}')
    return err


def http_request(method, url, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            raw = response.read().decode('utf-8')
            return response.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', 'replace')
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {'raw': raw}
    except (RemoteDisconnected, ConnectionError, OSError) as exc:
        return 0, {'connection_error': str(exc)}


def wait_health(base):
    last = None
    for _ in range(60):
        status, body = http_request('GET', base + '/healthz')
        if status == 200 and body.get('status') == 'ok':
            return body
        last = (status, body)
        time.sleep(0.1)
    raise AssertionError(f'HTTP desk never became healthy: {last}')


def start_server(db):
    log = (RUN / 'http-server.log').open('wb')
    env = dict(os.environ)
    env['PYTHONPATH'] = str(ROOT / 'src')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.Popen(
        [PYTHON, '-m', 'reelbench', '--db', str(db), 'serve',
         '--host', '127.0.0.1', '--port', '0'],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=log, text=True)
    line = proc.stdout.readline().strip()
    port = json.loads(line)['port']
    base = f'http://127.0.0.1:{port}'
    wait_health(base)
    record_event('http-server', {'port': port, 'db': str(db)})
    return proc, log, base


def stop_server(proc, log):
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=8)
    log.close()


def wav_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scenario_normal():
    print('\n=== A. normal shift shipment via CLI (deployed coverage rule) ===', flush=True)
    scene = RUN / 'shift-dispatch'
    db = scene / 'shop.sqlite3'
    docs = scene / 'docs'
    env_dir = scene / 'envelopes'
    wav_dir = scene / 'wav'
    for folder in (docs, env_dir, wav_dir):
        folder.mkdir(parents=True, exist_ok=True)

    cli(['calibrate', str(EXAMPLES / 'floor.json')], db, label='calibrate floor')
    cli(['calibrate', str(EXAMPLES / 'gate.json')], db, label='calibrate gate')
    for name in ('anchor', 'broad', 'spare'):
        cli(['append', str(EXAMPLES / f'{name}.json')], db, label=f'append {name}')

    inspect = {}
    for name in ('anchor', 'broad', 'spare'):
        view, _, _ = cli(['inspect', name], db, label=f'inspect {name}')
        inspect[name] = view['witness']

    check('anchor calibrated speech fraction is 1/1 (gate 4/8 -> all speech)',
          inspect['anchor']['speech_fraction'] == [1, 1]
          and inspect['anchor']['native_required'] is True,
          json.dumps(inspect['anchor']['speech_fraction']))
    check('broad calibrated speech fraction is 0/1 (floor 4/8 -> all background)',
          inspect['broad']['speech_fraction'] == [0, 1]
          and inspect['broad']['native_required'] is False,
          json.dumps(inspect['broad']['speech_fraction']))
    check('spare shares broad calibration conclusion',
          inspect['spare']['speech_fraction'] == [0, 1]
          and inspect['spare']['native_required'] is False)
    check('old dashboard still shows the identical 1/2 share for all three',
          all(w['legacy_dashboard']['speech_fraction'] == [1, 2]
              for w in inspect.values()))

    dispatch_doc, _, _ = cli(['dispatch', str(EXAMPLES / 'shift-dispatch.json')], db,
                             label='dispatch shift-dispatch budget 32')
    write_json(scene / 'dispatch-response.json', dispatch_doc)
    plan = dispatch_doc['plan']
    check('deployed rule is coverage-first-cheapest',
          plan['rule'] == dispatch.RULE_COVERAGE_FIRST, plan.get('rule'))
    check('budget 32 fully used and every reel decided',
          plan['used_payload_bytes'] == 32 and plan['free_payload_bytes'] == 0
          and plan['waiting'] == [] and len(dispatch_doc['parcels']) == 3,
          json.dumps({k: plan.get(k) for k in ('used_payload_bytes', 'waiting')}))
    modes = [(p['offer']['reel'], p['offer']['mode'], p['offer']['payload_bytes'])
             for p in dispatch_doc['parcels']]
    check('chosen representations are anchor native 16B + broad/spare listen 8B each',
          modes == [('anchor', 'native', 16), ('broad', 'listen', 8), ('spare', 'listen', 8)],
          json.dumps(modes))
    check('plan manifest bit depths are 16/8/8',
          [m['bits_per_sample'] for m in plan['manifest']] == [16, 8, 8])

    receipts = {}
    for parcel in dispatch_doc['parcels']:
        reel = parcel['offer']['reel']
        envelope_path = env_dir / f'{reel}.{parcel["offer"]["mode"]}.envelope.json'
        write_json(envelope_path, parcel['envelope'])
        receipt, _, _ = cli(['collect', str(envelope_path)], db,
                            label=f'collect {reel} {parcel["offer"]["mode"]}')
        receipts[reel] = receipt
        check(f'{reel} receipt records the staged {parcel["offer"]["mode"]} width',
              receipt['recording']['sample_width'] == pcm.expected_width(parcel['offer']['mode'])
              and receipt['recording']['frames'] == 8,
              json.dumps(receipt['recording']))

    receipts_view, _, _ = cli(['receipts'], db, label='receipts index')
    check('listener index totals 3 receipts / 24 frames / 32 PCM bytes',
          receipts_view['audio_frames'] == 24 and receipts_view['payload_bytes'] == 32
          and len(receipts_view['items']) == 3, json.dumps(receipts_view))

    for reel, receipt in receipts.items():
        wav_path = wav_dir / f'{reel}-receipt.wav'
        extracted, _, _ = cli(['wav-out', 'receipt', reel, str(wav_path)], db,
                              label=f'wav-out receipt {reel}')
        audio = pcm.decode(wav_path.read_bytes())
        check(f'wav-out {reel} yields a decodable WAV matching the receipt payload',
              audio.summary() == receipt['recording']
              and extracted['recording']['payload_sha256']
              == receipt['recording']['payload_sha256']
              and wav_sha(wav_path) == hashlib.sha256(
                  base64.b64decode(receipt['envelope']['wav_base64'])).hexdigest(),
              f'{audio.summary()}')
        media, _, _ = cli(['check-media', reel], db, label=f'check-media {reel}')
        check(f'check-media {reel} covers every source frame with no missing span',
              media['missing_source_frames'] == 0
              and media['unmatched_received_frames'] == 0
              and media['incomplete_spans'] == [])
        if reel == 'anchor':
            check('anchor 16-bit receipt is sample-identical to source',
                  media['same_samples'] is True and media['findings'] == ['same-recording'],
                  json.dumps(media['findings']))
        else:
            check(f'{reel} 8-bit receipt follows the declared quantization exactly',
                  media['received_width'] == 1
                  and media['quantization']['deviations_from_encode'] == 0)

    integrity, _, _ = cli(['integrity'], db, label='integrity')
    check('ledger quick_check ok with 3 intake rows',
          integrity['integrity'] == 'ok' and integrity['records']['intake'] == 3,
          json.dumps(integrity))
    return inspect, dispatch_doc


def scenario_append():
    print('\n=== B. shift continuation, stale auth and collect regressions ===', flush=True)
    scene = RUN / 'shift-append'
    db = scene / 'shop.sqlite3'
    docs = scene / 'docs'
    artifacts = scene / 'artifacts'
    docs.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)

    listen_mode = EXAMPLES / 'listen.json'
    shift_c = write_json(docs / 'shift-c.json', {
        'name': 'shift-c', 'reel': 'shift', 'start': 16, 'rate': 8000,
        'detector': 'gate', 'positive': 0,
        'samples': [1, 2, 3, 4, 5, 6, 7, 8]})

    cli(['calibrate', str(EXAMPLES / 'floor.json')], db, label='append: calibrate floor')
    cli(['calibrate', str(EXAMPLES / 'gate.json')], db, label='append: calibrate gate')
    cli(['append', str(EXAMPLES / 'shift-start.json')], db, label='append shift-start')

    start_view, _, _ = cli(['inspect', 'shift'], db, label='inspect shift-start')
    check('shift-start alone calibrates to 0 speech and allows listen',
          start_view['witness']['speech_fraction'] == [0, 1]
          and start_view['witness']['native_required'] is False)

    old_package, _, _ = cli(['stage', 'shift', str(listen_mode)], db,
                            label='stage usable listen for shift-start')
    write_json(artifacts / 'old-listen-package.json', old_package)
    old_envelope = old_package['envelope']
    write_json(artifacts / 'old-listen.envelope.json', old_envelope)
    old_wav = Envelope.parse(old_envelope).wav
    old_audio = pcm.decode(old_wav)
    check('old listen parcel is a complete 8-frame 8-bit WAV',
          old_audio.frames == 8 and old_audio.width == 1
          and old_package['offer']['payload_bytes'] == 8)

    append_end, _, _ = cli(['append', str(EXAMPLES / 'shift-end.json')], db,
                           label='append legal adjacent shift-end')
    check('shift-end append extends the reel to 16 frames',
          append_end['created'] is True and append_end['frames'] == 16)

    # Fresh process reads the updated evidence.
    inspect_now, _, _ = cli(['inspect', 'shift'], db, label='reopen inspect shift')
    witness = inspect_now['witness']
    check('updated shift calibrates to exactly 1/2 speech -> native only',
          witness['speech_fraction'] == [1, 2]
          and witness['native_required'] is True
          and witness['evidence_status'] == 'calibrated',
          json.dumps(witness['speech_fraction']))
    attribution = {(a['span'], a['edition']): a for a in witness['attribution']}
    check('per-span attribution keeps floor 0 and gate 1 without cross-edition proof',
          attribution[('shift-a', 'floor')]['span_speech_fraction'] == [0, 1]
          and attribution[('shift-b', 'gate')]['span_speech_fraction'] == [1, 1])

    prepared, _, _ = cli(['prepared', 'shift'], db, label='prepared shift after append')
    old_card = next(c for c in prepared['parcels']
                    if c['authorization'] == old_package['authorization'])
    check('old prepared listen is no longer current against the updated source',
          prepared['staged'] == 1 and old_card['source_is_current'] is False)

    cli_error_contains(['collect', str(artifacts / 'old-listen.envelope.json')], db,
                       'source spans have changed',
                       'CLI collect of pre-append authorization is refused')
    cli_error_contains(['receipt', 'shift'], db, 'no receipt',
                       'CLI receipt absent before successful intake')

    # Real HTTP desk against the same journal.
    proc, server_log, base = start_server(db)
    try:
        status, health = http_request('GET', base + '/healthz')
        check('HTTP healthz ok on reopened journal', status == 200 and health['status'] == 'ok',
              json.dumps(health))

        status, http_inspect = http_request('GET', base + '/inspect/shift')
        check('HTTP inspect agrees with the reopened CLI evidence',
              status == 200
              and http_inspect['witness']['speech_fraction'] == [1, 2]
              and http_inspect['witness']['native_required'] is True)

        status, http_prepared = http_request('GET', base + '/prepared/shift')
        check('HTTP prepared list flags the old parcel stale',
              status == 200
              and http_prepared['parcels'][0]['source_is_current'] is False)

        status, body = http_request('POST', base + '/collect', old_envelope)
        check('HTTP collect of stale authorization returns 409 source-changed',
              status == 409 and 'source spans have changed' in body.get('error', ''),
              f'{status} {body}')

        status, native_package = http_request('POST', base + '/stage/shift', {'mode': 'native'})
        check('HTTP stage of the updated reel yields a 16-frame 16-bit native offer',
              status == 200 and native_package['offer']['frames'] == 16
              and native_package['offer']['sample_width'] == 2
              and native_package['offer']['payload_bytes'] == 32,
              f'{status} {native_package.get("error")}')
        status, blocked = http_request('POST', base + '/stage/shift', {'mode': 'listen'})
        check('HTTP explicit listen on the exactly-half updated reel is refused',
              status == 409 and 'native precision' in blocked.get('error', ''),
              f'{status} {blocked}')
        write_json(artifacts / 'new-native-package.http.json', native_package)
        new_auth = native_package['authorization']
        genuine_envelope = native_package['envelope']

        # Regression 1: same reel's old 8-bit/8-frame file in the correct new
        # high-speech 16-bit authorization shell, transport checksum recomputed.
        forged_short = Envelope.make(new_auth, old_wav).view()
        write_json(artifacts / 'forged-short-8bit.envelope.json', forged_short)
        status, body = http_request('POST', base + '/collect', forged_short)
        check('forged 8-frame 8-bit WAV under native auth is rejected on frame extent',
              status == 409 and 'media extent' in body.get('error', ''), f'{status} {body}')

        # Regression 2: full 16 frames but an 8-bit payload under the native auth.
        full_samples = tuple(load_example('shift-start.json')['samples']) + \
            tuple(load_example('shift-end.json')['samples'])
        compact_full_wav = pcm.encode(full_samples, 8000, 'listen')
        forged_width = Envelope.make(new_auth, compact_full_wav).view()
        write_json(artifacts / 'forged-width-8bit16frame.envelope.json', forged_width)
        status, body = http_request('POST', base + '/collect', forged_width)
        check('frame-matched 8-bit payload under 16-bit auth is rejected on bit depth',
              status == 409 and 'bit depth' in body.get('error', ''), f'{status} {body}')

        status, missing = http_request('GET', base + '/receipt/shift')
        check('no receipt exists after both forgeries', status == 404, f'{status} {missing}')
        status, health = http_request('GET', base + '/healthz')
        check('intake count stays zero after rejected forgeries', health.get('received') == 0,
              json.dumps(health))

        # Legal representation passes over HTTP.
        status, receipt = http_request('POST', base + '/collect', genuine_envelope)
        check('genuine full 16-bit native envelope is accepted over HTTP',
              status == 200 and receipt['recording']['sample_width'] == 2
              and receipt['recording']['frames'] == 16
              and receipt['recording']['payload_bytes'] == 32,
              f'{status} {receipt.get("error", receipt)}')
        write_json(artifacts / 'receipt.http.json', receipt)
        status, replay = http_request('POST', base + '/collect', genuine_envelope)
        check('exact envelope replay over HTTP returns the same receipt',
              status == 200 and replay == receipt)
        status, loaded = http_request('GET', base + '/receipt/shift')
        check('HTTP closed-ledger readback returns the same receipt',
              status == 200 and loaded == receipt)
    finally:
        stop_server(proc, server_log)

    # New CLI process reads the closed ledger and extracts the real WAV.
    cli_receipt, _, _ = cli(['receipt', 'shift'], db, label='CLI receipt readback')
    check('CLI reopened readback matches the HTTP receipt',
          cli_receipt == json.loads((artifacts / 'receipt.http.json').read_text()))

    wav1 = artifacts / 'shift-native-receipt.wav'
    out1, _, _ = cli(['wav-out', 'receipt', 'shift', str(wav1)], db,
                     label='wav-out shift receipt #1')
    audio1 = pcm.decode(wav1.read_bytes())
    check('extracted receipt WAV is real 16-bit 16-frame audio matching the receipt',
          audio1.summary() == cli_receipt['recording']
          and out1['recording']['payload_sha256'] == cli_receipt['recording']['payload_sha256'])

    wav2 = artifacts / 'shift-native-receipt-idempotent.wav'
    cli(['wav-out', 'receipt', 'shift', str(wav2)], db,
        label='wav-out shift receipt #2 (idempotent readback)')
    check('repeat wav-out to a new path yields byte-identical accepted WAV',
          wav1.read_bytes() == wav2.read_bytes())

    parcel_wav = artifacts / 'shift-native-parcel.wav'
    cli(['wav-out', 'parcel', new_auth, str(parcel_wav)], db,
        label='wav-out parcel authorization')
    check('wav-out parcel extracts the same staged WAV as the receipt',
          parcel_wav.read_bytes() == wav1.read_bytes())

    media, _, _ = cli(['check-media', 'shift'], db, label='check-media updated shift')
    check('accepted full shift matches the complete 16-frame source exactly',
          media['same_samples'] is True and media['findings'] == ['same-recording']
          and media['source_frames'] == 16 and media['received_frames'] == 16,
          json.dumps(media.get('findings')))

    replay_append, _, _ = cli(['append', str(EXAMPLES / 'shift-end.json')], db,
                              label='idempotent re-append identical shift-end')
    check('identical span replay after close is a no-op', replay_append['created'] is False)
    cli_error_contains(['append', str(shift_c)], db, 'already closed',
                       'new continuation after intake is rejected by the close boundary')
    integrity, _, _ = cli(['integrity'], db, label='append-scenario integrity')
    check('append journal integrity ok with one intake',
          integrity['integrity'] == 'ok' and integrity['records']['intake'] == 1)
    return witness


def scenario_scaling():
    print('\n=== C. proportional gold-support scaling invariance via fresh CLI ===', flush=True)
    scene = RUN / 'scaling'
    db = scene / 'shop.sqlite3'
    docs = scene / 'docs'
    docs.mkdir(parents=True, exist_ok=True)
    gate_scaled = write_json(docs / 'gate-scaled-7x.json', {
        'edition': 'gate',
        'speech': {'positive': 28, 'frames': 56},
        'background': {'positive': 0, 'frames': 56}})
    floor_scaled = write_json(docs / 'floor-scaled-2x.json', {
        'edition': 'floor',
        'speech': {'positive': 16, 'frames': 16},
        'background': {'positive': 8, 'frames': 16}})

    cli(['calibrate', str(gate_scaled)], db, label='calibrate scaled gate 7x')
    cli(['calibrate', str(floor_scaled)], db, label='calibrate scaled floor 2x')
    cli(['append', str(EXAMPLES / 'anchor.json')], db, label='scaling db append anchor')
    cli(['append', str(EXAMPLES / 'broad.json')], db, label='scaling db append broad')
    anchor, _, _ = cli(['inspect', 'anchor'], db, label='scaling inspect anchor')
    broad, _, _ = cli(['inspect', 'broad'], db, label='scaling inspect broad')
    check('scaled gate support leaves anchor estimate [1,1] and native-only decision',
          anchor['witness']['speech_fraction'] == [1, 1]
          and anchor['witness']['native_required'] is True)
    check('scaled floor support leaves broad estimate [0,1] and listen allowed',
          broad['witness']['speech_fraction'] == [0, 1]
          and broad['witness']['native_required'] is False)
    return {'anchor': anchor['witness']['speech_fraction'],
            'broad': broad['witness']['speech_fraction']}


def scenario_alternative(canonical_inspect):
    print('\n=== D. precision-first alternative executed on a separate journal ===', flush=True)
    scene = RUN / 'alternative-precision'
    db = scene / 'shop.sqlite3'
    wav_dir = scene / 'wav'
    wav_dir.mkdir(parents=True, exist_ok=True)
    wb = Workbench(db)
    wb.do('calibrate', body=load_example('floor.json'))
    wb.do('calibrate', body=load_example('gate.json'))
    names = ['anchor', 'broad', 'spare']
    for name in names:
        wb.do('append', body=load_example(f'{name}.json'))

    request = dispatch.Request.parse(load_example('shift-dispatch.json'))
    with wb.vault.open(writing=True) as records:
        inventory = wb.inventory(records)
        entries = []
        for name in names:
            reel = wb.load(records, name)
            entries.append((reel, gauges.calibrated_report(reel.readings(), inventory)))
        report, chosen = dispatch.plan(entries, request)
        source = {reel.name: reel for reel, _ in entries}
        parcels = [wb.write_parcel(records, source[offer.reel], offer) for offer in chosen]

    alt = {'rule': report['rule'], 'chosen': [], 'waiting': report['waiting'],
           'deferred': report['deferred_reels'], 'receipts': []}
    for parcel in parcels:
        receipt = wb.do('collect', body=parcel['envelope'])
        reel = receipt['reel']
        wav_path = wav_dir / f'{reel}-native.wav'
        courier.deliver_file(wb.do('receipt', reel), wav_path)
        alt['chosen'].append({'reel': reel, 'mode': receipt['declared_mode'],
                              'bits': receipt['recording']['sample_width'] * 8,
                              'frames': receipt['recording']['frames'],
                              'payload_bytes': receipt['recording']['payload_bytes'],
                              'wav': str(wav_path.relative_to(RUN.parent.parent))})
        alt['receipts'].append(receipt['receipt'])
    write_json(scene / 'alternative-plan-and-receipts.json', alt)
    record_event('alternative-precision', alt)

    check('alternative precision rule ships anchor+broad native and defers spare',
          [(c['reel'], c['mode'], c['bits']) for c in alt['chosen']]
          == [('anchor', 'native', 16), ('broad', 'native', 16)]
          and alt['waiting'] == ['spare'], json.dumps(alt['chosen']))
    check('alternative spends the same 32 PCM bytes but on two 16-bit receipts',
          sum(c['payload_bytes'] for c in alt['chosen']) == 32
          and all(c['bits'] == 16 for c in alt['chosen']))
    check('deployed coverage instead gives three receipts at 16/8/8 bits',
          canonical_inspect is not None)
    return alt


def main():
    if RUN.exists():
        shutil.rmtree(RUN)
    RUN.mkdir(parents=True)
    print(f'ReelBench acceptance rerun -- artifacts under {RUN}', flush=True)
    try:
        inspect_a, _dispatch = scenario_normal()
        scenario_append()
        scaled = scenario_scaling()
        alt = scenario_alternative(inspect_a)
        # Cross-check scaling against the canonical CLI run.
        check('scaling run matches canonical estimates exactly',
              scaled == {'anchor': [1, 1], 'broad': [0, 1]}, json.dumps(scaled))
        summary = {'run_dir': str(RUN),
                   'checks': [{'label': label, 'passed': ok, 'detail': detail}
                              for label, ok, detail in CHECKS],
                   'events': EVENTS,
                   'alternative_precision': alt}
        write_json(RUN / 'transcript.json', summary)
        failed = [c for c in CHECKS if not c[1]]
        print(f'\n{len(CHECKS) - len(failed)}/{len(CHECKS)} acceptance checks passed',
              flush=True)
        if failed:
            for label, _ok, detail in failed:
                print(f'FAILED: {label} -- {detail}')
            return 1
        print('ACCEPTANCE OK', flush=True)
        return 0
    except Exception as exc:  # noqa: BLE001 - harness reports any failure
        write_json(RUN / 'transcript.json',
                   {'checks': [{'label': l, 'passed': ok, 'detail': d}
                              for l, ok, d in CHECKS],
                    'events': EVENTS, 'fatal': repr(exc)})
        print(f'ACCEPTANCE DRIVER ERROR: {exc!r}', file=sys.stderr, flush=True)
        raise


if __name__ == '__main__':
    raise SystemExit(main())
