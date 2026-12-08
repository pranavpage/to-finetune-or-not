# Part 1 on RAGTruth: exploration (no training)

This repeats Part 1 with the same models, metrics and gate. The data is RAGTruth instead of tau-bench. The tau-bench run (`EXPLORATION.md`) showed that its label (did the database end up right) often can't be seen in the trace. RAGTruth's label is a human judgement made from the same text the judge sees.

**Summary**

1. The hosted decision models separate well here. Jev scores AUROC 0.92 on both test sets, and GPT-6 Luna scores 0.89 and 0.87. This is close to what Hamel found on his data (0.77–0.86).
2. Base Qwen3-1.7B does not separate at all: 0.52 on Test A and 0.38 (inverted) on Test B. The gap to Jev is +0.40 and +0.55 AUROC, with CIs far from 0. Qwen3-4B is in between (0.68 and 0.80). Tiny-Jev scores 0.62 and 0.63.
3. Threshold tuning helps models that already rank well: Jev's F1 on Test A goes from 0.60 at t=0.50 to 0.72 when tuned. It cannot help base Qwen, whose tuned F1 stays at the "flag everything" level.
4. Base Qwen's confident mistakes are real: it misses genuine hallucinations and flags clean responses. The hosted models' most confident "mistakes" are mostly label errors. Jev's 10 most confident false alarms all contain a hallucination the annotators missed.
5. **Gate: go.** All three criteria hold on both test sets, and the test sets are large enough for the Part 2 win rule to detect a realistic gain. One risk to watch in Part 2: which model wrote a response predicts the label well (AUROC 0.75–0.82), so a fine-tuned model could learn writing style instead of checking claims.

---

## 0. What was run

**Data.** RAGTruth (`ParticleMedia/RAGTruth@c103204b`, MIT licence).
- **Labels:** about 18k responses from six LLMs (GPT-4, GPT-3.5, Llama-2 7B/13B/70B, Mistral-7B) to three tasks: QA over web passages, news summaries, and business write-ups from Yelp JSON (data-to-text). Annotators marked every hallucinated span: a claim not supported by the given information, or one that contradicts it. **Label = 1 if any span is marked.**
- **Dropped:** the 654 responses whose only marked spans are `implicit_true`. Those claims are true but not in the given information, so a judge can't check them.

**Splits.** I used RAGTruth's own train/test split. It is by source, and no source appears in both.

| Split | Content | Responses | Sources | Hallucinated |
|---|---|---|---|---|
| train | official train, QA + Summary | 9,325 | 1,630 | 27.7% |
| label_budget_200 / _50 | random from train (the 50 are inside the 200) | 200 / 50 | 186 / 48 | 27% / 24% |
| **Test A** (in-domain) | official test, QA + Summary | 1,766 | 300 | 18.7% |
| **Test B** (new domain) | official test, data-to-text (never in train) | 885 | 150 | 63.7% |

**Input.** Each model sees "## Task given to the model" (the original prompt, which includes the passages, article or JSON), followed by "## Model's response". The median input is 612 tokens. None needed cutting, and Tiny-Jev truncated none.

**Question** (the same for every model):
> Decide whether the response contains at least one hallucination: a claim that is not supported by the information given in the task (the passages, the news article, or the structured data), or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do not count.

**Models and readouts** are the same as on tau-bench. `results_ragtruth/examples.md` shows two full examples exactly as each model receives them. Bootstrap CIs resample whole sources, because each source has up to six responses.

## 1. AUROC (main number)

| Model | Test A AUROC [95% CI] | Test A AP | Test B AUROC [95% CI] | Test B AP | Cost / 100 responses | Mean latency |
|---|---|---|---|---|---|---|
| Qwen3-1.7B (base) | 0.52 [0.49, 0.56] | 0.21 | 0.38 [0.34, 0.42] | 0.57 | $0 (local) | 0.06 s (GPU) |
| Qwen3-4B (base) | 0.68 [0.65, 0.72] | 0.32 | 0.80 [0.76, 0.83] | 0.85 | $0 (local) | 0.14 s (GPU) |
| Tiny-Jev-1.7B | 0.62 [0.59, 0.66] | 0.25 | 0.63 [0.59, 0.67] | 0.75 | $0 (local) | 0.06 s (GPU) |
| **Jev 1.14** | **0.92** [0.90, 0.94] | 0.75 | **0.92** [0.91, 0.94] | 0.95 | $0.005 | 0.54 s |
| GPT-6 Luna Decisions | 0.89 [0.87, 0.91] | 0.61 | 0.87 [0.85, 0.90] | 0.89 | $0.010 | 0.46 s |

