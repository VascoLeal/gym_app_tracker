"""Rules that depend on a set's type, kept in one place so the progression
engine and the workout screen's data can't disagree about them."""

WARMUP_SET = "warmup_set"


def is_warmup(set_type_name: str) -> bool:
    """Warm-up sets are ramp-in work: the progression engine ignores them and
    they carry no target RPE, since effort on them isn't the point."""
    return set_type_name == WARMUP_SET
