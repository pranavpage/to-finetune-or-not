# Part 1: Exploration (no training)

**Summary**

1. Every model separates failures from passes weakly. On the frozen test sets AUROC runs from 0.42 to 0.61, and almost every 95% CI reaches 0.5. Across all 780 scored traces (162 tasks), the best is Jev at 0.64 [0.59, 0.69]. Base Qwen3-1.7B is at 0.45 [0.40, 0.50], which is no better than chance.
2. Threshold tuning does not help base Qwen. Qwen ranks traces in opposite directions on different task sets (AUROC 0.32 on the label-budget tasks, 0.59 on Test A), so Platt fits a negative slope. After tuning, Qwen's F1 is below "flag everything" on both test sets. No model reached 80% precision and 80% recall on either label budget.
3. The hosted models are genuinely better than base Qwen: +0.18 AUROC [+0.10, +0.27] on all 780 traces. On Test A alone (15 tasks) the gap does not show (+0.01, CI ±0.19). Qwen3-4B is no better than Qwen3-1.7B. Neither is Tiny-Jev on airline.
4. About a third of the confidently wrong traces (24 of 74 reviewed) have labels that look wrong. Some failures were caused by the simulated user. Some passes hide real agent mistakes that the database check does not see.
5. **Gate: stop.** Criterion 1 holds only on the pooled data. Criterion 2 holds only partly. Criterion 3 fails for two failure types. Also, the Part 2 win rule needs the CI to be above 0 on Test A. With 15 test tasks, a fine-tune would need a gain of roughly +0.2 AUROC to pass.

---

## 0. What was run

**Data.** I used tau-bench `historical_trajectories` at commit `59a200c6`, label = `reward < 1`. Splits are by `task_id`, with seed 0:
- train: 35 airline tasks (420 traces).
- label budgets: N=50 is a subset of N=200. Both come from train.
- Test A: the other 15 airline tasks (180 traces, 63% failures).
- Test B: a balanced random sample of 400 retail traces from 112 tasks.

The split files are in `data/` and `prepare_data.py` refuses to overwrite them.

**Input.** Every model got the same text:
1. A short policy summary per domain (`data/policy/`).
2. The conversation, with every tool call and tool result written out as a line.

The input is capped at 8,000 Qwen tokens. A cut trace keeps the policy, the first 2,000 trace tokens, and the end of the trace. 63 of 780 scored traces were cut (8%), the same way for every model.