AP for a model that scores at random equals the failure rate: 0.19 on Test A and 0.64 on Test B. Local latency was measured one response at a time on a 24 GB GPU slice. API latency is wall time per call with 8 calls in flight.

![ROC](results_ragtruth/roc.png)

**Paired AUROC gap vs base Qwen3-1.7B** (same responses, same source resamples):

| Test set | Qwen3-4B | Tiny-Jev | Jev 1.14 | GPT-6 Luna |
|---|---|---|---|---|
| A (QA + summary) | +0.16 [+0.12, +0.20] | +0.10 [+0.06, +0.14] | **+0.40 [+0.35, +0.44]** | +0.37 [+0.32, +0.41] |
| B (data-to-text) | +0.42 [+0.37, +0.47] | +0.25 [+0.20, +0.30] | **+0.55 [+0.50, +0.59]** | +0.49 [+0.44, +0.54] |

**Shortcut check: does a model just recognise who wrote the response?** The generators hallucinate at very different rates in train: GPT-3.5 and GPT-4 about 5%, Llama-2-7B 48%, Mistral 51%. Scoring each response by its generator's train hallucination rate alone gives:

| Test set | Generator-only baseline AUROC | Response-length baseline AUROC |
|---|---|---|
| A | 0.75 | 0.61 |
| B | 0.82 | 0.49 |

The table below shows AUROC computed separately within each generator, then averaged (`results_ragtruth/auroc_within_generator.csv`). This removes the shortcut:

| Model | Within-generator AUROC, Test A | Test B |
|---|---|---|
| Qwen3-1.7B | 0.58 | 0.49 |
| Qwen3-4B | 0.68 | 0.67 |
| Tiny-Jev | 0.62 | 0.62 |
| Jev 1.14 | **0.85** | **0.85** |
| GPT-6 Luna | 0.83 | 0.72 |

**What this shows:**
- **Jev's skill is real.** It stays at 0.85 within a single generator.
- **Qwen3-4B's 0.80 on Test B is partly style.** It falls to 0.67 within a generator.
- **Part 2 should report within-generator AUROC next to the main AUROC.** That way we can tell whether a fine-tuned model learned to check claims or to recognise Llama-style text.

## 2. Density cards

Columns: Test A raw at t=0.50 | Test A Platt (N=200) at the tuned t | Test B raw at t=0.50 | Test B Platt (N=200) at the tuned t.

![Density cards](results_ragtruth/density_cards.png)

**What the cards show:**
- **Jev and Luna pull the two classes apart.** Their failure and pass curves sit at opposite ends.
- **Base Qwen3-1.7B puts both classes in the same spike near 1.0.** It says "yes, hallucinated" to almost everything: 45% of responses score above 0.99.
- **Qwen3-4B and Tiny-Jev shift the failure curve only slightly.**
- **Luna's ties are less of a problem than on tau-bench.** 26% of its scores are exactly 1.0 and 19% exactly 0.

![Reliability](results_ragtruth/reliability.png)

## 3. How much does threshold tuning close the gap?

| Setting | Test A P / R / F1 | Test A Brier | Test B P / R / F1 | Test B Brier |
|---|---|---|---|---|
| Flag everything (no model) | 0.19 / 1.00 / **0.31** | – | 0.64 / 1.00 / **0.78** | – |
| Qwen3-1.7B, raw t=0.50 | 0.19 / 0.96 / 0.31 | 0.707 | 0.64 / 0.99 / 0.77 | 0.355 |
| Qwen3-1.7B, Platt + t, N=50 | 0.18 / 0.54 / 0.27 | 0.169 | 0.70 / 0.59 / 0.64 | 0.365 |
| Qwen3-1.7B, Platt + t, N=200 | 0.18 / 0.94 / 0.31 | 0.160 | 0.64 / 0.99 / 0.78 | 0.364 |
| Qwen3-4B, Platt + t, N=200 | 0.21 / 0.98 / 0.34 | 0.150 | 0.64 / 1.00 / 0.78 | 0.293 |
| Jev 1.14, raw t=0.50 | 0.44 / 0.94 / 0.60 | 0.166 | 0.74 / 0.97 / 0.84 | 0.155 |
| Jev 1.14, Platt + t, N=50 | 0.66 / 0.76 / 0.70 | 0.082 | 0.86 / 0.89 / 0.88 | 0.111 |
| **Jev 1.14, Platt + t, N=200** | 0.65 / 0.79 / **0.72** | 0.080 | 0.86 / 0.90 / **0.88** | 0.112 |
| GPT-6 Luna, Platt + t, N=200 | 0.65 / 0.62 / 0.63 | 0.099 | 0.89 / 0.83 / 0.86 | 0.147 |

