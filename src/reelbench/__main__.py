"""Local entry point for registering, packing and listening to reels."""
import argparse
import json
import os
from pathlib import Path
import sys

from reelbench import demo
from reelbench.courier import api as courier
from reelbench.gateway import interface
from reelbench.gateway.http import Server
from reelbench.gateway.work import Workbench
from reelbench.pcm import api as pcm


def parser():
    root = argparse.ArgumentParser(prog='reelbench')
    root.add_argument('--db', default=Path(os.getenv('REELBENCH_DB', 'reelbench.sqlite3')), type=Path)
    actions = root.add_subparsers(dest='action', required=True)
    for route in interface.ROUTES.values():
        action = actions.add_parser(route.name)
        if route.path_key:
            action.add_argument('address')
        if route.body:
            action.add_argument('document', type=Path)
    actions.add_parser('demo')
    extract = actions.add_parser('wav-out')
    extract.add_argument('kind', choices=('parcel', 'receipt'))
    extract.add_argument('address')
    extract.add_argument('file', type=Path)
    bench = actions.add_parser('bench')
    bench.add_argument('--frames', default=4000, type=int)
    fuzz = actions.add_parser('fuzz')
    fuzz.add_argument('--rounds', default=100, type=int)
    fuzz.add_argument('--seed', default=11, type=int)
    service = actions.add_parser('serve')
    service.add_argument('--host', default='127.0.0.1')
    service.add_argument('--port', default=23101, type=int)
    return root


def run(options):
    if options.action == 'demo':
        return demo.demo()
    if options.action == 'wav-out':
        package = Workbench(options.db).do(options.kind, options.address)
        return courier.deliver_file(package, options.file)
    if options.action == 'bench':
        return demo.bench(pcm.integer(options.frames, 4, pcm.MAX_FRAMES, 'frames'))
    if options.action == 'fuzz':
        return demo.fuzz(pcm.integer(options.rounds, 1, 10000, 'rounds'), options.seed)
    route = interface.ROUTES[options.action]
    return interface.execute(
        Workbench(options.db), route, getattr(options, 'address', None),
        pcm.file_json(options.document) if route.body else None,
    )


def main():
    options = parser().parse_args()
    try:
        if options.action == 'serve':
            with Server((options.host, options.port), options.db) as server:
                print(json.dumps({'port': server.server_port}), flush=True)
                server.serve_forever()
        else:
            print(json.dumps(run(options), sort_keys=True, indent=2))
    except (ValueError, LookupError, OSError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
