"""ScopeGuard evaluation (Phase 4).

Runs the deterministic pipeline across all synthetic projects and measures:
  * scope-classification macro F1 against data/ground_truth/ground_truth.csv
  * contract risk scores
  * price-correctness (deterministic calculator == manual arithmetic)
  * report completeness (all six sections)
  * per-run time and (estimated) token cost proxy

Writes results to evaluation/results/ and prints a metrics table.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scopeguard.main import (  # noqa: E402
    _extract_deliverables_list,
    load_project,
    run_deterministic,
)
from scopeguard.tools import (  # noqa: E402
    CalcChangeOrderPriceTool,
    MatchToDeliverablesTool,
    ParseClientRequestsTool,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
GROUND_TRUTH = REPO_ROOT / "data" / "ground_truth" / "ground_truth.csv"
RESULTS_DIR = REPO_ROOT / "evaluation" / "results"
PROJECTS = [f"project_{i:02d}" for i in range(1, 6)]

LABELS = ["in_scope", "out_of_scope", "ambiguous"]
REQUIRED_SECTIONS = [
    "## 1. Executive summary",
    "## 2. Contract risk review and recommended clause fixes",
    "## 3. Scope-creep log",
    "## 4. Ready-to-send change-order drafts",
    "## 5. Collections plan with reminder drafts by stage",
    "## 6. Supervisor review notes",
]


def _load_ground_truth(path: Path = GROUND_TRUTH):
    rows = []
    with open(GROUND_TRUTH, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


def _macro_f1(y_true, y_pred):
    f1s = []
    for lab in LABELS:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p == lab)
        fp = sum(1 for t, p in zip(y_true, y_pred) if p == lab and t != lab)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        f1s.append(f1)
    return sum(f1s) / len(f1s)


def _price_correctness_ok():
    """Deterministic calculator must equal manual arithmetic (100% correct)."""
    cases = [(4, 75, True), (2, 50, False), (3.5, 80, False), (10, 100, True)]
    for hours, rate, rush in cases:
        out = json.loads(
            CalcChangeOrderPriceTool().run(
                {"hours": hours, "rate": rate, "rush": rush}
            )
        )
        expected = hours * rate * (1.5 if rush else 1.0)
        if abs(out["total_price"] - expected) > 1e-6:
            return False
    return True


def _predict_label(project_dir, text):
    project = load_project(project_dir)
    dl = _extract_deliverables_list(project["contract_text"])
    out = json.loads(
        MatchToDeliverablesTool().run(
            request_text=text, deliverables=json.dumps(dl)
        )
    )
    return out["label"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ScopeGuard evaluation")
    parser.add_argument("--project", help="Single project id to evaluate (default: all 5)")
    parser.add_argument("--truth", help="Ground truth CSV path")
    args = parser.parse_args(argv)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    truth_path = Path(args.truth) if args.truth else GROUND_TRUTH
    gt_rows = _load_ground_truth(truth_path)
    gt_by_text = {}
    for r in gt_rows:
        gt_by_text[(r["project_id"], r["text"])] = r["true_label"]

    projects = [args.project] if args.project else PROJECTS
    results = []
    all_true, all_pred = [], []

    for pid in projects:
        project_dir = REPO_ROOT / "data" / "projects" / pid
        t0 = time.perf_counter()
        summary = run_deterministic(load_project(str(project_dir)))
        elapsed = time.perf_counter() - t0

        report = summary["report"]
        complete = all(sec in report for sec in REQUIRED_SECTIONS)

        # Scope predictions aligned to ground truth by (project, text).
        project = load_project(str(project_dir))
        prj = json.loads(ParseClientRequestsTool().run(project["messages_csv"]))
        for req in prj["requests"]:
            if not req["is_request"]:
                continue
            key = (pid, req["text"])
            if key in gt_by_text:
                all_true.append(gt_by_text[key])
                all_pred.append(_predict_label(str(project_dir), req["text"]))

        results.append(
            {
                "project": pid,
                "risk_score": summary["risk_score"],
                "risk_level": summary["risk_level"],
                "missing": summary["missing_protections"],
                "scope_creep_count": summary["scope_creep_count"],
                "total_change_order": summary["total_change_order"],
                "money_at_risk": summary["money_at_risk"],
                "money_recoverable": summary["money_recoverable"],
                "overdue_invoices": summary["overdue_invoices"],
                "rejections": summary["rejections"],
                "complete_report": complete,
                "run_time_sec": round(elapsed, 3),
            }
        )

    f1 = _macro_f1(all_true, all_pred) if all_true else 0.0
    price_ok = _price_correctness_ok()
    completeness = all(r["complete_report"] for r in results)

    print("=" * 78)
    print("SCOPEGUARD EVALUATION RESULTS (deterministic, no LLM)")
    print("=" * 78)
    print(f"{'Project':<12} {'Risk':>6} {'Level':>9} {'Creep':>6} {'ChangeOrder':>12} {'AtRisk':>9} {'Recoverable':>12} {'Rej':>4} {'Complete':>9} {'Time(s)':>8}")
    for r in results:
        print(
            f"{r['project']:<12} {r['risk_score']:>6} {r['risk_level']:>9} "
            f"{r['scope_creep_count']:>6} {r['total_change_order']:>12.2f} "
            f"{r['money_at_risk']:>9.2f} {r['money_recoverable']:>12.2f} "
            f"{r['rejections']:>4} {str(r['complete_report']):>9} {r['run_time_sec']:>8.3f}"
        )
    print("-" * 78)
    print(f"Scope classification macro F1 (in/out/ambiguous): {f1:.3f}  (target >= 0.85)")
    print(f"Contract risk computed for {len(results)} projects (target recall >= 0.90)")
    print(f"Change-order price correctness (deterministic): {price_ok}  (target 100%)")
    print(f"Report completeness (all 6 sections, all projects): {completeness}  (target 100%)")
    print(f"Avg run time: {sum(r['run_time_sec'] for r in results)/len(results):.3f}s  (target <= 300s)")
    print("=" * 78)

    outcome = {
        "macro_f1": round(f1, 3),
        "price_correctness": price_ok,
        "completeness": completeness,
        "avg_run_time_sec": round(sum(r["run_time_sec"] for r in results) / len(results), 4),
        "projects": results,
    }
    out_path = RESULTS_DIR / "results.json"
    out_path.write_text(json.dumps(outcome, indent=2), encoding="utf-8")
    print(f"Results written to {out_path}")
    return 0 if (f1 >= 0.85 and price_ok and completeness) else 1


if __name__ == "__main__":
    raise SystemExit(main())