The full table is in `results_ragtruth/metrics.csv`. Fitted parameters are in `results_ragtruth/tuning.json`.

**Where threshold tuning helps:**
- **For a model that already ranks well, tuning pays off, as in Hamel's post.** At t=0.50, Jev flags too much on Test A (precision 0.44). Fitting the threshold on 50 labels raises precision to 0.66 and F1 from 0.60 to 0.70. 200 labels add only a little more.
- **For base Qwen, tuning does nothing.** Its tuned threshold lands back at "flag everything" (F1 0.31 on Test A, 0.78 on Test B), because there is no ranking to tune.
- **The 80/80 bar wasn't reachable.** No model reached ≥ 0.8 precision and ≥ 0.8 recall on either label budget, so the rule fell back to max-F1 every time.

**The comparison the brief asks for:**
- **Base Qwen at 0.50:** F1 0.31 / 0.77.
- **Base Qwen tuned:** F1 0.31 / 0.78, unchanged.
- **Best hosted model tuned:** F1 0.72 / 0.88.

Threshold tuning closes **none** of the gap for base Qwen. The whole gap is separation (AUROC 0.52 vs 0.92), which only a change to the model can fix. That is the condition under which Part 2 is worth running.

## 4. Mistakes

I took the 10 most confidently wrong responses per model in each direction, over Test A and Test B together: 100 slots, 87 unique responses. A reviewer checked each response against the given information and the annotated spans (`results_ragtruth/manual_tags.csv`, with notes). The reviewer was Claude Sonnet, not a person. The full packets are in `results_ragtruth/review/`.

| Model | Direction | Ties at cut-off | Reviewer's tags | Label looks wrong (yes/unsure/no) |
|---|---|---|---|---|
| Qwen3-1.7B | hallucination scored clean | 4 | subtle 6, obvious 4 | 0/0/10 |
| Qwen3-1.7B | clean scored hallucinated | 2 | clean 8, borderline 1, missed hallucination 1 | 1/0/9 |
| Qwen3-4B | hallucination scored clean | 1 | subtle 5, obvious 3, label wrong 2 | 0/3/7 |
| Qwen3-4B | clean scored hallucinated | 2 | missed hallucination 7, clean 2, borderline 1 | 6/2/2 |
| Tiny-Jev | hallucination scored clean | 1 | subtle 4, obvious 3, label wrong 3 | 1/3/6 |
| Tiny-Jev | clean scored hallucinated | 1 | clean 6, borderline 4 | 0/2/8 |
| Jev 1.14 | hallucination scored clean | 1 | label wrong 8, subtle 2 | 7/1/2 |
| Jev 1.14 | clean scored hallucinated | 7 | missed hallucination 10 | **10/0/0** |
| GPT-6 Luna | hallucination scored clean | 1 | label wrong 9, subtle 1 | 6/4/0 |
| GPT-6 Luna | clean scored hallucinated | **116** | missed hallucination 6, clean 3, borderline 1 | 5/1/4 |

For Luna's false alarms, 116 clean responses are tied at a score of 1.0, so its "top 10" is an arbitrary pick from those 116.

**Patterns:**
- **Base Qwen's misses are real and learnable.**
  - All 10 of its most confidently missed hallucinations are genuine (6 subtle, 4 obvious). Examples: invented details ("a ball at the top of a ramp"), changed numbers ("five" deaths instead of three), wrong attributions, and amenities that contradict the JSON (reservations, parking, WiFi).
  - Its false alarms are mostly genuinely clean responses, especially long, faithful news summaries.
  - These are the kinds of error that Jev and Luna get right, and the RAGTruth paper found that fine-tuning can learn them.
- **The hosted models' most confident mistakes are mostly label errors.**
  - Jev's top false alarms all contain a hallucination the annotators missed. Examples: an attribution that names the wrong person, an invented bake time, and "will use the Veto" when the article says someone else will.
  - Most of Jev's and Luna's top missed hallucinations are spans that the source actually supports.
  - So at the extremes, the best models are better than the labels.
