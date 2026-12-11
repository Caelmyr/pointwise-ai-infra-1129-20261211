# ReelBench

A local desk for speech probe reports, recorded source spans, PCM staging and listener intake. Uses Python 3.11 and SQLite from the standard library.

## Local Python 3.11

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m reelbench demo
PYTHONPATH=src python3 -m reelbench bench --frames 4000
PYTHONPATH=src python3 -m reelbench fuzz --rounds 100 --seed 11
```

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
