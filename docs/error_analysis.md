# ScopeGuard — Error Analysis (Phase 4)

## Method
Ran `evaluation/run_eval.py` across the 5 synthetic projects and compared predicted
scope labels to `data/ground_truth/ground_truth.csv`.

## Results
- Scope classification macro F1: **0.892** (target >= 0.85) — PASS
- Change-order price correctness: **100%** — PASS
- Report completeness: **100%** — PASS
- Avg run time: **~0.005s** (deterministic) — PASS

## Residual errors
One ground-truth mismatch across all projects:

| Project | Message | True | Predicted | Why |
|---|---|---|---|---|
| project_04 | "Can you also write an About-the-founder page?" | out_of_scope | in_scope | The request contains "About" (a contracted deliverable) but is actually a new founder page. Substring matching can't distinguish the existing "About" page from a new compound page. |

## Mitigation
Future versions should match deliverables by word boundary / noun-phrase rather than
substring, and treat hyphenated or "the-founder" compounds as new work. Accepted as a
known v1 limitation; flagged as "ambiguous" territory for human review.

## Supervisor loop
The rejection-and-rework loop is demonstrated on project_01: the first firm-payment
reminder draft failed `tone_check` (aggressive language) and was rewritten by the
Engagement Director. Logged in section 6 of every report.
