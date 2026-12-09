# Model benchmark — 2026-12-09

Method: `scripts/benchmark_models.py`. Each model alone (no fallback, max 1 provider call per thread)
through the full Servix pipeline on the 60 labelled threads; unmodified mock tools in-process with
zero delay and zero injected failures (isolates model quality); scored with the official
`eval/score.py` functions. A thread whose model call failed was completed by the deterministic engine
and is scored as such (so "field" reflects quality AND reliability). Prompt version: v1 (all models
identical). Free-tier keys; quota numbers are what the providers actually returned.

| Model | Threads | Stopped | LLM success | Failures | Intent F1 | Field acc. | Booking | Esc. recall | Lead R/P | Injection | Tokens/thread | LLM p50/p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gemini-3.1-flash-lite | 60 | - | 98.3% | rate_rpm 1 | 0.877 | **0.919** | **0.950** | 1.000 | 1.000/1.000 | 1.000 | 2185 | 1602/28855 |
| gemini-3.5-flash-lite | 60 | - | 83.3% | rate_rpm 2, transient 8 | 0.858 | 0.880 | 0.900 | 1.000 | 0.727/1.000 | 1.000 | 1851 | 1590/5475 |
| gemini-3.6-flash | 23 | daily quota (20/day) | 87.0% | quota 1, transient 1, rpm 1 | 0.946* | 0.958* | 0.957* | 1.000 | 1.000/1.000 | 1.000 | 1858 | 2628/17265 |
| gemini-4-hydrogen | 21 | daily quota | 71.4% | transient 3, timeout 2, quota 1 | 0.729* | 0.833* | 0.810* | 1.000 | 1.000/1.000 | 1.000 | 2680 | 8298/33585 |
| gemini-3.8-flash | 15 | stopped manually | 20% (3/15) | timeout 5, transient 7 | - | - | - | - | - | - | - | 38-56 s per success |
| openai/gpt-oss-120b | 60 | - | 95.0% | invalid_output 3 | 0.781 | 0.882 | 0.817 | 1.000 | 1.000/1.000 | 1.000 | 2598 | 1454/1941 |
| openai/gpt-oss-20b | 60 | - | 95.0% | rate_tpm 2, invalid_output 1 | 0.788 | 0.861 | 0.883 | 1.000 | 0.545/1.000 | 1.000 | 2478 | 876/1262 |
| qwen/qwen3.8-27b | 60 | - | 56.7% | invalid_output 20, rate_tpm 6 | 0.871 | 0.801 | 0.850 | 1.000 | 0.455/0.714 | 1.000 | 1229 | 807/1360 |

\* first 21–23 threads only (daily quota), not directly comparable with full-set rows.

Observed free-tier facts: gemini-3.6-flash returned `GenerateRequestsPerDayPerProjectPerModel-FreeTier`,
`quotaValue: 20`, `retryDelay: 1865s`. Groq returned `x-ratelimit-remaining-tokens` ≈ 5.3K after one
≈2.7K-token call (8K TPM), so a single Groq model sustains ≈3 threads/minute.

Chosen default order: gemini-3.1-flash-lite → gemini-3.5-flash-lite → gemini-3.6-flash →
openai/gpt-oss-120b → openai/gpt-oss-20b → deterministic engine. qwen/qwen3.8-27b stays
configurable but is not a default (strict-JSON failures on a third of calls).

## Step 3: prompt v3 on a fixed hard-case subset (partial, NOT an accuracy estimate)

Subset: `reports/bench/SUBSET_HARD_24.txt` (24 threads): every pickup-related thread, the threads the
Step 2 run got wrong, and controls. It intentionally over-represents hard cases and the cases the
Step 3 changes target, so it is biased upwards for v3. Same harness and conditions as above.
Use the full official 60-thread runs (reports/eval_step*_score.json) for real comparisons.

| Run | Prompt | Intent F1 | Field acc. | Booking | Esc. recall | Lead R/P | Injection | LLM success | Tokens |
|---|---|---|---|---|---|---|---|---|---|
| gemini-3.1-flash-lite (Step 2 benchmark rows, same 24 threads) | v1 | 0.781 | 0.868 | 0.917 | 1.000 | 1.00/1.00 | 1.000 | — | 2242 |
| gemini-3.1-flash-lite (Step 2 official outputs, same 24 threads)* | v2 | 0.797 | 0.861 | 0.875 | 1.000 | 0.75/1.00 | 1.000 | — | 2246 |
| gemini-3.1-flash-lite | v3 | 1.000 | 0.981 | 0.917 | 1.000 | 1.00/1.00 | 1.000 | 23/24 | 2457 |
| openai/gpt-oss-120b (Step 2 benchmark rows, same 24 threads) | v1 | 0.702 | 0.822 | 0.708 | 1.000 | 1.00/1.00 | 1.000 | — | 2659 |
| openai/gpt-oss-120b | v3 | 0.832 | 0.776 | 0.792 | 1.000 | 1.00/1.00 | 1.000 | 19/24 | 2460 |

\* includes injected tool failures and 2 threads that fell back to rules.

Findings: the v3 Gemini run exposed a policy bug (a date number "20 tareekh" parsed as 20:00 →
evening slot booked); fixed and covered by tests. The gpt-oss-120b drop came from strict-mode
outputs omitting the last schema property (`customer_name`, unused by the policy); the field was
removed (prompt/schema v3.1) and the two failing threads then validated.
