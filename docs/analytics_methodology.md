# Analytics methodology

This page explains how the app calculates its satisfaction numbers and
statistics: what each number is divided by, who is included, and where the
methods have limits. It follows the current code in `app/analytics.py` and
`app/cross_source_analysis.py`, so you can check everything here against
those two files. Where something is my own assumption and not a published
manufacturer rule, I say so.

## 1. CSI and CSAT

The formula is in `analytics.compute_csi_csat()`:

- CSI is the mean of the official 0–10 questions marked `include_in_csi` in
  `question_bank.py` that the customer actually answered: Q1, Q3, Q4, Q6,
  Q8\*, Q10\*, and Q11–Q17. (\*Q8 and Q10 only count when they apply. The
  parts-supply and cost questions are skipped for some customers.)
- CSAT is `CSI × 10`, shown as a percentage. A CSI of 8.1 is a CSAT of 81%.

I didn't have the company's exact published formula when I started, so this
is an assumption. I use the same formula for the dealership's own calls and
for imported company data, so the two can still be compared.

Missing answers are never filled in. If a customer answered none of the CSI
questions, `compute_csi_csat()` returns `(None, None)`, not `0`. A zero would
mean "completely dissatisfied", while `None` means "no data", and the code
keeps those two apart everywhere.

In `analytics.overview_metrics()`, `satisfaction_pct` (share with CSI ≥ 7)
and `dissatisfaction_pct` (share with CSI < 6) are divided by `n_scored`, the
number of surveys that actually have a CSI, not by all surveys. A survey
without a CSI is missing data and shouldn't pull either rate down. The
dashboard also shows `n_scored` under the numbers ("Based on *n* survey(s)
with a computed score"), so you always know the base.

## 2. Correlation analysis

### Why Spearman

`CORRELATION_METHOD` in `analytics.py` is Spearman. The survey answers are
0–10 ordinal ratings, not continuous measurements. Spearman only assumes the
relationship is monotonic, which fits this kind of data. Pearson assumes a
linear relationship between continuous variables, and these ratings aren't
that. The same method is used for every pair; I don't switch methods
depending on which one gives a nicer result.

### Sample size

`n` is always the number of pairs where both questions were answered
(`df[[x, y]].dropna()`), counted again for each pair.

Below `CORRELATION_MIN_N = 8`, nothing is calculated. The result just says
there isn't enough data, with the actual `n` and the minimum. Between 8 and
`CORRELATION_SMALL_SAMPLE_N = 15`, the estimate is shown with a warning that
the sample is small.

### p-values

These come from the asymptotic test in `scipy.stats.spearmanr`. It's an
approximation that works better with more data and fewer ties. This version
doesn't use an exact permutation test.

### Confidence intervals

A 95% percentile bootstrap interval (`_bootstrap_rho_ci_95`), shown only when
`n ≥ CORRELATION_CI_MIN_N = 10`. The steps:

1. Draw 2,000 resamples (`CORRELATION_BOOTSTRAP_N`). Each resample uses one
   set of indices for both variables (`x[idx]`, `y[idx]`), so pairs stay
   together. Shuffling the two columns separately would destroy the
   relationship we're trying to measure.
2. Rank each resample (average ranks, the same tie handling as `spearmanr`)
   and take the Pearson correlation of the ranks. That is the standard
   definition of Spearman's rho, just computed for all resamples at once to
   make it faster.
3. If one variable is constant in a resample, rho is undefined, so that
   resample is dropped (not counted as zero). If fewer than half of the
   2,000 resamples are usable, no interval is shown.
4. The interval is the 2.5th and 97.5th percentile of the usable values.

The resampling uses a fixed seed (`CORRELATION_BOOTSTRAP_SEED = 42`), like
`random.seed(42)` in `seed.py`. The same input always gives the same
interval, which is what makes it testable, and there is a test for it.

There are known limits. Percentile bootstrap intervals tend to be too narrow
for small samples, and around n = 20 is still small for this method. They
can be biased when the coefficient is close to ±1, and I haven't checked
them separately for ordinal data with many ties (ties are handled like
`spearmanr` handles them, but they add variance that isn't corrected for).
So the app always labels the interval "approximate (bootstrap)" and never
calls it exact.

### Multiple comparisons

Four pairs (`CORRELATION_PAIRS`) are tested on the same data. Next to the
usual `α = 0.05` check, the app also reports a Bonferroni threshold of
`0.05 / 4 = 0.0125`. The divisor is always 4, even if some pairs didn't have
enough data that time, so the correction never gets weaker by accident. The
note says clearly whether a result is significant only before correction or
still significant after it.

### Strength, significance and causation

Each note keeps these three apart:

- Strength (weak < 0.3, moderate 0.3–0.6, strong ≥ 0.6, by `|r|`) is a
  Cohen-style description of size, not a test.
- Significance is the p-value test above, before and after correction.
- Causation is never claimed. Every note says it is a correlation and not
  necessarily a cause, because cross-sectional survey data can't show
  direction on its own.

If every customer gave the same rating on one of the two questions, the
coefficient is undefined (`scipy` returns `NaN`). The app checks for this
and says the value can't be estimated, instead of quietly treating it as a
normal "not significant" result.

## 3. Three different questions

The app answers three separate questions with three separate calculations
and doesn't mix them into one ranking:

1. Lowest average satisfaction, from `analytics.lowest_scoring_questions()`:
   the mean score per question, lowest first. A low average doesn't tell you
   how many people were affected or whether anyone complained.
2. Most common complaints, from `analytics.dissatisfaction_reasons()`: a
   count of `InternalFollowUp` rows by reason, always for one source
   (`direct_call` or `daily_contact`) and, where it matters, one period.
   Sources are never averaged together. A frequent complaint doesn't tell you
   the average score of the related question.
3. Cross-source evidence, from `cross_source_analysis.analyze_period()`:
   whether the same topic appears as a real complaint in more than one of
   the three sources in section 4 for a given quarter. A quarterly KPI value
   is added as supporting evidence only after a real complaint has qualified
   the issue. A KPI value alone never raises an issue, because there is no
   documented threshold for what a KPI score means.

On the dashboard these are three separate sections. Issues are sorted by
`cross_source_analysis._finalize_priority()` using a simple tuple: how many
independent sources, whether it came back in other quarters, and how many
records were affected. There are no made-up weights and no single combined
score. When there isn't enough to rank things fairly, the app shows the
separate lists and says so.

## 4. Data sources and double counting

There are three independent sources, tracked separately in the
`sources_present` dict in `cross_source_analysis.py` and never added up into
one total:

- `kpi`: the company's own quarterly figures (`QuarterlyCompanyKPI` and its
  items), collected by the company, not by the dealership.
- `survey`: the dealership's official Q1–Q18 survey calls (`Survey`,
  `SurveyAnswer`, `InternalFollowUp`, `source="direct_call"`).
- `contact_center`: the dealership's check-in calls after service
  (`source="daily_contact"`). An `AltAdmission` and its matching
  `ContactRecord` are really one record stored in two tables, so they count
  as one source. A regression test checks this.

Survey answers, follow-ups and KPI records never share a denominator. Every
percentage and count says which group it was calculated on.

## 5. No generative AI

The app doesn't call any language model. CSI/CSAT, correlations, p-values,
intervals, percentages and the cross-source engine are all plain
Python/pandas/NumPy/SciPy calculations on stored data. The "suggestions" in
`corrective_actions.generate_suggestions()` and
`cross_source_analysis.build_suggestion()` are fixed sentence templates
filled with those same numbers. There's no API key or provider setting in
the code, because nothing uses one.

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
