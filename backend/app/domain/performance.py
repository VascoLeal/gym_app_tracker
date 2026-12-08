"""What an athlete logged for one set, checked before it's saved.

Like set_problem for planned sets, this catches typing slips rather than
encoding any training rule: "85" typed for an RPE of 8.5 would otherwise read
to the progression engine as far too hard, and cut next week's weight.
"""

from app.domain.mesocycle import MAX_REPS, MAX_WEIGHT

# RPE as the app uses it: 1 to 10, where 10 is a set with no reps left in
# reserve. Halves are fine.
MIN_RPE = 1
MAX_RPE = 10


def logged_set_problem(
    weight: float | None, reps: float | None, rpe: float | None
) -> str | None:
    """What's wrong with one logged set, in words for the athlete, or None if
    nothing is. Any value may be missing: a bodyweight set has no weight and
    a warm-up no RPE. Reps can be 0 for a failed attempt, or a fraction for a
    partial rep."""
    if weight is not None and not 0 <= weight <= MAX_WEIGHT:
        return f"A weight must be between 0 and {MAX_WEIGHT} kg."
    if reps is not None and not 0 <= reps <= MAX_REPS:
        return f"Reps must be between 0 and {MAX_REPS}."
    if rpe is not None and not MIN_RPE <= rpe <= MAX_RPE:
        return f"RPE goes from {MIN_RPE} to {MAX_RPE}."
    return None
