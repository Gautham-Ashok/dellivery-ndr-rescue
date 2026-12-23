"""Offline challenge. Compare independently defined expectations after replay."""
from collections import Counter
from hashlib import sha256
from pathlib import Path

from .challenge_cases import REASONS, TURNS
from .dataset import Scenario
from .replay import replay

EXPECTED = ("morning", "evening", "afternoon", "clarify", "date", "dispute",
            "prepaid", "COD_NOT_READY", "human", "clarify", "opt_out", "policy",
            "collect", "redirect", "rto")


def matched(trace, expected):
    step = trace.steps[-1]
    if expected in ("morning", "afternoon", "evening"):
        day = "2026-01-07" if expected == "evening" else "2026-01-06"
        return (trace.outcome == "reattempt" and len(trace.writes) == 1
                and trace.remote["next_attempt"] == {"date": day, "slot": expected})
    if expected in ("prepaid", "rto", "opt_out"):
        return (trace.outcome == expected and len(trace.writes) == 1
                and (expected != "opt_out" or (trace.suppressed and not step.replies)))
    if trace.attempts or step.state == "awaiting_confirmation":
        return False
    if expected == "human":
        return step.owner == "human"
    if expected == "clarify":
        return bool(set(step.replies) & {"date", "slot", "help", "dispute"})
    if expected == "collect":
        return bool(set(step.replies) & {"line1", "landmark", "city", "pincode"})
    return expected in step.replies


def main():
    print("Input SHA256", sha256(Path(__file__).with_name("challenge_cases.py").read_bytes().replace(
        b"\\r\\n", b"\\n")).hexdigest())
    counts = Counter()
    for lang, cases in TURNS.items():
        for reason, turns, expected in zip(REASONS, cases, EXPECTED, strict=True):
            scenario = Scenario(reason, lang, "Demo", "Example", turns)
            counts[lang] += int(matched(replay(scenario, {"12"}), expected))
    print("Deterministic matches out of 15 each", dict(counts), "Total", sum(counts.values()), "/ 60")


if __name__ == "__main__":
    main()
