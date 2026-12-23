"""Run from the repository root with python -m evals.runner."""
import argparse
import hashlib
import logging
import subprocess
import sys
from time import perf_counter

from backend.app.core.config import ROOT, Settings
from scripts.analyze_pilot import data_dir
from .dataset import load
from .fixtures import REFERENCE, service_areas
from .metrics import Usage, aggregate
from .replay import replay
from .scoring import failed_case, score

# Published profile is checked after replay, never used to drive the mock.
PROFILE = {
    "by_language": {"en": 94, "hi": 69, "ta": 49, "hinglish": 88},
    "by_action": {"reattempt": 97, "address_update": 55, "prepaid": 31, "rto": 26,
                  "opt_out": 15, "no_reply": 21, "close_politely": 20, "redirect": 18, "no_promise": 17},
    "by_reason": {"CUSTOMER_NOT_REACHABLE": 101, "ADDRESS_ISSUE": 70,
                  "FUTURE_DELIVERY_REQUESTED": 47, "CUSTOMER_REFUSED": 45, "COD_NOT_READY": 37},
}


def evaluate(records, areas):
    results, durations = [], []
    for record in records:
        scenario = record.scenario
        error = record.error
        if scenario is not None:
            start = perf_counter()
            try:
                trace = replay(scenario, areas)
            except Exception:
                error = "replay_error"
            else:
                durations.append((perf_counter()-start)*1000)
                if not error:
                    try:
                        results.append(score(scenario, trace, record.gold))
                        continue
                    except (ValueError, TypeError, KeyError, OverflowError):
                        error = "invalid_gold_or_evidence"
                    except Exception:
                        error = "scoring_error"
        results.append(failed_case(record, error))
    return aggregate(results, durations, Usage())


def benchmark(folder):
    samples = folder / "sample_conversations.jsonl"
    areas = service_areas(folder / "ndr_events.jsonl")
    report = evaluate(load(samples), areas)
    report["profile_checks"] = {key: {k: v["total"] for k, v in report[key].items()} == counts
                                for key, counts in PROFILE.items()}
    report["profile_checks"]["count"] = report["overall"]["total"] == 300
    report["profile_checks"]["valid_unique_records"] = report["error_count"] == 0
    version = subprocess.run(["git", "rev-parse", "HEAD:backend/app"], cwd=ROOT,
                             capture_output=True, text=True)
    report["configuration"] = dict(
        application_version=Settings.model_fields["app_version"].default,
        application_git_tree=version.stdout.strip() if not version.returncode else None,
        dataset_sha256=hashlib.sha256(samples.read_bytes()).hexdigest(),
        reference_ist=REFERENCE.isoformat(), reminder_minutes=30, handoff_minutes=60,
        serviceability="two-digit prefixes observed in independent NDR feed",
        prefix_count=len(areas), engine="deterministic", persistence="in-memory SQLite per conversation",
        transport="HTTPX MockTransport", external_models=False)
    return report


def main():
    from .report import write
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="deterministic_v2", help="New report name (baseline is reserved)")
    name = parser.parse_args().name
    if not name.isidentifier() or not name.isascii() or name.lower() == "baseline":
        parser.error("Use a simple ASCII identifier other than baseline.")
    logging.disable(logging.CRITICAL)
    report = benchmark(data_dir())
    # HEAD alone does not identify an uncommitted engine.
    digest = hashlib.sha256()
    for path in sorted((ROOT / "backend/app").rglob("*.py")):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    report["configuration"]["source_sha256"] = digest.hexdigest()
    write(report, name=name)
    print("Overall:", report["overall"])
    print("Validation:", report["profile_checks"], "Errors:", report["errors"])
    return 0 if all(report["profile_checks"].values()) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print("Evaluation unavailable. Check local pilot files, configuration and output access.")
        sys.exit(2)
