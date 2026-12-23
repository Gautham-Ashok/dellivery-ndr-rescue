"""Only the allowlisted scenario is passed to the system under test."""
import json
from dataclasses import dataclass
from pathlib import Path

from scripts.analyze_pilot import LABELS, LANGUAGES, required_text


@dataclass(frozen=True, repr=False)
class Scenario:
    reason: str
    language: str
    brand: str
    city: str
    turns: tuple[str, ...]


@dataclass(repr=False)
class Record:
    scenario: Scenario | None
    gold: object
    error: str | None = None


def load(path: Path):
    seen = set()
    with path.open("rb") as lines:
        for line in lines:
            try:
                row = json.loads(line)
                identifier = required_text(row, "conversation_id")
                duplicate = identifier in seen
                seen.add(identifier)
                turns = row["customer_turns"]
                if not isinstance(turns, list) or not all(isinstance(t, str) and t.strip() for t in turns):
                    raise ValueError
                scenario = Scenario(required_text(row, "reason_code"), required_text(row, "language"),
                                    required_text(row, "brand"), required_text(row, "city"), tuple(turns))
                if scenario.language not in LANGUAGES or scenario.reason not in LABELS["Failure reason"]:
                    raise ValueError
                yield Record(scenario, row.get("gold"), "duplicate_id" if duplicate else None)
            except (KeyError, TypeError, ValueError):
                yield Record(None, None, "invalid_input")
