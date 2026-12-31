"""Run preliminary genetic strategy walk-forward research against performance.json."""
from __future__ import annotations

import json
from pathlib import Path

from strategy_evolution import record_to_row, walk_forward_evaluate


def main() -> int:
    performance = json.loads(Path("performance.json").read_text(encoding="utf-8"))
    source = performance.get("closed", [])
    rows = []
    for item in source:
        row = record_to_row(item)
        if row and row["tracking_type"] == "signal_path_only":
            rows.append(row)
    report = {
        "source_records": len(source),
        "usable_signal_path_records": len(rows),
        "verified_execution_records": 0,
        "execution_status": "not_verified",
        "research": walk_forward_evaluate(rows),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
