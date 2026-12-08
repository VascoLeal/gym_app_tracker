"""Ladders of loadable weights (docs/progression-engine.md §4).

A ladder is the set of weights a gym actually has for one type of equipment.
Gyms differ, so each athlete describes their own, per equipment type, as one
or more tiers: "from X kg, every Y kg". The first tier's X is the lightest
weight, and each tier runs until the next one starts. Equipment an athlete
hasn't described uses DEFAULT_LADDERS, the step table the engine has used
since 2026-08.

The progression engine moves on a ladder in three ways. Each rounds down
first, so every weight the engine works out is one the gym has:

- hold: round_down(w), the heaviest weight on the ladder at or below w;
- increase: step_up(w), the lightest weight on the ladder above w;
- decrease: step_down(w), one rung below round_down(w).

None of them goes below the lightest weight. So 12.5 kg dumbbells lifted at
another gym, against a home ladder of 10, 12, 14, hold at 12, increase to 14
and decrease to 10. A weight already on the ladder isn't affected by the
rounding.

The arithmetic is exact (Decimal): a weight on the ladder must stay exactly
on it, which binary floats can't promise (0.35 × 3 is 1.0499999999999998 as
a float). Callers holding floats convert with Decimal(str(value)).

Pure functions on plain data, with no database or HTTP, so the rules are
unit tested on their own (docs/constitution.md §3).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal

MAX_TIERS = 4
MIN_STEP = Decimal("0.25")  # a design limit: finer jumps aren't worth planning around
MAX_WEIGHT = Decimal("1000")
_CENTS = Decimal("0.01")


class InvalidLadder(ValueError):
    """Tiers that don't describe a usable ladder. The messages are written for
    the athlete, since the gym weights screen shows them as they are."""


@dataclass(frozen=True)
class Tier:
    """From `start` kg, every `step` kg, until the next tier starts. The app
    calls `start` "from", which is a Python keyword."""

    start: Decimal
    step: Decimal


@dataclass(frozen=True)
class Ladder:
    """Validated on construction, so every Ladder in the program is usable."""

    tiers: tuple[Tier, ...]

    def __post_init__(self) -> None:
        _validate(self.tiers)

    @property
    def lightest(self) -> Decimal:
        return self.tiers[0].start

    def round_down(self, weight: Decimal) -> Decimal:
        """A hold: the heaviest weight on the ladder at or below `weight`, or
        the lightest weight if `weight` is below it."""
        if weight <= self.lightest:
            return self.lightest
        return self._last_rung_at_or_below(self._tier_index(weight), weight)

    def step_up(self, weight: Decimal) -> Decimal:
        """An increase: the lightest weight on the ladder above `weight`."""
        if weight < self.lightest:
            return self.lightest
        base = self.round_down(weight)
        index = self._tier_index(base)
        candidate = base + self.tiers[index].step
        end = self._tier_end(index)
        # Past the end of its tier, the next weight is where the next tier starts.
        return end if end is not None and candidate >= end else candidate

    def step_down(self, weight: Decimal) -> Decimal:
        """A decrease: one rung below round_down(weight), never below the
        lightest weight."""
        base = self.round_down(weight)
        if base == self.lightest:
            return base
        index = self._tier_index(base)
        if base == self.tiers[index].start:
            # The first weight of a tier: the one below is the previous tier's last.
            return self._last_rung_below(index - 1, base)
        return base - self.tiers[index].step

    def nearest(self, weight: Decimal) -> Decimal:
        """The closest weight on the ladder; a tie goes to the lighter one."""
        lower = self.round_down(weight)
        if lower >= weight:  # on the ladder, or below its lightest weight
            return lower
        upper = self.step_up(weight)
        return lower if weight - lower <= upper - weight else upper

    def half(self, weight: Decimal) -> Decimal:
        """Half of `weight`, on the ladder: a reduced-load week (§7)."""
        return self.nearest(weight / 2)

    def tier_sample(self, index: int, count: int = 3) -> list[Decimal | None]:
        """A tier's first `count` weights, for the gym weights screen. None
        marks weights left out, and a tier that stops before the next one
        ends with its last weight: [1, 2, 3, None, 9] for dumbbells every
        1 kg below 10 kg. The last tier never stops: [10, 12, 14, None]."""
        tier = self.tiers[index]
        end = self._tier_end(index)
        sample: list[Decimal | None] = []
        weight = tier.start
        while len(sample) < count and (end is None or weight < end):
            sample.append(weight)
            weight += tier.step
        if end is None:
            return [*sample, None]
        if weight >= end:  # every weight of the tier is already listed
            return sample
        last = self._last_rung_below(index, end)
        return [*sample, None, last] if last > weight else [*sample, last]

    def _tier_index(self, weight: Decimal) -> int:
        """The tier `weight` falls in. Only for weights at or above the lightest."""
        return max(i for i, tier in enumerate(self.tiers) if tier.start <= weight)

    def _tier_end(self, index: int) -> Decimal | None:
        """Where the next tier starts; None for the last tier, which never ends."""
        return self.tiers[index + 1].start if index + 1 < len(self.tiers) else None

    def _last_rung_at_or_below(self, index: int, limit: Decimal) -> Decimal:
        tier = self.tiers[index]
        rungs = ((limit - tier.start) / tier.step).to_integral_value(rounding=ROUND_FLOOR)
        return tier.start + rungs * tier.step

    def _last_rung_below(self, index: int, limit: Decimal) -> Decimal:
        rung = self._last_rung_at_or_below(index, limit)
        return rung - self.tiers[index].step if rung == limit else rung


def _validate(tiers: tuple[Tier, ...]) -> None:
    if not tiers:
        raise InvalidLadder("Add at least one tier.")
    if len(tiers) > MAX_TIERS:
        raise InvalidLadder(f"Use at most {MAX_TIERS} tiers.")
    for tier in tiers:
        for value in (tier.start, tier.step):
            if not value.is_finite():
                raise InvalidLadder("Weights and steps must be numbers.")
            if value <= 0:
                raise InvalidLadder("Weights and steps must be above zero.")
            if value > MAX_WEIGHT:
                raise InvalidLadder(f"Weights and steps must be {MAX_WEIGHT} kg or less.")
            if value != value.quantize(_CENTS):
                raise InvalidLadder("Use at most 2 decimal places, like 1.25.")
        if tier.step < MIN_STEP:
            raise InvalidLadder(f"Steps must be at least {MIN_STEP} kg.")
    for before, after in zip(tiers, tiers[1:]):
        if after.start <= before.start:
            raise InvalidLadder("Each tier must start above the one before it.")


def ladder(*tiers: tuple[str, str]) -> Ladder:
    """Shorthand for writing ladders: ladder(("1", "1"), ("10", "2.5"))."""
    return Ladder(tuple(Tier(Decimal(start), Decimal(step)) for start, step in tiers))


# The step table the engine used before ladders became a setting. Every 2.5 kg
# for the other equipment was never checked against a real gym (kettlebells,
# for one, come in 4 kg jumps), which is why athletes can now set their own.
DEFAULT_LADDERS: dict[str, Ladder] = {
    "Barbell": ladder(("5", "5")),
    "Machine": ladder(("5", "5")),
    "Cable Machine": ladder(("2.5", "2.5")),
    "Dumbbell": ladder(("1", "1"), ("10", "2.5")),
}
FALLBACK_LADDER = ladder(("2.5", "2.5"))


def default_ladder(equipment_name: str) -> Ladder:
    return DEFAULT_LADDERS.get(equipment_name, FALLBACK_LADDER)


def athlete_ladder(equipment_name: str, tiers: Sequence[Tier]) -> Ladder:
    """An athlete's ladder for one type of equipment: their own tiers, or the
    default when they haven't set any."""
    if not tiers:
        return default_ladder(equipment_name)
    return Ladder(tuple(sorted(tiers, key=lambda tier: tier.start)))
