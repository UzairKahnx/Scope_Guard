# ScopeGuard — Evaluation Plan

## 1. Metrics and targets (section 4.3)

| Metric | Target |
|---|---|
| Scope classification (in/out/ambiguous) macro F1 | >= 0.85 |
| Contract risk-clause detection recall | >= 0.90 |
| Change-order price correctness (deterministic calculator) | 100% |
| Supervisor rejection-and-rework loop demonstrated | >= 1 documented case |
| End-to-end run time (~50 messages) | <= 5 minutes |
| Cost per run (LLM tokens) | tracked and reported |
| Final report completeness (all required sections) | 100% |

## 2. Datasets
- 5 synthetic contracts (1 strong, 2 average, 2 weak).
- 5 message logs (ground-truth labels in `data/ground_truth/ground_truth.csv`).
- 5 time logs, 5 invoice sets, 5 profiles.

## 3. Evaluation method (`evaluation/run_eval.py`)
For each project, run the deterministic pipeline and:
- Compare predicted scope labels to ground truth → macro F1.
- Compute contract risk score and verify missing protections.
- Verify the deterministic calculator equals manual arithmetic (100%).
- Check the report contains all six required sections → completeness.
- Measure run time and record per-run metadata.

## 4. Ablation
Compare the hierarchical crew vs. a single-agent baseline on the same data to
demonstrate the hierarchy adds value (Phase 4 task 4.5).

## 5. Safety / legal review
- Disclaimer present in every report ("not legal advice").
- No fabricated clause citations (citations come from `extract_clauses` output).
- No legal-advice claims; messages are drafts for human review.
