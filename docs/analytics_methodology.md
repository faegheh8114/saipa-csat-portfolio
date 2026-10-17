# Analytics Methodology

This document describes exactly how this application computes its
satisfaction metrics and statistical insights, what each number's
denominator and eligibility rule actually is, and where the method's known
limitations are. It is written to match the current implementation in
`app/analytics.py` and `app/cross_source_analysis.py` — every claim below
should be checkable against those two files. Where a number or method is a
documented assumption rather than something the manufacturer published,
that is said explicitly, not glossed over.

## 1. CSI / CSAT: computation, eligibility, and denominators

**Formula** (`analytics.compute_csi_csat()`):

- **CSI** = the mean of whichever of the official 0–10 questions marked
  `include_in_csi` in `question_bank.py` the respondent actually answered:
  Q1, Q3, Q4, Q6, Q8\*, Q10\*, Q11–Q17 (\*Q8/Q10 only count for respondents
  to whom they apply — the parts-supply and cost questions are
  conditionally skipped).
- **CSAT** = `CSI × 10`, shown as a percentage (CSI 8.1 ↔ CSAT 81%).

This exact published company formula was not available when the project
started, so this is a documented assumption, applied identically to the
dealership's own calls and to the company's imported data so the two stay
comparable.

**Missing/incomplete responses are never imputed.** If a respondent
answered zero of the CSI-contributing questions, `compute_csi_csat()`
returns `(None, None)` — never `0`. A `0` would mean "maximally
dissatisfied"; `None` means "no data," and the two are never conflated
anywhere in this codebase.

**Eligible-population denominators** (`analytics.overview_metrics()`):
`satisfaction_pct` (share with CSI ≥ 7) and `dissatisfaction_pct` (share
with CSI < 6) divide by `n_scored` — the count of surveys that actually
produced a computed CSI — never by the total survey count. A survey with
no computable CSI is missing data, not evidence of satisfaction in either
direction, and must not dilute the rate. `n_scored` is also returned
alongside the two percentages and shown as a caption on the dashboard
("Based on *n* survey(s) with a computed score") so the denominator is
never implicit.

## 2. Correlation analysis: method, sample size, p-values, confidence intervals

**Why Spearman, not Pearson** (`CORRELATION_METHOD` in `analytics.py`): the
official questions are bounded 0–10 ordinal Likert-type ratings, not a
continuous, interval-scaled measurement. Spearman's rank correlation only
assumes a monotonic relationship between ranks, which is the defensible,
conventional choice for this kind of data; Pearson's r additionally assumes
a linear relationship between two effectively-continuous variables, which
these ratings do not satisfy. The method is fixed for every tested pair —
it is not switched case-by-case depending on which result looks better.

**Sample size (`n`)** is always the count of *paired, non-missing*
observations for the two specific questions being compared
(`df[[x, y]].dropna()`) — pairwise-complete-case deletion, computed fresh
for each pair, never borrowed from an unrelated table's row count.

**Minimum sample size** (`CORRELATION_MIN_N = 8`): below this, no
coefficient, p-value, or CI is computed at all — the result is labeled
"not enough data," stating the actual `n` and the minimum required.
Between 8 and `CORRELATION_SMALL_SAMPLE_N = 15`, a point estimate is still
shown but flagged with an explicit small-sample caution sentence.

**p-values**: from `scipy.stats.spearmanr`'s own asymptotic test. This is
an approximation, most accurate with more data and fewer ties; it is not
replaced with an exact permutation test in this version.

**Confidence intervals**: a 95% **percentile bootstrap** interval
(`_bootstrap_rho_ci_95`), shown only when `n ≥ CORRELATION_CI_MIN_N = 10`.
Procedure:
1. Draw 2,000 resamples (`CORRELATION_BOOTSTRAP_N`). Each resample draws
   one shared array of indices and applies it to **both** variables
   (`x[idx]`, `y[idx]`) — pairs are resampled jointly, never two
   independently-shuffled columns, which would destroy the very
   relationship being estimated.
2. Rank each resample (average-rank method, the same tie convention
   `scipy.stats.spearmanr` itself uses) and take the Pearson correlation of
   the ranks — the textbook identity for Spearman's rho, computed in one
   vectorized pass for performance, not as a new approximation.
3. A resample where either variable is constant has an undefined rho and
   is excluded, never treated as zero. If fewer than half of the 2,000
   resamples are valid, no interval is shown at all.
4. The interval is the 2.5th/97.5th percentile of the valid resampled
   rhos.

