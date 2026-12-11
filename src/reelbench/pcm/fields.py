"""Validation vocabulary used at the workstation boundary."""
import re


WORK_KEY = re.compile(r'[a-z][a-z0-9_-]{0,47}\Z')


class Invalid(ValueError):
    """A workstation input failed validation."""


class Conflict(ValueError):
    """A change conflicts with an existing physical record."""


class Absent(LookupError):
    """No corresponding workstation record exists."""


def obj(value, fields, kind):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise Invalid(f'{kind} requires {", ".join(fields)}')
    return value


def key(value, label):
    if not isinstance(value, str) or not WORK_KEY.fullmatch(value):
        raise Invalid(f'{label} must be a lowercase work key')
    return value


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise Invalid(f'{label} must be an integer between {low} and {high}')
    return value


def sequence(value, low, high, label):
    if not isinstance(value, list) or not low <= len(value) <= high:
        raise Invalid(f'{label} must be an array of {low} to {high} values')
    return value


def choice(value, candidates, label):
    if not isinstance(value, str) or value not in candidates:
        raise Invalid(f'{label} must be one of {", ".join(candidates)}')
    return value
