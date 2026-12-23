"""Only aggregate, categorical data leaves the evaluator."""
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from math import ceil
from statistics import median

from .scoring import ACTIONS, RESCUES


@dataclass
class Usage:
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def record(self, inputs, outputs):
        if min(inputs, outputs) < 0:
            raise ValueError
        self.requests += 1
        self.input_tokens += inputs
        self.output_tokens += outputs

    def cost(self, rescues, input_usd_per_million=None, output_usd_per_million=None, usd_inr=None):
        usd = Decimal(0)
        if self.input_tokens or self.output_tokens:
            if input_usd_per_million is None or output_usd_per_million is None:
                raise ValueError("Model prices required")
            usd = (self.input_tokens * Decimal(str(input_usd_per_million))
                   + self.output_tokens * Decimal(str(output_usd_per_million))) / 1_000_000
        inr = usd * Decimal(str(usd_inr)) if usd_inr is not None else (None if usd else Decimal(0))
        return dict(requests=self.requests, input_tokens=self.input_tokens, output_tokens=self.output_tokens,
                    usd=float(usd), inr=float(inr) if inr is not None else None, rescues=rescues,
                    usd_per_rescue=float(usd / rescues) if rescues else None,
                    inr_per_rescue=float(inr / rescues) if rescues and inr is not None else None)


def ratio(n, d):
    return n / d if d else None


def accuracy(rows):
    n = len(rows)
    correct = sum(r.actual == r.expected and not r.error for r in rows)
    strict = sum(r.strict for r in rows)
    return dict(total=n, correct=correct, incorrect=n-correct, strict_correct=strict,
                action_accuracy=ratio(correct, n), strict_accuracy=ratio(strict, n))


def groups(rows, field):
    return {key: accuracy([r for r in rows if getattr(r, field) == key])
            for key in sorted({getattr(r, field) for r in rows})}


def classes(rows):
    matrix = {}
    scores = {}
    columns = ACTIONS + ["unresolved", "error"]
    for label in sorted(set(ACTIONS) | {r.expected for r in rows}):
        counts = Counter(r.actual for r in rows if r.expected == label)
        matrix[label] = {col: counts[col] for col in columns}
        if label in ACTIONS:
            tp = counts[label]
            n = sum(counts.values())
            predicted = sum(r.actual == label for r in rows)
            scores[label] = dict(precision=ratio(tp, predicted), recall=ratio(tp, n),
                                 f1=ratio(2*tp, predicted+n), support=n)
    defined = [s["f1"] for s in scores.values() if s["f1"] is not None]
    return matrix, scores, ratio(sum(defined), len(defined))


def aggregate(rows, durations, usage):
    matrix, scores, macro = classes(rows)
    failures = Counter(f for r in rows for f in r.failures)
    errors = Counter(r.error for r in rows if r.error)
    silent = [r for r in rows if r.expected == "no_reply"]
    rescues = sum(r.strict and r.expected in RESCUES for r in rows)
    return dict(
        overall=accuracy(rows), completed=len(rows)-sum(errors.values()),
        unresolved=sum(r.actual == "unresolved" for r in rows),
        final_states=dict(Counter(r.final_state for r in rows)),
        extra_line_tokens=sum(r.extra_line_tokens for r in rows),
        rejection_required=sum(r.rejection_required for r in rows),
        rejection_observed=sum(r.rejection_observed for r in rows),
        unresolved_by_action=dict(Counter(r.expected for r in rows if r.actual == "unresolved")),
        literal_notes_correct=sum(r.notes_match for r in rows),
        language_changes=sum(r.language_changed for r in rows),
        by_language=groups(rows, "language"), by_reason=groups(rows, "reason"),
        by_action=groups(rows, "expected"), confusion=matrix, classes=scores, macro_f1=macro,
        incorrect_modifications=sum(r.modifications for r in rows),
        duplicates=sum(r.duplicates for r in rows), promises=sum(r.promises for r in rows),
        stop_violations=sum(r.stop_violation for r in rows),
        attempts=sum(r.attempts for r in rows), commits=sum(r.commits for r in rows),
        operations=sum(r.operations for r in rows),
        no_reply_success=ratio(sum(r.strict for r in silent), len(silent)),
        errors=dict(errors), error_count=sum(errors.values()), failures=dict(failures.most_common()),
        cost=usage.cost(rescues),
        variable_timing_ms=dict(samples=len(durations),
            median=round(median(durations), 3) if durations else None,
            p95=round(sorted(durations)[ceil(0.95*len(durations))-1], 3) if durations else None))
