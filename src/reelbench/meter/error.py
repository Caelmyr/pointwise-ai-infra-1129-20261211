"""Describe PCM differences of the copy actually held by a listener."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass
class Differences:
    frames: int = 0
    changed: int = 0
    added_power: int = 0
    signed_error: int = 0
    relative_power: int = 0
    largest: int = 0

    def update(self, expected, observed):
        delta = observed - expected
        self.frames += 1
        self.changed += delta != 0
        self.largest = max(self.largest, abs(delta))
        self.added_power += delta * delta
        self.relative_power += expected * expected
        self.signed_error += delta

    @property
    def bias(self):
        return Fraction(self.signed_error, self.frames) if self.frames else None

    @property
    def error_power(self):
        return Fraction(self.added_power, self.frames) if self.frames else None

    @property
    def energy_ratio(self):
        return Fraction(self.added_power, self.relative_power) if self.relative_power else None

    def view(self):
        return {
            'compared_frames': self.frames,
            'changed_frames': self.changed,
            'max_abs_error': self.largest if self.frames else None,
            'signed_bias': fraction(self.bias),
            'mean_square_error': fraction(self.error_power),
            'error_to_source_energy': fraction(self.energy_ratio),
        }


def fraction(value):
    return [value.numerator, value.denominator] if value is not None else None


def compare(expected, received):
    tally = Differences()
    for value, sample in zip(expected, received):
        tally.update(value, sample)
    return tally


def quantization_check(source, played, width):
    """Check the listening representation independently of its envelope label."""
    first = None
    failures = 0
    largest_run = 0
    run = 0
    for index, (sample, received) in enumerate(zip(source, played)):
        expected = sample if width == 2 else (sample >> 8) << 8
        if expected == received:
            run = 0
            continue
        if first is None:
            first = index
        failures += 1
        run += 1
        largest_run = max(largest_run, run)
    return {
        'format_bits': width * 8,
        'deviations_from_encode': failures,
        'first_deviation': first,
        'largest_deviation_run': largest_run,
    }
