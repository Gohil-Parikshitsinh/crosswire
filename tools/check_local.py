"""Usage: python tools/check_local.py puzzle.json [more.json ...]

Runs the official checker first, then a few extra local checks (valid
topic per word, answers A-Z only) and prints both reports.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.check_puzzle import check  # noqa: E402

TOPICS = {"sports", "entertainment", "current_affairs", "other"}


def extra_checks(puzzle: dict) -> list[str]:
    errors = []
    for w in puzzle.get("words", []):
        if w.get("topic") not in TOPICS:
            errors.append(f"{w.get('id')}: topic {w.get('topic')!r} not one of {sorted(TOPICS)}")
        answer = w.get("answer", "")
        if not re.fullmatch(r"[A-Z]+", answer):
            errors.append(f"{w.get('id')}: answer {answer!r} is not uppercase A-Z only")
    return errors


def main(argv: list[str]) -> bool:
    bad = False
    for f in argv:
        puzzle = json.load(open(f, encoding="utf-8"))
        official_errors = check(puzzle)
        print(f"{'FAIL' if official_errors else 'PASS'} (official) {f}")
        for m in official_errors:
            print("  -", m)
        local_errors = extra_checks(puzzle)
        print(f"{'FAIL' if local_errors else 'PASS'} (local)    {f}")
        for m in local_errors:
            print("  -", m)
        bad |= bool(official_errors) or bool(local_errors)
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
