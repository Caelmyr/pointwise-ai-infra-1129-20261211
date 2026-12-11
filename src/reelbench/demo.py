"""Synthetic counter and WAV workloads for inspecting an offline install."""
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from reelbench.gateway.work import Workbench
from reelbench.pcm import api as pcm
from reelbench.reels import api as reels


FIXTURE = [103, -498, 723, -1023, 2043, -7842, 5001, -1911]


def span(name, detector='gate', positive=4, start=0, key=None, samples=None):
    return {
        'name': key or f'{name}-a',
        'reel': name,
        'start': start,
        'rate': 8000,
        'detector': detector,
        'positive': positive,
        'samples': list(FIXTURE if samples is None else samples),
    }


def demo():
    with TemporaryDirectory() as folder:
        bench = Workbench(Path(folder) / 'shop.sqlite3')
        bench.do('calibrate', body={
            'edition': 'gate',
            'speech': {'positive': 4, 'frames': 8},
            'background': {'positive': 0, 'frames': 8},
        })
        bench.do('append', body=span('interview'))
        dispatch = bench.do('dispatch', body={'reels': ['interview'], 'payload_budget': 16})
        receipt = bench.do('collect', body=dispatch['parcels'][0]['envelope'])
        return {
            'reel': bench.do('inspect', 'interview'),
            'used_payload_bytes': dispatch['plan']['used_payload_bytes'],
            'receipt': receipt,
            'checkpoint': bench.do('healthz'),
        }


def bench(size):
    rng = Random(1625)
    samples = [rng.randint(-32768, 32767) for _ in range(size)]
    document = span('turn', samples=samples)
    durations = []
    tracemalloc.start()
    try:
        for _ in range(7):
            before = perf_counter()
            reel = reels.Reel.parse('turn', [document])
            encoded = pcm.encode(reel.samples(), reel.rate, 'native')
            audio = pcm.decode(encoded)
            result = audio.summary()
            durations.append(perf_counter() - before)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {
        'frames': result['frames'],
        'frames_per_second': round(size * len(durations) / sum(durations), 2),
        'p95_ms': round(max(durations) * 1000, 4),
        'peak_bytes': peak,
    }


def fuzz(rounds, seed):
    rng = Random(seed)
    native_frames = 0
    for _ in range(rounds):
        shape = [rng.randint(-32768, 32767) for _ in range(rng.randint(1, 96))]
        partition = rng.randrange(1, len(shape)) if len(shape) > 1 else len(shape)
        docs = [span('story', key='story-start', samples=shape[:partition], positive=0)]
        if partition < len(shape):
            docs.append(span('story', key='story-end', samples=shape[partition:], positive=0, start=partition))
        rng.shuffle(docs)
        reel = reels.Reel.parse('story', docs)
        audio = pcm.decode(pcm.encode(reel.samples(), reel.rate, 'native'))
        if audio.samples() != tuple(shape):
            raise RuntimeError('split or sign conversion changed the recorded frames')
        native_frames += audio.frames
    return {'trials': rounds, 'seed': seed, 'native_frames': native_frames}
