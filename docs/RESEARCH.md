# Research: strengthening trend detection and what to build next

> Technical research for [Trend Arbitrage & Zero-Day Response](../README.md). Last updated 2026-12-22.

This document reviews AI, mathematical and engineering techniques that could make the system better at its core promise: **being the first bidder on an emerging topic**. It starts from what the code does today, then recommends techniques in priority order.

**Evidence labels**

| Label | Meaning |
|---|---|
| **Code** | Read directly in this repository |
| **Simulated** | Measured on synthetic data for this document ([Appendix A](#appendix-a-simulation-method)) |
| **Published** | Reported by the cited source, not reproduced here |
| **Proposal** | A design idea that still needs testing on real data |

---

## 1. Summary

1. **Fix four defects first.** The default LLM has been retired, so every classification fails and is recorded as noise. The batch path also queries a column that no migration creates. See [section 2](#2-fix-before-building-anything-new).
2. **The MPI reacts to random variation.** On simulated steady traffic with no trend, it crosses the 0.72 threshold about 20 to 37 separate times per cluster per day. A standard sequential test (CUSUM) cuts that to under one. The cost is slower detection on low-volume topics.
3. **The system never measures competition.** It detects rising demand, but "arbitrage" means demand is rising *while competitors are still absent*. An **Arbitrage Gap** score is the most valuable new feature.
4. **The feedback loop learns from CTR, which does not show that acting early helped.** Randomized holdouts would.
5. **Build a replay harness before changing the algorithm.** Without one, no improvement here can be proven.

### Priorities

Size reflects how much of the system changes: **S** is one module, **M** is several modules or a migration, **L** is a new subsystem or outside dependency.

| # | Recommendation | Strengthens | Size | Depends on |
|---|---|---|---|---|
| 0 | [Fix the four defects](#2-fix-before-building-anything-new) | Everything | S | None |
| 1 | [Replay harness and lead-time metric](#31-replay-harness-and-lead-time-metric) | Proof of value | M | 0 |
| 2 | [Sequential surge detection](#32-sequential-surge-detection) | Fewer false alarms | M | 1 |
| 3 | [Separate pressure from direction](#33-separate-pressure-from-direction) | Correct actions | S | 0 |
| 4 | [Semantic topic clustering](#34-semantic-topic-clustering) | Earlier detection | M | 1 |
| 5 | [Arbitrage Gap score](#41-arbitrage-gap-score) | Core proposition | M | 2, 4 |
| 6 | [Near-duplicate and coordination filter](#42-authenticity-filter) | Trust, budget safety | M | None |
| 7 | [Calibrated confidence and human review](#35-calibrated-confidence-and-human-review) | Signal quality | M | 0 |
| 8 | [Incrementality holdouts](#43-incrementality-holdouts) | Proof of value | L | Live campaigns |
| 9 | [Decay-based expiry](#44-decay-based-expiry) | Timing | M | 1, 4 |
| 10 | [Source lead-lag map](#45-source-lead-lag-map) | Earlier detection | M | 4 |
| 11 | [Adaptive playbook selection](#46-adaptive-playbook-selection) | Return on spend | L | 8 |

---

## 2. Fix before building anything new

### 2.1 Defects

| Defect | Evidence (Code) | Effect | Fix |
|---|---|---|---|
| **Retired default model** | `claude-sonnet-4-20250514` is the default in `llm_classifier.py`, `docker-compose.yml` and `.env.example`. Anthropic [retired it on 2026-06-15](https://platform.claude.com/docs/en/about-claude/model-deprecations), and requests now [return an error](https://claude.com/changelog/sonnet-4-and-opus-4-retired). | `_classify_one` catches the error and returns `noise` with confidence 0. The pipeline looks healthy but finds nothing. | Change the model in all three places. Record failures as `failed`, not `noise`, and alert on the failure rate. |
| **Missing `author` column** | `threshold_monitor.py` and `golden_record_generator.py` select `author` from `enriched_signals`. No migration creates it, and `db_writer.py` does not write it. | On a database built from the migrations, the query should raise `UndefinedColumn`, which the `OperationalError` handler does not catch. | Add a migration and write the field. |
| **Case mismatch in audience lookup** | Cluster names are lowercased, then matched against the original `topic_tags` with a case-sensitive `= ANY(...)`. | A tag such as `Electric Vehicles` can trigger a Golden Record with an empty audience. | Normalize tags once, when written. |
| **Threats get buying advice** | The MPI counts opportunities and threats together. `_make_recommended_action` looks only at the score. | A reputational crisis can produce "Activate paid acquisition". Playbooks do not check category either, so one could raise bids. | Pass the category mix forward and block bid increases on threat-led clusters. |

These were found by reading the code. The database defects were not reproduced against a running PostgreSQL instance.

### 2.2 Weaknesses in the MPI formula

- **Velocity saturates on tiny counts.** Going from 1 signal to 2 scores the maximum 1.0, the same as 100 to 200. Going from 0 to 1 also scores 1.0.
- **The baseline compares different units.** The current count is weighted by source, but the historical average is not.
- **The baseline is biased upward for quiet topics.** Windows with fewer than 3 signals are never archived, so quiet periods are missing from the average. The trend being tested is also included in its own baseline.
- **Negative sentiment lowers the score.** The classifier prompt's own example of a strong opportunity is an angry customer leaving a competitor, which has *negative* sentiment. A cluster made only of such signals cannot score above **0.75**, so the 0.85 acquisition playbook can never fire for it.
- **Signal times are inconsistent.** `collected_at` holds the *publication* time for Twitter, news, RSS and LinkedIn when available, but the *collection* time for Reddit and the scraper. Velocity therefore compares different clocks across sources.
- **Useful fields are ignored.** `confidence`, `engagement_score` and `urgency` do not affect the MPI. A signal with 0.3 confidence counts as much as one with 0.95.

### 2.3 How the current MPI behaves on noise

**Simulated.** Each cluster is evaluated every 5 minutes. "False alerts" are separate threshold crossings per cluster per day when nothing is happening. "Delay" is the median time to detect a genuine 3x surge, among surges detected within 2 hours.

| Traffic | Detector | False alerts per day | Surges detected | Median delay |
|---|---|---|---|---|
| 5 signals/hour | Current MPI at 0.72 | **37.1** | 100%* | 10 min* |
| | CUSUM, h=5 | 0.24 | 98% | 40 min |
| | CUSUM, h=7 | 0.03 | 93% | 55 min |
| 20 signals/hour | Current MPI at 0.72 | **35.3** | 100%* | 5 min* |
| | CUSUM, h=5 | 0.34 | 100% | 15 min |
| | CUSUM, h=7 | 0.04 | 100% | 20 min |
| 60 signals/hour | Current MPI at 0.72 | **20.3** | 100%* | 5 min* |
| | CUSUM, h=5 | 0.24 | 100% | 5 min |
| | CUSUM, h=7 | 0.03 | 100% | 10 min |

\* The MPI's detection figures are flattering: it crosses the threshold so often that it would frequently "detect" a surge by chance.

**What this means**

- At 60 signals per hour, CUSUM matches the MPI's speed with about 1% of the false alerts.
- At 5 signals per hour, reliable detection takes longer. No formula removes that limit. **Collecting and grouping more evidence per topic does**, which is why clustering (3.4) matters as much as detection.
- Raising `MPI_THRESHOLD` is not an adequate fix, because the velocity term itself is dominated by noise.

---

## 3. Strengthening the core

### 3.1 Replay harness and lead-time metric

**Problem.** Nothing measures whether the system is actually early.

**Proposal.** Replay stored `enriched_signals` in time order through any detector and compare its alerts with an external reference date for each trend. Report:

| Metric | Question it answers |
|---|---|
| **Lead time** | How many hours before the reference did we alert? |
| **Precision** | What share of alerts became real trends? |
| **Recall** | What share of real trends did we catch? |
| **False alerts per day** | How much noise does a marketer see? |

- **Reference date:** the first day a topic clearly rises in Google Trends or in GDELT news volume.
- **Avoid leakage:** replay by the time a signal actually *reached the system*. `enriched_at` is the closest reliable field today, because `collected_at` is inconsistent (section 2.2). Tune on earlier weeks and test on later ones.

**Benchmark.** An MIT thesis detected Twitter trends before Twitter did in **79%** of cases, by **1.43 hours** on average, with a 95% true positive rate and a 4% false positive rate ([Nikolov, 2012](https://dspace.mit.edu/handle/1721.1/85399)). It is an old result on a small, balanced set of topics, so treat it as a reference point and not a target.

### 3.2 Sequential surge detection

**Problem.** The MPI is checked every 5 minutes on every cluster. Repeated checking of a noisy score guarantees false alarms.

**Technique.** Accumulate evidence over time and alert only when it is strong enough. For a topic with expected count `λ` per bin and a surge factor of interest `k`, the Poisson CUSUM is:

```
S_t = max(0, S_(t-1) + x_t · ln(k) − λ · (k − 1))        alert when S_t ≥ h
```

- `x_t` is the number of signals in the current 5-minute bin.
- `k = 3` means "tuned to detect a tripling".
- `h` sets the trade-off between false alarms and speed. This becomes the setting marketers tune.

It needs one stored number per cluster, so it fits the existing in-memory `MPIStream`. It must also run on empty bins; the stream currently recomputes only when a signal arrives.

**Better baseline.** Replace the fixed fallback of 10 with a Gamma-Poisson model. New topics start from the average of similar topics and shift toward their own history as data arrives. Include zero-count windows, exclude the last few hours, and adjust for hour of day and day of week.

**Main risk: real traffic is burstier than Poisson.** When the simulated hourly rate was allowed to drift, CUSUM (h=7) false alerts rose to between 0.5 and 4.9 per day. A negative binomial test, which models that drift, stayed at or below 0.15 but caught only 56% to 79% of surges. Fit the variability on real data before choosing.

**Alternatives considered**

| Method | Use it when | Source |
|---|---|---|
| Kleinberg burst model | You want nested burst levels for analysis after the fact | [KDD 2002](https://cs.cmu.edu/~wcohen/10-802/fixed/Kleinberg%2C_KDD_2002.html) |
| Bayesian online changepoint detection | You need a probability that a change just happened | [Adams & MacKay, 2007](https://arxiv.org/abs/0710.3742) |
| E-detectors | You want false-alarm guarantees without assuming Poisson data | [Shin et al., 2022](https://arxiv.org/abs/2203.03532) |
| SAFFRON | Hundreds of clusters are tested and you need to cap the share of false alerts | [Ramdas et al., 2018](https://arxiv.org/abs/1802.09098) |

SAFFRON's basic guarantees assume independent tests. Overlapping windows are not independent, so apply it to new-alert decisions and not to every 5-minute check.

**Recommendation.** Start with CUSUM and a Gamma-Poisson baseline. Keep the MPI as a display score, and let the detector decide when to alert.

### 3.3 Separate pressure from direction

**Problem.** One number currently mixes "how much is happening" with "is it good for us".

**Proposal.** Store two values:

- **Pressure:** how unusual the activity is, from 3.2.
- **Direction:** the confidence-weighted balance of opportunity and threat signals, from -1 to +1.

| | Threat-led | Opportunity-led |
|---|---|---|
| **High pressure** | Escalate to a person; never raise bids | Prepare audience and bids |
| **Low pressure** | Watch | Watch |

Have the classifier also return **who the sentiment is about** (`own_brand`, `competitor`, `category`) and an **intent stage** (`complaining`, `comparing`, `ready_to_switch`). Anger at a competitor then counts as an opportunity. This is a small change with a large effect on whether actions are correct.

### 3.4 Semantic topic clustering

**Problem.** A cluster is the exact text of the first LLM tag. "EV charging", "electric vehicle chargers" and "ev chargers" become three weak clusters, and none may reach the alert level. This directly delays detection.

**Technique.** Convert each signal to an embedding, assign it to the nearest existing cluster, or open a new one when nothing is close enough. Use an LLM only to name clusters.

- [USTORY](https://arxiv.org/abs/2304.04099) discovers news stories in a live stream using time-aware embeddings and novelty-based clustering. Published results beat its baselines.
- [k-LLMmeans](https://arxiv.org/abs/2502.09667) uses text summaries as cluster centers. It has a streaming version and a fixed LLM budget per iteration.

**Implementation.** Run a small open sentence-embedding model locally and store vectors in PostgreSQL with `pgvector`. No separate vector database is needed at this scale.

**Risks.** Clusters can drift or merge, which breaks their baselines. Give each cluster a permanent ID, keep its name separate, and log merges. Check quality on a few hundred hand-labeled pairs.

### 3.5 Calibrated confidence and human review

**Problem.** The system treats the model's stated confidence as a probability and flags anything under 0.6. Published tests found that LLMs [tend to be overconfident](https://arxiv.org/abs/2306.13063) when stating confidence.

**Techniques, in order**

1. **Label a sample.** Have people label a few hundred signals, including a random share of high-confidence ones. Reviewing only low-confidence cases hides confident mistakes.
2. **Calibrate.** Fit isotonic or logistic regression from stated confidence to observed accuracy.
3. **Set the review cutoff from a target.** [Conformal risk control](https://arxiv.org/abs/2208.02814) picks a cutoff that limits an expected error rate, such as missed opportunities. It assumes future data resembles the labeled data, so refresh labels regularly.
4. **Correct aggregate figures.** [Prediction-powered inference](https://arxiv.org/abs/2301.09633) combines a few human labels with many model labels to give valid confidence intervals.

### 3.6 Classifier cost and robustness

- **Guaranteed output format.** Replace the hand-written JSON cleanup with Claude's [structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs). A valid format is not a correct answer, so keep the validation.
- **Small model first.** Send everything to a small model and escalate uncertain cases to a larger one. [FrugalGPT](https://arxiv.org/abs/2305.05176) reported matching the best single model with up to 98% lower cost, on its own 2023 benchmarks. Savings here depend on how well uncertainty is measured, so do 3.5 first.
- **Current prices.** [Claude Haiku 5.5](https://platform.claude.com/docs/en/about-claude/pricing) costs $0.10 per million input tokens and $0.50 per million output tokens for prompts up to 100,000 tokens. Claude Sonnet 5.6 costs $2 and $10. Compare both on the labeled set.
- **Batch processing for replays only.** The [Message Batches API](https://platform.claude.com/docs/en/build-with-claude/batch-processing) costs 50% less but can take up to 24 hours. It suits the replay harness, not live signals.
- **Treat posts as hostile input.** Anyone can publish text aimed at the classifier, and the result can move ad spend. OWASP lists [public web content as an untrusted source](https://genai.owasp.org/llm2026/llm012026-prompt-injection/) and says there may be no complete defense. Mark posts clearly as data, give the classifier no tools, and enforce spending limits in ordinary code.

---

## 4. New features

### 4.1 Arbitrage Gap score

**The idea.** Rank topics by *rising demand minus current saturation*. A loud topic that everyone already covers is not an arbitrage opportunity. A quieter one that nobody has noticed is.

```
Arbitrage Gap = P(real surge) × relevance × (1 − saturation)
```

| Input | Source | Usable for | Limitation |
|---|---|---|---|
| Surge probability | Detector in 3.2 | Demand | Must be calibrated |
| Relevance | Embedding similarity to the company's products | Fit | Needs a product description |
| News coverage | [GDELT timeline mode](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/), 15-minute steps for spans under 72 hours | Saturation, near real time | Weak on niche topics |
| Competitor activity | Existing scraper | Saturation | Limited to monitored sites |
| Keyword cost and competition | [Google Ads keyword metrics](https://developers.google.com/google-ads/api/docs/keyword-planning) | Typical cost level | Refreshed monthly, so not a live signal |
| Impression share | Already collected from Google Ads in `performance_events` | Live competition | Exists only after spending starts. The Meta value is impressions divided by 1 million, not a real share, so exclude it |
| Search interest | [Google Trends API](https://developers.google.com/search/blog/2025/07/trends-api) | Confirmation | Limited alpha; daily data at finest |

**GDELT needs a small change, not a new integration.** `news_producer.py` already calls it, but only for article lists capped at 25 results by default. That cannot measure total coverage. Add a call to the timeline mode, which returns coverage volume.

**Dashboard.** Plot demand against saturation. The high-demand, low-saturation corner is the working list. This stays within the rolling-window rule in `AGENTS.md`.

**Status.** Proposal. The formula is a starting point. Use the replay harness to test whether a high gap predicts longer lead time than pressure alone.

### 4.2 Authenticity filter

**Why.** Copied press releases and coordinated accounts look exactly like a surge. An automated bidder that reacts to them can be manipulated.

- **Near-duplicates.** Current deduplication catches repeated URLs and IDs, not one article republished on 30 sites. MinHash with locality-sensitive hashing finds near-identical text; one comparison found it [preferable to SimHash](https://arxiv.org/abs/1407.4416). Keep the copies, but count them as one piece of evidence with a "spread" number.
- **Coordination.** Link accounts that share unusually similar text, links or timing, then look for tight groups. [Pacheco et al.](https://arxiv.org/abs/2001.05658) used this approach across five case studies, including cryptocurrency manipulation.
- **Simple first rule.** Require several independent authors and at least two sources before any automatic bid change. This is cheap and blocks the easiest attacks.

Similar behavior is not proof of bad intent, since fans also coordinate. Use the result to lower a score or request review, not to accuse accounts. This feature needs the missing `author` field from section 2.

### 4.3 Incrementality holdouts

**Problem.** The calibrator treats a CTR of 1.5% or more as success. CTR does not reveal what would have happened without acting. It also never sees topics the system rejected, so it cannot learn about missed opportunities.

**Evidence.** Across 663 large Facebook experiments, two advanced non-experimental methods [performed poorly](https://arxiv.org/abs/2201.07055). For upper-funnel outcomes, the median experimental lift was 29%, while the methods estimated 83% and 173%. Sophisticated modeling did not replace randomization.

**Techniques**

1. **Random holdout.** Withhold action on a small random share of qualifying Golden Records and record that choice. This is the cheapest place to start.
2. **Geographic experiments.** Act in some regions and not others, as in Google's [geo experiments](https://research.google/pubs/measuring-ad-effectiveness-using-geo-experiments/). [Time-based regression](https://research.google/pubs/estimating-ad-effectiveness-using-geo-experiments-in-a-time-based-regression-framework/) handles cases with few regions.
3. **Random delay.** Act on some records immediately and others a few hours later. This tests the central claim directly: **is being early worth money?**

**Limitation.** Short campaigns may have too few conversions to show an effect individually. Pool results across many Golden Records, and calculate the required sample size first.

### 4.4 Decay-based expiry

**Problem.** Expiry is a straight line from 8 hours to 1 hour based on velocity, which section 2.3 shows is mostly noise on small topics.

**Technique.** In a Hawkes process, each post raises the chance of further posts. Two fitted values describe a trend:

- **Branching ratio `n`:** how many new posts each post triggers on average. Below 1, the trend is fading; near or above 1, it is sustaining itself.
- **Decay rate `β`:** how quickly each post's influence fades.

With exponential decay and `n < 1`, excess activity has a half-life of:

```
half-life = ln(2) / (β · (1 − n))
```

This gives `expires_at` a real meaning and allows a label of *growing*, *peaking* or *fading*.

**Evidence.** [SEISMIC](https://arxiv.org/abs/1506.02594) predicts a post's final reshares with this family of models, reporting 15% relative error for an average cascade after an hour of observation. [Cheng et al.](https://arxiv.org/abs/1403.4608) found that predictions improve as more of a cascade is seen. Both study reshares of one item, and this project tracks topics, so accuracy may not carry over.

**Simpler baseline to beat.** Use the median duration of past trends with a similar early shape from `mpi_history`. Adopt Hawkes only if it wins in replay. Collective attention has been [rising and falling faster over time](https://pmc.ncbi.nlm.nih.gov/articles/PMC6465266), so refit durations regularly.

### 4.5 Source lead-lag map

**The idea.** Learn which sources tend to move first for each type of topic, then give early movers more weight. Today `source_weights.json` reflects general trust, not earliness.

**Technique.** Start with a simple count: for past trends, which source surged first and by how long? If the pattern is stable, fit a multi-source Hawkes model. [Zannettou et al.](https://arxiv.org/abs/1705.06947) used one to measure how Reddit, Twitter and 4chan communities influence each other's news sharing.

**Caution.** Producers poll at different intervals, which can create false leads. The mixed meaning of `collected_at` (section 2.2) would do the same, so store publication time separately first. Moving first also does not prove that one source caused the other.

### 4.6 Adaptive playbook selection

**The idea.** Learn which action works for which kind of trend, instead of using fixed rules. A contextual bandit does this while still testing alternatives, and [published methods](https://arxiv.org/abs/1807.02089) handle conversions that arrive late.

**Do this last.** It needs trustworthy outcomes (4.3) and many decisions. With a few dozen Golden Records a month, fixed rules with holdouts are the better choice. If built, keep hard spending limits and the human approval step.

---

## 5. Engineering enablers

| Improvement | Why it matters |
|---|---|
| **Record three times per signal:** published, collected, processed | Lead time, lead-lag and replay all depend on it. Today `collected_at` mixes the first two. |
| **Store every decision,** including clusters that did not alert, with detector version and settings | Needed to measure recall and reproduce past behavior |
| **Shadow mode** | Run a new detector beside the MPI and compare before switching |
| **Health metrics:** classification failure rate, share of noise, time from publication to alert | The retired model would have been caught by the first one |
| **One detection path for batch and streaming** | Both modes should give the same answer on the same data |

### Data access constraints

These affect feasibility more than any algorithm.

- **X:** reading a post costs [$0.005](https://docs.x.com/x-api/getting-started/pricing), with a limit of 3 million reads per month on pay-per-use. That is $5,000 per million posts, so filter rules matter more to the budget than model choice.
- **Reddit:** secondary sources report that API access now needs [prior approval, and that commercial use needs written permission](https://www.redditapis.com/blogs/reddit-api-commercial-use-licensing-explained-2026). Reddit's own policy page could not be read for this research. **Confirm the current terms with Reddit before any commercial use.**
- **GDELT:** open data that [updates every 15 minutes](https://blog.gdeltproject.org/gdelt-2-0-our-global-world-in-realtime/). The project already uses it, so extending that use (section 4.1) is the easiest data improvement.

---

## 6. Not recommended now

| Option | Reason |
|---|---|
| Deep learning forecasters | Too little labeled history, and simple baselines have not been tried |
| Reinforcement learning for bids | Too few decisions, and mistakes cost real money |
| Apache Flink or a separate vector database | Current volume fits Kafka, Python and PostgreSQL |
| Multi-agent LLM pipelines | Adds cost, delay and attack surface to a classification task |
| Automatic weight changes from CTR | CTR is not evidence of impact; keep human approval |

---

## 7. Suggested sequence

| Phase | Work | Move on when |
|---|---|---|
| **A. Repair** | Section 2 defects, failure-rate alert, publication time | A test signal reaches a correct Golden Record in both modes |
| **B. Measure** | Replay harness, a few hundred labels, shadow mode | Lead time and precision are known for the current MPI |
| **C. Detect** | CUSUM and new baseline, direction, clustering | The new detector beats the MPI in replay on precision without losing lead time |
| **D. Differentiate** | GDELT coverage volume, Arbitrage Gap, authenticity filter | A high gap predicts longer lead time |
| **E. Prove** | Holdouts, random delay, decay-based expiry | There is a measured effect of acting early, with a confidence interval |

If only one phase is funded, choose **A and B together**. They restore the system and produce the evidence that every later decision needs.

### Open questions

1. What is the real signal volume per topic? It decides how fast detection can be.
2. Which reference should define "the market noticed": search interest, news coverage or keyword cost?
3. How many false alerts per day will a marketing team tolerate? This sets the detector's threshold.
4. Is the intended use commercial? It determines whether Reddit data can be used.

---

## Appendix A: Simulation method

The results in section 2.3 come from synthetic data and show how the formulas behave, not production performance.

- **Setup:** 4,000 independent cluster-days per case, in 5-minute bins, at 5, 20 and 60 signals per hour.
- **Steady case:** Poisson arrivals at a constant rate. **Surge case:** the rate triples partway through the day and stays there.
- **Drifting case (section 3.2):** the hourly rate varies randomly (Gamma, shape 4). Some "false" alerts here respond to genuine short-lived rate changes.
- **MPI:** default weights (0.40, 0.35, 0.25), threshold 0.72, minimum of 3 signals, 50% positive sentiment, all source weights at 1.0. It was reimplemented for speed from `mpi_calculator.py`.
- **CUSUM:** `k = 3`, reset after each alert. **Negative binomial test:** 15-minute window, p < 0.001, using the true variability.
- **Advantage given to every detector:** each one knew the true average rate. Real baselines are estimated, so real results will be worse.
- **Separate check:** the repository's own `calculate_mpi` was run on independent steady windows. With 50% positive sentiment, it reached 0.72 in 28%, 29%, 22%, 12% and 1% of windows at 5, 10, 20, 50 and 200 signals per hour.

## Appendix B: Source notes

- Academic claims were checked against paper abstracts or repository summaries, not full papers. Read the full paper before implementing a method.
- Prices, model names and access rules were checked on 2026-12-22 and change often.
- The Reddit terms rest on secondary sources, as noted in section 5.
