"""Stable document bytes for both entrances and the export ledger."""
from hashlib import sha256
import json
from pathlib import Path

from .fields import Invalid


MAX_DOCUMENT = 4 * 1024 * 1024


def unique_object(pairs):
    output = {}
    for key, value in pairs:
        if key in output:
            raise Invalid(f'JSON field {key} occurs twice')
        output[key] = value
    return output


def invalid_literal(name):
    raise Invalid(f'JSON does not support {name}')


def unpack(raw):
    if not raw or len(raw) > MAX_DOCUMENT:
        raise Invalid('document size is outside the contract')
    try:
        return json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid_literal)
    except Invalid:
        raise
    except (ValueError, RecursionError) as exc:
        raise Invalid('body is not valid JSON') from exc


def file_json(path):
    try:
        with Path(path).open('rb') as file:
            return unpack(file.read(MAX_DOCUMENT + 1))
    except OSError as exc:
        raise Invalid(f'cannot read {path}: {exc.strerror}') from exc


def canonical(doc):
    return json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def identity(doc):
    return sha256(canonical(doc).encode('ascii')).hexdigest()


def write_new_audio(path, contents):
    """Create an independently playable local file without replacing an older one."""
    destination = Path(path)
    if destination.suffix.lower() != '.wav':
        raise Invalid('local audio filename must end in .wav')
    try:
        with destination.open('xb') as handle:
            handle.write(contents)
    except FileExistsError as exc:
        raise Invalid(f'{destination} already exists') from exc
    return {'path': str(destination), 'file_bytes': len(contents)}
