# ReelBench

A local desk for speech probe reports, recorded source spans, PCM staging and listener intake. Uses Python 3.11 and SQLite from the standard library.

## Local Python 3.11

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m reelbench demo
PYTHONPATH=src python3 -m reelbench bench --frames 4000
PYTHONPATH=src python3 -m reelbench fuzz --rounds 100 --seed 11
```

## Calibrated probe chain and acceptance rerun

The delivery witness deconvolves each span's observed positive rate with that
edition's independent `speech`/`background` gold-standard rates
(`p/n = q*s + (1-q)*b`), sums the inferred speech frames inside the original
span attribution, and gates bit depth on the exact whole-reel estimate
(`< 1/2` allows 8-bit `listen`; `>= 1/2` or insufficient evidence requires
16-bit `native`). The same 4/8 probe reading calibrates to all-speech for
`gate` (`examples/gate.json` + `examples/anchor.json`) and all-background for
`floor` (`examples/floor.json` + `examples/broad.json`).

One command runs the full unittest suite (including `tests/test_calibration.py`
and `tests/test_shift_chain.py`) and the real-CLI-plus-real-HTTP acceptance
driver for the `examples/shift-dispatch.json` shipment, the two collect
regressions, support-scaling invariance and the `shift-start` → `shift-end`
append:

```sh
bash scripts/run_acceptance.sh          # log: task-runs/run.log
PYTHONPATH=src python3 scripts/acceptance.py
```

Artifacts, transcripts and extracted WAVs land under `task-runs/acceptance/`
(git-ignored). The deployed shift rule is `coverage-first-cheapest`;
`docs/ACCEPTANCE.md` records the commands, checks and the precision-first
counterfactual (which changes which receipts and bit depths the same budget
produces).

Run the desk against a new journal from the repository root.

```sh
export PYTHONPATH=src
export REELBENCH_DB=./reelbench.sqlite3
python3 -m reelbench calibrate examples/gate.json
python3 -m reelbench append examples/anchor.json
python3 -m reelbench inspect anchor
python3 -m reelbench stage anchor examples/native.json > parcel.json
python3 -c 'import json; print(json.dumps(json.load(open("parcel.json"))["envelope"]))' > envelope.json
python3 -m reelbench collect envelope.json
python3 -m reelbench wav-out receipt anchor listened.wav
```

`serve` starts the same desk on `127.0.0.1:23101`. Use `--port 0` to bind an available temporary port. `GET /healthz` reports journal status and `GET /routes` describes the supported operations. See `docs/SPEC.md` for document shapes and receipt lifetime.

## Optional container

```sh
docker compose up --build
```

The single service uses a local `reelbench-state` volume for the journal.