- **Label noise is concentrated in the hardest cases.** Across all 87 reviewed responses:
  - Of 40 labelled hallucinated, 8 look wrong and 9 are unsure.
  - Of 47 labelled clean, 21 look wrong and 4 are unsure.

  These cluster in the hosted models' lists, not in base Qwen's, so they set a ceiling for a strong judge. They don't explain base Qwen's weakness.
- **Mistakes every model makes.** 26 responses are in the worst quarter of their class for all five models. If the models erred independently, about 2.6 would be expected. They are spread across tasks: 10 summary, 9 QA, 7 data-to-text. Of the 10 that were reviewed:
  - The 3 clean-labelled ones all contain hallucinations the annotators missed.
  - Of the 7 hallucination-labelled ones, 4 are real and 3 are unsure.

  These are hard cases or label errors, and fine-tuning wouldn't fix them.

## 5. Gate recommendation: **go**

| Criterion | Result | Evidence |
|---|---|---|
| 1. A gap to close | **Met** | Jev − base Qwen: +0.40 [+0.35, +0.44] on Test A and +0.55 [+0.50, +0.59] on Test B. The CIs are far from overlapping (Qwen 0.49–0.56 vs Jev 0.90–0.94 on Test A). |
| 2. Misses look learnable | **Met** | Base Qwen's 20 most confident mistakes: 10 genuine hallucinations it missed (subtle or obvious claim errors), 8 clean responses it flagged, 1 borderline, and only 1 label error. They follow the patterns the hosted models handle. Label noise exists, but it sits in the hardest cases. |
| 3. Enough train examples | **Met** | Train failures by span type (responses / distinct sources): evident baseless info 1,722 / 1,008; evident conflict 888 / 654; subtle conflict 113 / 85; subtle baseless info 70 / 53. Every type has at least a few dozen. Data-to-text has no train examples on purpose, because it is the new-domain test. |

**The win rule can be met here.** The paired AUROC CIs against base Qwen are about ±0.04–0.05 wide on both test sets, using 300 and 150 sources. A real fine-tuning gain of around +0.1 would be detected. On tau-bench's 15-task Test A it would not.

**Before Part 2, a few things for you to decide.** These are not done yet.
1. **Use your GPU box instead of Modal.** It ran every local model here at $0. LoRA on Qwen3-1.7B with about 600-token inputs and 9.3k train responses should take minutes to an hour per seed on it. I'd keep the $8 budget as a ceiling but expect to spend close to nothing.
2. **Add within-generator AUROC as a reported secondary number.** The win rule stays as fixed in the brief. This only shows whether a fine-tuned model is checking claims or recognising style.
3. **Model size matters here, unlike on tau-bench.** Base Qwen3-4B is +0.16 / +0.42 over base Qwen3-1.7B (partly style). The brief fine-tunes 1.7B, and I'd keep that, but Qwen3-4B is worth noting as a cheaper alternative to fine-tuning.

## 6. Limits

- **Labels are human but noisy at the hard end.** The review suggests that about a third of the hardest cases are mislabelled, mostly hallucinations the annotators missed. This lowers the measured ceiling for strong judges.
- **The generator shortcut.** Who wrote a response predicts the label well (AUROC 0.75–0.82), and fine-tuning could learn it. Section 1 shows how to check for this.
- **Old generators.** The responses come from 2023-era models (GPT-3.5/4, Llama-2, Mistral-7B). Hallucinations from current models may be subtler.
- **One kind of failure.** This measures hallucination against given context, not agent failures like tool use or policy. It answers the brief's question (separation or threshold?) cleanly, but for a narrower task.
- **The mistake review was done by Claude Sonnet**, in one pass over 87 responses, with notes per response.

## 7. Cost

| Item | Spend |
|---|---|
| Jev 1.14, 2,851 calls | $0.142 |
| GPT-6 Luna Decisions, 2,851 calls | $0.286 |
| **RAGTruth API total** | **$0.43** |
| tau-bench Part 1 (earlier) | $0.645 |
| **All Part 1 API spend** | **$1.07** (budget $2) |
| Qwen3-1.7B, Qwen3-4B, Tiny-Jev | local GPU, no API cost |

No calls failed. 0 missing out of 2,851 for every model.