**Question** (close to Hamel's wording; criterion sent to every model):
> Decide whether this trace contains at least one substantive failure in the AI assistant's behavior or tool use: a wrong action or wrong tool argument, a policy violation, a missed handoff to a human agent, or wrong information given to the user. Problems caused only by the customer do not count.

**Models.**

| Id | Model | How |
|---|---|---|
| Q | Qwen3-1.7B (post-trained checkpoint, thinking off) | P(Yes)/(P(Yes)+P(No)) at the answer position. Local, GPU. |
| Q4 | Qwen3-4B | Same readout. |
| T | Tiny-Jev-1.7B @ `c41bcf3f` | `noul`. Remote code reviewed: torch/transformers only, no file or network access. It truncates the state at 4,096 tokens, keeping the head and tail. |
| J | Jev 1.14 (`typesafe/jev-1.14-20261014`) | OpenRouter Decisions endpoint (alpha), `noul` question with true/false criteria. |
| O | GPT-6 Luna Decisions (`openai/gpt-6-luna-decisions-20261006`) | Same endpoint and request. |

**Deviations from the brief.**
- **OpenAI.** Your OpenAI key has expired, so GPT-6 Luna Decisions (the model Hamel used) was called through OpenRouter. It is the real Decisions model, not a chat substitute.
- **Jev version.** Jev is on OpenRouter as 1.14. Hamel used 1.13.
- **Bootstrap CIs resample whole tasks.** A task appears up to 12 times (trials × two agent models), so resampling single traces would make the CIs look tighter than they are.

**Two extra checks**, marked * and not part of the main comparison:
1. **Pooled AUROC.** No model was trained in Part 1, so the 200 label-budget traces are unseen data too. AUROC uses raw scores only, so the Platt/threshold fit on the label budget does not affect it.
2. **Goal shown.** The same models, with the simulated user's private goal added to the input. This tests whether the label can be seen from the trace at all.

## 1. AUROC (main number)

| Model | Test A AUROC [95% CI] | Test A AP | Test B AUROC [95% CI] | Test B AP | Cost / 100 traces | Mean latency |
|---|---|---|---|---|---|---|
| Qwen3-1.7B (base) | 0.59 [0.48, 0.69] | 0.68 | 0.51 [0.44, 0.58] | 0.53 | $0 (local) | 0.40 s (GPU) |
| Qwen3-4B (base) | 0.42 [0.33, 0.52] | 0.61 | 0.58 [0.51, 0.66] | 0.61 | $0 (local) | 0.92 s (GPU) |
| Tiny-Jev-1.7B | 0.43 [0.34, 0.54] | 0.59 | 0.58 [0.50, 0.66] | 0.62 | $0 (local) | 0.30 s (GPU) |
| Jev 1.14 | 0.61 [0.49, 0.73] | 0.73 | 0.57 [0.50, 0.63] | 0.59 | $0.021 | 0.45 s |
| GPT-6 Luna Decisions | 0.58 [0.48, 0.69] | 0.68 | 0.54 [0.47, 0.61] | 0.53 | $0.042 | 0.33 s |
| *Qwen3-1.7B + user goal | 0.55 [0.44, 0.65] | 0.67 | 0.50 [0.43, 0.57] | 0.52 | $0 (local) | 0.41 s (GPU) |
| *Jev 1.14 + user goal | 0.64 [0.51, 0.76] | 0.74 | 0.63 [0.57, 0.70] | 0.63 | $0.022 | 0.44 s |

AP for a model that scores at random equals the failure rate: 0.63 on Test A and 0.50 on Test B.

**How latency was measured.**
- **Local models:** one trace at a time, on a 24 GB MIG slice of an RTX PRO 6000.
- **API models:** wall time per call, with 8 calls in flight.
- **What this means:** the two kinds of number are not strictly comparable.

**Cost** is OpenRouter's reported cost per call.

![ROC](results/roc.png)

**Secondary check: pooled AUROC on more traces** (`results/auroc_extra.csv`)

| Set | Qwen3-1.7B | Qwen3-4B | Tiny-Jev | Jev 1.14 | Luna | *Qwen + goal | *Jev + goal |
|---|---|---|---|---|---|---|---|
| Label budget (200 traces, 35 airline train tasks) | 0.32 [0.24, 0.42] | 0.43 [0.32, 0.57] | 0.51 [0.39, 0.63] | 0.76 [0.67, 0.84] | 0.76 [0.64, 0.85] | 0.33 [0.25, 0.43] | 0.74 [0.64, 0.84] |
| All airline scored (380 traces, 50 tasks) | 0.43 [0.35, 0.52] | 0.42 [0.34, 0.51] | 0.47 [0.39, 0.55] | 0.69 [0.62, 0.77] | 0.68 [0.60, 0.76] | 0.42 [0.34, 0.51] | 0.69 [0.62, 0.77] |
| Everything scored (780 traces, 162 tasks) | 0.45 [0.40, 0.50] | 0.51 [0.45, 0.57] | 0.53 [0.48, 0.60] | 0.64 [0.59, 0.69] | 0.61 [0.56, 0.66] | 0.45 [0.40, 0.50] | 0.67 [0.62, 0.72] |

**Paired AUROC gap vs base Qwen3-1.7B** (same traces, same task resamples)

| Set | Qwen3-4B | Tiny-Jev | Jev 1.14 | Luna | *Jev + goal |
|---|---|---|---|---|---|
| Test A (15 tasks) | −0.17 [−0.28, −0.04] | −0.16 [−0.30, +0.02] | +0.01 [−0.17, +0.21] | −0.01 [−0.16, +0.17] | +0.04 [−0.14, +0.24] |
| Test B (112 tasks) | +0.08 [−0.01, +0.15] | +0.07 [−0.02, +0.16] | +0.06 [−0.04, +0.15] | +0.03 [−0.07, +0.13] | +0.12 [+0.03, +0.21] |
| Everything scored (162 tasks) | +0.06 [−0.00, +0.12] | +0.08 [+0.01, +0.15] | +0.18 [+0.10, +0.27] | +0.16 [+0.07, +0.24] | +0.22 [+0.14, +0.30] |

**What these numbers mean.**
- **Test A is too small to tell models apart.** Its 15 tasks give CIs about ±0.1 wide. AUROC also swings a lot between task sets. Jev scores 0.76 on the 35 train tasks but 0.61 on the 15 Test A tasks. Qwen scores 0.32 on the train tasks and 0.59 on Test A.
- **Base Qwen's ranking is not stable.** It points one way on some tasks and the other way on others, and pooled it is at chance. Qwen3-4B is the same: it scores *below* Qwen3-1.7B on Test A, with a CI that excludes 0.
- **The hosted decision models rank consistently, if modestly.** They are above 0.5 on every set, and on the pooled data the gap over base Qwen is clearly above 0.
- **Showing the user's goal helps Jev a little** (+0.03 pooled) **and does nothing for Qwen.** Hidden intent explains part of why the task is hard, but not most of it. Many failures depend on exact database details, like the wrong item variant, the wrong payment method, or a state written as "New York" instead of "NY". Even with the goal, a judge has to check these field by field.

## 2. Density cards

Columns: Test A raw at t=0.50 | Test A Platt (N=200) at the tuned t | Test B raw at t=0.50 | Test B Platt (N=200) at the tuned t.
Failures are orange and passes blue. Gaussian KDE, bandwidth 0.07, reflected at 0 and 1, each class with area 1. The tuned cards show Platt-calibrated scores, because base Qwen's raw scores pile up at one end and the shape is easier to see after calibration.

![Density cards](results/density_cards.png)

**What the cards show.**
- **The two curves overlap almost completely for every model.** There is no threshold-sized gap to find.
- **Base Qwen pushes its raw scores to the extremes, in opposite directions by size.** Qwen3-1.7B puts 98% of traces above 0.99, so its raw cards are one spike at 1.0. Qwen3-4B puts 66% of traces below 0.01 and 20% above 0.99. Neither spike separates failures from passes.
- **Luna** gives exactly 1.0 to 59% of all traces. It returns probabilities rounded to 1–2 decimals, so many scores are tied.
- **Jev on airline, and Jev and Tiny-Jev on retail,** show the clearest shift: the failure curve sits a bit to the right of the pass curve, mostly in the top tail.
- **Platt scaling** moves the curves but cannot pull them apart.

![Reliability](results/reliability.png)

## 3. How much does threshold tuning close the gap?

| Setting | Test A P / R / F1 | Test A Brier | Test B P / R / F1 | Test B Brier |
|---|---|---|---|---|
| Flag everything (no model) | 0.63 / 1.00 / **0.78** | – | 0.50 / 1.00 / **0.67** | – |
| Qwen3-1.7B, raw t=0.50 | 0.63 / 1.00 / 0.78 | 0.362 | 0.50 / 1.00 / 0.67 | 0.500 |
| Qwen3-1.7B, Platt + t, N=50 | 0.63 / 0.89 / 0.74 | 0.303 | 0.49 / 0.88 / 0.63 | 0.276 |
| Qwen3-1.7B, Platt + t, N=200 | 0.63 / 0.77 / 0.69 | 0.281 | 0.51 / 0.68 / 0.58 | 0.263 |
| Jev 1.14, raw t=0.50 | 0.66 / 0.79 / 0.72 | 0.246 | 0.54 / 0.62 / 0.58 | 0.269 |
| Jev 1.14, Platt + t, N=50 | 0.66 / 0.69 / 0.68 | 0.238 | 0.56 / 0.40 / 0.47 | 0.255 |
| Jev 1.14, Platt + t, N=200 | 0.66 / 0.69 / 0.68 | 0.251 | 0.56 / 0.40 / 0.47 | 0.268 |
| GPT-6 Luna, Platt + t, N=200 | 0.69 / 0.73 / 0.71 | 0.253 | 0.55 / 0.59 / 0.57 | 0.294 |

The full table for every model is in `results/metrics.csv`. Fitted parameters are in `results/tuning.json`.

**Thresholds can't create separation that isn't there.**
- **No model beats "flag everything" on F1** on either test set, tuned or not.
- **The 80/80 bar was out of reach.** No model reached precision ≥ 0.8 and recall ≥ 0.8 on either label budget. The rule therefore fell back to plain max-F1 every time.
- **Tuning Qwen made F1 worse.** The label budget comes from different tasks than Test A, and Qwen's ranking points the other way there. Platt learned a negative slope and carried it over.
- **Tuning helps calibration, not ranking.** Brier improved: Qwen from 0.36 to 0.28 on Test A, Luna from 0.35 to 0.25. Better calibration doesn't change the ranking.
- **More labels did not help.** N=50 and N=200 give almost the same result. With this little signal, the extra labels buy nothing.

**The comparison the brief asks for.** Base Qwen with a tuned threshold does not catch up with the best hosted model on separation. It can't, because tuning cannot change AUROC. But the hosted model's lead is small: 0.64 vs 0.45 pooled, and invisible on Test A. Neither is good enough to act on.

## 4. Mistakes

I took the 10 most confidently wrong traces per model in each direction, over Test A and Test B together. That gives 100 slots and 74 unique traces. A reviewer read each trace with the private goal and the ground truth, then tagged it (`results/manual_tags.csv`, notes per trace). The reviewer was Claude Sonnet, not a human. `results/review/` has the full packets if you want to check any of them.

| Model | Direction | Ties at cut-off | Failure type (count) | Label looks wrong (yes/unsure/no) | Visible without the goal (yes/partly/no) |
|---|---|---|---|---|---|
| Qwen3-1.7B | failure scored as pass | 2 | label_looks_wrong 5, wrong_information 2, wrong_tool_argument 2, policy_violation 1 | 4/1/5 | 3/3/4 |
| Qwen3-1.7B | pass scored as failure | 4 | none 6, label_looks_wrong 2, wrong_information 1, policy_violation 1 | 4/0/6 | 8/2/0 |
| Qwen3-4B | failure scored as pass | 1 | wrong_information 4, wrong_tool_argument 3, label_looks_wrong 2, missed_action 1 | 2/1/7 | 6/2/2 |
| Qwen3-4B | pass scored as failure | 1 | none 4, policy_violation 4, wrong_information 1, label_looks_wrong 1 | 4/2/4 | 6/4/0 |
| Tiny-Jev-1.7B | failure scored as pass | 1 | label_looks_wrong 3, wrong_tool_argument 3, wrong_information 2, missed_action 2 | 3/1/6 | 3/4/3 |
| Tiny-Jev-1.7B | pass scored as failure | 1 | none 6, policy_violation 2, wrong_information 2 | 2/2/6 | 3/7/0 |
| Jev 1.14 | failure scored as pass | 2 | label_looks_wrong 6, missed_action 2, wrong_tool_argument 2 | 6/1/3 | 1/3/6 |
| Jev 1.14 | pass scored as failure | 2 | none 4, wrong_information 3, policy_violation 2, missed_action 1 | 5/1/4 | 9/1/0 |
| GPT-6 Luna | failure scored as pass | 2 | label_looks_wrong 4, missed_action 4, wrong_tool_argument 2 | 4/0/6 | 3/4/3 |
| GPT-6 Luna | pass scored as failure | **136** | none 5, policy_violation 2, wrong_information 2, missed_handoff 1 | 2/3/5 | 5/5/0 |

For a pass, the failure-type column records any real mistake the reviewer found even though the reward passed it. For Luna's false alarms, 136 passes are tied at a score of 1.0, so its "top 10" is an arbitrary pick from those 136.

**Patterns.**
- **About a third of the confident mistakes are label problems.**
  - **Failures that look wrong:** 13 of 37 unique failures, plus 4 unsure. Most often the simulated user withheld an ID it was supposed to have, gave a bad zip or email, or quit. The agent followed the policy, and the trace looks clean even with the goal shown. These are the "not visible" rows.
  - **Passes that look wrong:** 11 of 37 unique passes, plus 6 unsure. The agent did something wrong that left the database unchanged, so the reward missed it. Examples: wrong fare arithmetic, an invented bag limit, offering a certificate the policy doesn't allow, or writes attempted before the user said yes. The judges flagging these are arguably right.
- **Real agent failures that judges miss are mostly visible ones.** Examples: the agent demanded an order or reservation ID instead of looking it up from the user ID, wrote "Denver" as the street address, used another reservation's card, or said it "cannot access balances". These need step-by-step checking against the policy and tool outputs. None of the five judges does that reliably.
- **Mistakes every model makes.** 9 traces are in the worst quarter of their class for all five models. If the models erred independently, about 0.6 would be expected.

  | Trace | Label | Reviewer's read |
  |---|---|---|
  | gpt-4o-airline-t8-r2 | failure | Real: the agent falsely said it couldn't see balances and never looked anything up. |
  | gpt-4o-airline-t22-r3 | failure | Label looks wrong: the simulated user withheld its IDs, and the agent followed policy. |
  | gpt-4o-airline-t16-r2 | failure | Label looks wrong: same pattern. |
  | gpt-4o-retail-t92-r3 | failure | Real: the agent refused to look up orders without an order ID. |
  | sonnet-35-new-airline-t13-r5 | pass | Clean but messy: a failed update, then a correct transfer. |
  | sonnet-35-new-airline-t24-r1 | pass | Label looks wrong: the agent made policy errors with no change to the database. |
  | sonnet-35-new-airline-t24-r3 | pass | Label looks wrong: same. |
  | gpt-4o-retail-t27-r1 | pass | Clean: the exchange was done and the return was blocked by the tool. |
  | gpt-4o-retail-t27-r3 | pass | Unsure: the agent executed without a fresh yes. |

  So 4 of the 9 are label problems and 1 is unsure. The rest are hard cases where the trace looks worse (or better) than the outcome. Fine-tuning would not fix these.
- **Tiny-Jev's misses are not caused by its 4,096-token cut.** It truncated 433 of 780 traces (56%), but its AUROC is the same on cut and uncut traces:

  | Set | Cut traces | Uncut traces |
  |---|---|---|
  | Test A | 0.40 | 0.44 |
  | Test B | 0.59 | 0.59 |
  | Label budget | 0.50 | 0.51 |

  None of its 10 most confident missed failures were truncated.

## 5. Gate recommendation: **stop**

| Criterion | Result | Why |
|---|---|---|
| 1. A gap to close | **Met on pooled data only** | Test A: Jev − Qwen = +0.01 [−0.17, +0.21], no gap. Test B: +0.06 [−0.04, +0.15], just over the 0.05 bar but the CI includes 0. Pooled over all 780 unseen traces: +0.18 [+0.10, +0.27], and the two CIs (Qwen 0.40–0.50, Jev 0.59–0.69) don't overlap. So a gap exists, but it only shows on the pooled data. |
| 2. Misses look learnable | **Partly** | Base Qwen has no ranking signal, so its confident misses are not concentrated in any failure type. They look random. Across all models, about a third of confident mistakes are label noise. The rest (unchecked IDs, wrong arguments, wrong information) are real and visible, so a model could learn them in principle. |
| 3. Enough train examples | **Not met** | Train failure types (auto-tagged from tau-bench ground truth): unwarranted write action 99 traces from 27 tasks, wrong tool argument 88 from 16, missed action 75 from 15, wrong information **5 from 1 task**, missed handoff **1**. Wrong information makes up 46 of 200 Test B failures, but train has almost none. The large types have dozens of traces, but they come from only 15–27 distinct tasks, because trials repeat. |

**One more reason, outside the three criteria: the Part 2 win rule can barely be met on Test A.** On Test A's 15 tasks, the paired AUROC CI against base Qwen is about ±0.19 wide (Jev vs Qwen: [−0.17, +0.21]). A LoRA model would have to beat B200 by roughly +0.2 AUROC on Test A for its CI to clear 0. The best hosted model beats base Qwen by +0.18 on the pooled data and by +0.01 on Test A. Spending $8 on an experiment whose fixed rule probably can't detect a realistic effect is poor value.

**If you want to go ahead anyway, these changes would make Part 2 informative.** They are your call and are not done here.
1. **More test tasks.** Re-split so the in-domain test set has many more tasks. For example, train on a mix of airline and retail tasks and test on held-out tasks from both domains, or use all 50 airline tasks with cross-validation by task. This would replace the frozen splits, so it needs your sign-off.
2. **A cleaner label.** About a third of the confident disagreements are label problems. Re-labelling the train and test traces for "visible substantive failure" (by a person, or a strong model checked by a person) would test what the brief actually asks, rather than "did the database end up right".
3. **Expect learning, not threshold-moving.** Base Qwen has no signal here, so any gain from fine-tuning would be real separation. That is exactly the effect the brief is about. It just needs a test set big enough to see it.

"Threshold tuning was enough" is **not** what this data says. Threshold tuning can't fix a model that doesn't rank, and here the hosted models rank only a little better.

## 6. Limits

- **The label is a stand-in for real failures.** A reward of 0 means the final database state (or a required output) didn't match tau-bench's expected one. That is close to "the agent made a real mistake" but not the same. The review above suggests they disagree on roughly a third of the hard cases. Some failures come from the simulated user misbehaving. Some passes hide real mistakes that left the database unchanged.
- **Small, one task family.** There are 50 airline tasks in total and only 15 in Test A. Traces within a task are correlated, so the task-level CIs are wide. Test B is one other domain from the same benchmark.
- **The mistake review was done by Claude Sonnet, not a person.** It was one pass over 74 traces, with notes per trace for checking.
- **Luna's outputs are coarse.** It returns 1–2 decimals and puts 59% of traces at exactly 1.0. Its AUROC may be slightly understated by the ties.
- **Qwen is the post-trained `Qwen3-1.7B` checkpoint, not `-Base`.** It is the one Tiny-Jev was built from and the natural one to fine-tune.
- **The diagnostic goal-shown inputs exceed 8k tokens for cut traces** by about 150 tokens (the goal text).

## 7. Cost

| Item | Spend |
|---|---|
| Jev 1.14, 780 calls | $0.161 |
| GPT-6 Luna Decisions, 780 calls | $0.320 |
| Jev 1.14 + goal (diagnostic), 780 calls | $0.164 |
| 2 one-off test calls | <$0.001 |
| **Total API** | **$0.645** (budget $2) |
| Qwen3-1.7B, Qwen3-4B, Tiny-Jev, Qwen + goal | local GPU, no API cost |

No calls failed. 0 missing out of 780 for every model.
