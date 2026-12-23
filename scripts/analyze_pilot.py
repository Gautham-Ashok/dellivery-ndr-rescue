"""Build the aggregate pilot report without displaying input records."""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs" / "pilot_analysis.md"

# Only reviewed category names may reach Markdown, even for an unexpected input file.
LANGUAGES = {"en", "hi", "ta", "hinglish"}
LABELS = {
    "Failure reason": {
        "CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED",
        "CUSTOMER_REFUSED", "COD_NOT_READY",
    },
    "Preferred language": LANGUAGES | {"Missing"},
    "Brand": {
        "The Souled Store", "Bombay Shaving Co", "boAt", "Lenskart Lite",
        "Sugar Cosmetics", "Snitch", "Wakefit", "Bewakoof", "Plum", "Mamaearth",
    },
    "Payment mode": {"COD", "PREPAID"},
    "Conversation language": LANGUAGES,
    "Gold action": {
        "reattempt", "address_update", "prepaid", "rto", "no_reply",
        "close_politely", "redirect", "no_promise", "opt_out",
    },
}


def data_dir(override=None):
    if override is not None:
        return override
    value = os.getenv("PILOT_DATA_DIR")
    config = ROOT / ".env"
    if not value and config.is_file():
        with config.open(encoding="utf-8-sig") as lines:
            for line in lines:
                key, _, setting = line.partition("=")
                if key.strip() == "PILOT_DATA_DIR":
                    value = setting.strip().strip("\"'")
                    break
    if not value:
        raise ValueError("Set PILOT_DATA_DIR or pass --data-dir.")
    return Path(value)


def required_text(record, key):
    value = record[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError
    return value.strip()


def records(path, extract):
    # Stop on bad input so a partial total cannot be mistaken for a complete report.
    with path.open("rb") as lines:
        for number, line in enumerate(lines, 1):
            try:
                record = json.loads(line.decode("utf-8-sig"))
                yield extract(record)
            except (ValueError, TypeError, KeyError, RecursionError):
                raise ValueError(f"{path.name}, line {number}: malformed record.") from None


def event_fields(record):
    customer = record["customer"]
    attempt = record["attempt_no"]
    if not isinstance(customer, dict) or type(attempt) is not int or attempt < 1:
        raise ValueError
    # Keep unexpectedly long numbers (such as misplaced phone numbers) out of output.
    if attempt >= 100:
        attempt = "100+"
    language = customer.get("preferred_language")
    if language is not None and not isinstance(language, str):
        raise ValueError
    categories = {
        "Failure reason": required_text(record, "reason_code"),
        "Preferred language": (language or "").strip() or "Missing",
        "Brand": required_text(record, "brand"),
        "Payment mode": required_text(record, "payment_mode"),
        "Attempt number": attempt,
    }
    return required_text(record, "awb"), required_text(record, "ndr_id"), categories


def conversation_fields(record):
    turns = record["customer_turns"]
    if not isinstance(turns, list) or not all(isinstance(t, str) for t in turns):
        raise ValueError
    return not turns, {
        "Conversation language": required_text(record, "language"),
        "Gold action": required_text(record["gold"], "action"),
    }


def count_categories(tables, categories):
    for title, value in categories.items():
        if title in LABELS and value not in LABELS[title]:
            value = "Other (unreviewed)"
        tables[title][value] += 1


def analyze(folder):
    events = {key: Counter() for key in (
        "Failure reason", "Preferred language", "Brand", "Payment mode", "Attempt number"
    )}
    samples = {"Conversation language": Counter(), "Gold action": Counter()}
    awbs, ids = Counter(), Counter()
    total = conversations = silent = 0
    for awb, ndr_id, categories in records(folder / "ndr_events.jsonl", event_fields):
        total += 1
        awbs[awb] += 1
        ids[ndr_id] += 1
        count_categories(events, categories)

    path = folder / "sample_conversations.jsonl"
    for no_reply, categories in records(path, conversation_fields):
        conversations += 1
        silent += int(no_reply)
        count_categories(samples, categories)

    summary = {
        "NDR events": total,
        "Unique AWBs": len(awbs),
        "Unique NDR IDs": len(ids),
        "Repeated AWBs": sum(n > 1 for n in awbs.values()),
        "Repeated NDR IDs": sum(n > 1 for n in ids.values()),
        "Extra AWB occurrences": total - len(awbs),
        "Extra NDR ID occurrences": total - len(ids),
        "Missing preferred language": events["Preferred language"]["Missing"],
        "Sample conversations": conversations,
        "No reply (empty customer turns)": silent,
    }
    return summary, events, samples


def percentage(count, total):
    return f"{100 * count / total:.2f}%" if total else "0.00%"


def render(summary, events, samples):
    lines = [
        "# Pilot dataset analysis", "",
        "These counts describe the supplied records. Gold actions are evaluation labels. "
        "They do not measure live outcomes or model accuracy.", "",
        "Repeated identifiers count distinct values seen more than once. Extra occurrences "
        "count all rows after the first for each identifier. All rows contribute to the tables.", "",
        "| Measure | Count |", "| --- | ---: |",
    ]
    for key, count in summary.items():
        lines.append(f"| {key} | {count:,} |")
    lines.extend([
        "", "Each share uses the full event or conversation count. Rounding may affect sums. "
        "Missing includes absent, null or blank preferences. Unreviewed labels are grouped.", "",
    ])
    for group, tables in [("NDR events", events), ("Sample conversations", samples)]:
        total = summary[group]
        lines.extend([f"## {group}", ""])
        for title, counts in tables.items():
            if counts.total() != total:
                raise ValueError(f"Counts do not reconcile for {title}.")
            lines.extend([f"| {title} | Count | Share |", "| --- | ---: | ---: |"])
            for label, n in sorted(counts.items(), key=lambda item: (-item[1], str(item[0]))):
                lines.append(f"| {label} | {n:,} | {percentage(n, total)} |")
            lines.extend([f"| Total | {total:,} | {percentage(total, total)} |", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="Directory containing both JSONL files")
    args = parser.parse_args()
    try:
        folder = data_dir(args.data_dir)
        report = render(*analyze(folder))
        REPORT.write_text(report, encoding="utf-8", newline="\n")
    except FileNotFoundError:
        print("Check the dataset directory, both JSONL files and docs folder.", file=sys.stderr)
    except (OSError, UnicodeError):
        print("Cannot read the input or write the report. Check permissions and encoding.", file=sys.stderr)
    except ValueError as error:
        print(error, file=sys.stderr)
    else:
        print("Wrote docs/pilot_analysis.md")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
