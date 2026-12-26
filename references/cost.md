# Translation Token & Runtime Cost Notes

How to reason about and measure the recurring compute/token cost of producing a
study edition, kept separate from the one-time cost of building the skill.

## Two cost buckets

- **Development cost** — building and changing the skill: scripts, rules, and
  rework. One-time, amortized across every future translation. Deterministic
  rendering, marker scanning, prefill, and reader-note syncing fall here: build
  once, reuse at zero LLM token cost on every screenplay.
- **Translation cost** — the model tokens and inference time spent translating
  one screenplay.

## Measuring translation usage

Do not hardcode cloud model USD price tables in repository code — model lineups
and API rates rot quickly, subscription coding agents do not bill per-call via
script tables, and local models run at zero API fee.

Instead, rely on two factual sources:

1. **Runtime usage ledger (`work/logs/llm-usage.jsonl` → `work/reports/cost-report.json`)**:
   `scripts/translate_batch.py` records every batch API call's actual model ID,
   `prompt_tokens`, `cached_tokens`, `completion_tokens`, `reasoning_tokens`,
   `elapsed_seconds`, deterministic `entries_prefilled` vs `entries_llm`, and
   `slim_output_saved_pct`. `scripts/cost_report.py` aggregates these observed
   figures alongside local artifact byte sizes.
2. **Provider console / session `/cost`**:
   When using a remote commercial model or coding agent for Batch 1 style
   anchoring, check actual billing or credit consumption directly in that
   runtime's `/cost` or console.

## Cost levers and current status

| Lever | Effect | Status |
|-------|--------|--------|
| Reuse bilingual-subtitle Chinese for matched dialogue | avoids re-inventing matched lines; preserves parallel check | enabled (policy) |
| Compact per-batch context (`package_batch_context.py`) | feeds only the current displayed-page range | enabled |
| Slim-I/O & deterministic prefill (`slim_batch_io.py`) | strips coordinates & source echo (~79% output byte reduction); prefills transitions, `OMITTED`/`MORE`, and known character cues at zero token cost | enabled (`translate_batch.py`) |
| Targeted single-entry validation repair (`translate_batch.py`) | retries only `validate_batch.py --final` FAIL entry IDs instead of re-translating the whole batch | enabled (`translate_batch.py`) |
| Batch-1 tone anchor + local LLM execution (`translate_batch.py`) | Batch 1 sets prose register & tag conventions; Batches 2..N can run statelessly on a capable local LM Studio model (`reasoning_effort: "none"`) at zero remote API cost | enabled (validated on synthetic benchmark) |
