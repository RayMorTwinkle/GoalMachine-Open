"""One tick produces one delivery. Only the latest stage of each occurrence survives."""
from dataclasses import dataclass

# When instants coincide, deadline wins over start, then escalating lead stages.
STAGES = ("planned", "due_soon", "due_imminent", "minus5", "at_time", "at_due")
STAGE_ORDER = {kind: index for index, kind in enumerate(STAGES)}


@dataclass
class Batch:
    items: list
    merged: list[tuple[int, int]]


def coalesce(rows) -> Batch:
    grouped = {}
    for row in sorted(rows, key=lambda r: (r["fire_at"], STAGE_ORDER.get(r["kind"], -1), r["id"])):
        grouped.setdefault(row["occurrence_id"], []).append(row)
    items, merged = [], []
    for stages in grouped.values():
        winner = stages[-1]
        items.append(winner)
        merged.extend((winner["id"], old["id"]) for old in stages[:-1])
    return Batch(items, merged)