**Reproducibility**: the resampling uses a fixed seed
(`CORRELATION_BOOTSTRAP_SEED = 42`), the same "deterministic, not real
randomness" convention this project already uses for synthetic demo data
(`seed.py`'s own `random.seed(42)`). The same input always produces the
same interval — this is required for the result to be independently
testable, and is tested directly.

**Disclosed limitations, not guarantees**: percentile bootstrap intervals
are known to run too narrow at small sample sizes — n≈20 is still "small"
by bootstrap standards, and stabilizing behavior is generally expected only
well above that — can be biased for a coefficient near ±1, and have not
been separately validated here for heavily-tied ordinal data (ties are
handled the same way `spearmanr` handles them, but tie structure adds
variance this method does not separately correct for). The generated text
never claims the interval is exact or reliable at any particular sample
size; it is always labeled "approximate (bootstrap)."

**Multiple-comparison correction**: four relationships
(`CORRELATION_PAIRS`) are tested from the same dataset at once. Alongside
the conventional `α = 0.05` significance flag, a Bonferroni-corrected
threshold (`0.05 / 4 = 0.0125`) is also evaluated and reported separately —
the divisor is always the fixed family size of 4, never reduced to however
many pairs happened to have enough data in a particular call, so the
correction never gets weaker just because fewer relationships were
actually examined. The generated note always states explicitly whether a
result is "significant at the conventional threshold but not after
correction" or "remains significant even after correction" — the raw
p-value and the corrected decision are never merged into one label.

**Strength labels vs. significance vs. causation** — three separate,
explicitly un-conflated statements in every generated note:
- *Strength* (weak <0.3, moderate 0.3–0.6, strong ≥0.6, by `|r|`) is a
  Cohen-style descriptive convention for magnitude, not a statistical test.
- *Significance* is the p-value test described above, reported both before
  and after multiple-comparison correction.
- *Causation* is never implied: every generated note states "this is a
  correlation, not necessarily a causal relationship" — the
  cross-sectional survey data this project has cannot, by itself,
  establish a causal direction.

**Zero-variance / undefined cases**: if every eligible respondent gave the
same rating on one of the two questions, the coefficient is mathematically
undefined (`scipy` returns `NaN`). This is detected explicitly and labeled
"cannot be estimated... undefined" — it is never silently compared as if
it were a real (and, via a stray `NaN < 0.05` comparison, falsely
"not significant") result.

## 3. Three distinct analytical questions, kept separate

This application deliberately answers three different questions with three
different, non-interchangeable computations, and never blends them into one
ranking:

1. **Lowest average satisfaction** — `analytics.lowest_scoring_questions()`:
   per-question mean score, ranked ascending. A low average says nothing
   about how many customers were affected or whether anyone complained
   about it.
2. **Most frequently recorded complaints** — `analytics.dissatisfaction_reasons()`:
   a count of `InternalFollowUp` rows by recorded reason, always scoped to
   one explicit source (`direct_call` or `daily_contact`) and, where
   relevant, one reporting period — never averaged across sources. A
   frequent complaint says nothing about the average score on the related
   question.
3. **Cross-source supporting evidence** — `cross_source_analysis.analyze_period()`:
   whether the *same topic* shows up as a real recorded complaint in more
   than one of three independent sources (see §4) for a given quarter. A
   Quarterly KPI value is always attached as supporting evidence once an
   issue already qualifies this way via a real complaint — **a KPI value
   alone never raises an issue**, because this project has no documented
   threshold or direction for what a given KPI score means.

A manager reading the dashboard sees these as separate sections (lowest
scores, complaint frequency, cross-source analysis), not one merged "top
issues" score. `cross_source_analysis._finalize_priority()` sorts issues by
an explicit, fully-explained tuple — number of independent evidence
sources, recurrence across other real quarters, total affected-record
count — never a single blended/opaque numeric score, and never arbitrary
weights. Where there isn't enough information to combine evidence into one
defensible ranking, the system shows the separate evidence lists and says
so, rather than manufacturing a number.

## 4. Independent data sources and double-counting prevention

Three genuinely independent data-collection mechanisms, tracked separately
in `cross_source_analysis.py`'s `sources_present` dict and never summed
into a shared total:

- **`kpi`** — the company's own imported quarterly aggregate
  (`QuarterlyCompanyKPI`/`Item`), a separate real-world process from the
  dealership's own outreach.
- **`survey`** — the dealership's official outbound Q1–Q18 survey calls
  (`Survey`/`SurveyAnswer`/`InternalFollowUp`, `source="direct_call"`).
- **`contact_center`** — the dealership's proactive post-service contact
  calls (`source="daily_contact"`). An `AltAdmission` and its 1:1
  `ContactRecord` are a single underlying record in this schema and are
  counted as **one** evidence source, not two, even though they live in
  two tables — this is verified directly by a dedicated regression test.

Survey responses, internal follow-ups, and Quarterly KPI records are never
merged into one shared denominator; every percentage and every evidence
count states which of these populations it was computed over.

## 5. What is deterministic, and what (if anything) uses generative AI

**There is no generative AI provider integrated into this application.**
Every number described above — CSI/CSAT, correlation coefficients,
p-values, confidence intervals, dissatisfaction percentages, and the
cross-source evidence engine — is a deterministic Python/pandas/NumPy/SciPy
calculation over stored database rows. What this project calls
"recommendations" or "insights" (`corrective_actions.generate_suggestions()`,
`cross_source_analysis.build_suggestion()`) are rule-based sentence
templates filled in with those same verified numbers — never a prompt sent
to a language model, and there is no API key, provider configuration, or
fallback-on-provider-failure path anywhere in the codebase because nothing
calls out to one. If a generative step is ever added in the future (e.g.
summarizing free-text follow-up explanations into themes), it should keep
citing the specific records it drew from and never invent a number not
already present in the database — but as of this document, no such step
exists.

## 6. Where to look in the code

| Concept | File / function |
|---|---|
| CSI/CSAT formula | `app/analytics.py::compute_csi_csat` |
| Eligible-sample percentages | `app/analytics.py::overview_metrics` |
| Correlation method, CI, significance | `app/analytics.py::correlation_insights`, `_bootstrap_rho_ci_95` |
| Lowest-scoring questions | `app/analytics.py::lowest_scoring_questions` |
| Complaint frequency | `app/analytics.py::dissatisfaction_reasons` |
| Cross-source evidence & prioritization | `app/cross_source_analysis.py::analyze_period`, `_build_issues`, `_finalize_priority` |
| Recommendation text generation | `app/corrective_actions.py::generate_suggestions`, `app/cross_source_analysis.py::build_suggestion` |
| Regression tests for all of the above | `tests/test_analytics_statistics.py`, `tests/test_cross_source_analysis.py`, `tests/test_question_analytics.py` |
