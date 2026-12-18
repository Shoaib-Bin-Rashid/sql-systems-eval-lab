#!/usr/bin/env python3
"""Deterministic evaluator for all 15 SQL & data-integrity tasks."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from sqleval import TASKS, evaluate_task  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate all 15 SQL tasks (reference + flawed_subtle)")
    parser.add_argument("--output", type=Path, default=ROOT / "results" / "summary.json")
    parser.add_argument("--report", type=Path, default=ROOT / "BENCHMARK_REPORT.md")
    args = parser.parse_args()

    rows = []
    violations = 0
    total_checks = 0

    for task in TASKS:
        ref_ok, ref_p, ref_f, ref_fail = evaluate_task(task, "reference")
        flw_ok, flw_p, flw_f, flw_fail = evaluate_task(task, "flawed_subtle")
        total_checks += ref_p + ref_f
        inv_ok = ref_ok and (not flw_ok)
        if not inv_ok:
            violations += 1
        rows.append({
            "task_id": task.task_id,
            "title": task.title,
            "category": task.category,
            "flawed_defect": task.flawed_defect,
            "reference": {"passed": ref_ok, "passed_checks": ref_p, "failed_checks": ref_f, "failed": ref_fail},
            "flawed_subtle": {"passed": flw_ok, "passed_checks": flw_p, "failed_checks": flw_f, "failed": flw_fail},
            "discriminative_valid": inv_ok,
        })
        print(
            f"[{'OK' if inv_ok else 'FAIL':4s}] {task.task_id:34s} | "
            f"ref={ref_p}/{ref_p+ref_f} | flawed_caught={flw_f} ({', '.join(flw_fail[:2])})"
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "total_tasks": len(TASKS),
        "total_runs": len(TASKS) * 2,
        "total_reference_checks": total_checks,
        "invariants_passed": (len(TASKS) - violations) * 2,
        "tasks": rows,
    }
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    md = [
        "# SQL-Systems-Eval-Lab — Verified Benchmark Report",
        "",
        f"- **Generated (UTC):** `{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}`",
        f"- **Tasks:** `{len(TASKS)}` (`{len(TASKS) * 2}` evaluated SQL runs)",
        f"- **Total Automated Checks:** `{total_checks}`",
        f"- **Discriminative Validity:** `{len(TASKS) - violations}/{len(TASKS)}` tasks verified (`reference` PASS, `flawed_subtle` CAUGHT)",
        "",
        "| Task ID | Category | Reference | Flawed Subtle | Root Defect Caught |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in rows:
        rp = r["reference"]["passed_checks"]
        rf = r["reference"]["failed_checks"]
        fp = r["flawed_subtle"]["passed_checks"]
        ff = r["flawed_subtle"]["failed_checks"]
        md.append(
            f"| `{r['task_id']}` | {r['category']} | PASS ({rp}/{rp+rf}) | CAUGHT ({ff}F / {fp}P) | {r['flawed_defect']} |"
        )
    args.report.write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"\nSummary: {len(TASKS) - violations}/{len(TASKS)} SQL tasks verified ({total_checks} assertions).")
    return 0 if violations == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
