"""
Run with: uv run python -m app.replan

Reruns the progression engine for every draft and active mesocycle in the
database DATABASE_URL points at, so every week the engine owns follows the
current rules and each athlete's gym weights. It runs on every deploy, after
the migrations and the seed (render.yaml): a migration that hands weeks to
the engine gets them their new numbers straight away, and a release that
changes the rules applies them everywhere. It also takes over any weeks the
previous version's engine wrote while this deploy was building. Safe to run
more than once: it writes only what changed, so a second run reports no
changes.
"""

from app.application.progression_service import replan_all
from app.infrastructure.database import SessionLocal

if __name__ == "__main__":
    db = SessionLocal()
    try:
        result = replan_all(db)
        print(
            f"Replan complete: {result.mesocycles} mesocycles checked, "
            f"{result.handed_over} weeks taken over from the previous engine, "
            f"{result.weeks_changed} exercise-weeks changed."
        )
    finally:
        db.close()
