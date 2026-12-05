# Plan: Verification, Metrics and Dot Plot

Working plan for the next stage of FedSpeak. It covers three areas, in the order they should be built:

1. Data verification: prove the pipeline finds the right words and the right context.
2. Additional metrics: statistics that make keyword series comparable and highlight real shifts.
3. Dot plot quantification: add the FOMC's rate projections and compare them with the language.

Verification comes first because every later metric inherits any error in extraction or matching. `docs/roadmap.md` remains the list of smaller fixes. This document covers the larger pieces of work and the reasoning behind them.

Before section 1, the foundation in section 0 is put in place.

## 0. Foundation: environment, structure, data

Decided 2026-11-08. The original PDFs lived only on an external drive that is no longer available, and the old Jupyter notebooks were not recovered. The rebuild treats federalreserve.gov as the source of truth and makes every local file reproducible.

### 0.1 Environment

- Plain Python in VS Code instead of Anaconda and Jupyter. Notebooks remain an option for exploration only, importing the package.
- `uv` manages a project-local `.venv`, the Python version and a lockfile (`uv.lock`).
- `pyproject.toml` replaces `requirements.txt` as the dependency declaration.

### 0.2 Package layout

`src/fedspeak.py` is split into a package, one module per pipeline stage:

```
src/fedspeak/
  fetch.py      download minutes (PDF and HTML) and SEP pages
  extract.py    PDF and HTML to clean text
  match.py      single keyword matcher producing hit records
  sentiment.py  VADER, later Loughran-McDonald
  metrics.py    EWMA, z-scores, confidence intervals, change points
  dots.py       dot plot parsing and metrics
  dashboard.py  Plotly dashboard
  cli.py        command line entry points (fetch, run, audit)
config.toml     keywords, window, date range, paths
tests/
```

Status: done for the existing code, which now lives in `config.py`, `extract.py`, `match.py`, `sentiment.py`, `pipeline.py` (folder walk and per-meeting loop), `dashboard.py`, `report.py` (summary and snippets) and `cli.py`. Settings stay in `config.py` until `config.toml` and command line options arrive with the CLI work. `fetch.py`, `metrics.py` and `dots.py` are added when their work starts.

Paths are handled with `pathlib` and read from config, so nothing is tied to one machine or drive letter.

### 0.3 Data storage

```
data/
  raw/              downloaded PDF and HTML minutes, SEP pages   (git-ignored, re-downloadable)
  text/             cleaned text, one file per meeting          (committed, a few MB)
  fedspeak.duckdb   hits, metrics, dot plot data                (git-ignored, rebuilt by pipeline)
```

- The downloader fetches only what is missing, waits between requests and uses a generic client name.
- Corpus scope (decided 2026-11-08): all minutes from 1993 onward, the start of minutes in their current form. Earlier record types (Memoranda of Discussion, Records of Policy Actions) and transcripts are different documents and are not mixed in; if added later, they go in as separate document types. Unscheduled meetings are included and tagged so they can be filtered.
- Fetch range and analysis range are separate. The corpus is fetched once; keywords and date range are chosen at analysis time.
- Status: downloader done (`fetch.py`, `data/manifest.csv`). Raw files are stored as described above. The cleaned text folder and DuckDB arrive with section 1, once the text source (PDF or HTML) is chosen.
- Cleaned text is committed so the analysis can run without downloading anything.
- DuckDB replaces loose CSV outputs. Tables can be exported to CSV when needed.

### 0.4 Build order

1. Environment: uv, `pyproject.toml`, lockfile.
2. Restructure into the package layout, behavior unchanged.
3. Downloader for minutes in PDF and HTML.
4. Section 1, data verification.

## 1. Data verification

Two layers can fail independently: text extraction (PDF to text) and matching logic (text to hits and windows). Each needs its own checks.

### 1.1 Extraction quality

Risks with pdfplumber:

- Words hyphenated across line breaks ("uncer- tainty") are split and never match.
- Running headers, footers and page numbers are mixed into the text and the context windows.
- Footnotes and the attendance list add text that is not deliberation.

Check: the Fed publishes each set of minutes as HTML as well as PDF. Count keywords in both versions for every meeting and report any meeting where the counts differ. The HTML acts as an independent reference.

Fixes to consider once the differences are known: rejoin line-break hyphenation, strip repeated header and footer lines, or switch the primary source to HTML.

Status: comparison done (`fedspeak verify`, findings in `docs/context.md` under Verification findings). HTML extractor built and checked on all 270 meetings. PDF text for 2008 to 2024 is spliced across columns and pre-2020 PDFs include the SEP, so HTML is the primary source. Approved and switched 2026-11-08: the pipeline reads `data/text/`, built from HTML for all 270 meetings. PDFs remain for cross-checks only.

### 1.2 Matching consistency

`count_keywords` and `keyword_sentiment` currently match differently:

- `count_keywords` uses `\b` regex on the raw text, so "uncertainty-driven" counts as a hit.
- `keyword_sentiment` strips non-letters from each token and compares whole tokens, so the same word becomes "uncertaintydriven" and does not match. Multi-word keywords never match.

The frequency panel and the sentiment panel can therefore describe different sets of hits.

Fix: one matching function that returns a list of hit records, used by both frequency and sentiment.

Check: for every meeting and keyword, the number of hits behind the sentiment score equals the raw count. Any difference fails.

Status: done. `match.find_hits` is the single matcher; the pipeline raises an error on any mismatch, and tests cover the matching rules and window boundaries. Results and the open hyphenated-compound question are in `docs/context.md`.

### 1.3 Hit records

Replace the truncated snippet strings with a full record per hit:

| Field | Purpose |
|---|---|
| meeting date, filename | where the hit came from |
| keyword | which term matched |
| matched text | the exact text matched, including case and punctuation |
| word index, character offset | position in the document |
| page number | lets a reader find it in the PDF |
| words taken left, words taken right | proves the window size |
| full context text | not truncated |
| sentiment score | stored once, never recomputed |

Write hits to `output/hits.csv`. This closes known issue 8 (scores recomputed on truncated text) and makes every chart value traceable to its source text.

Status: done, with HTML text there is no page number, so character offsets locate each hit instead. Added `window_overlap_words`. Findings in `docs/context.md`.

### 1.4 Automated tests

Add `tests/` with pytest and small synthetic texts where the correct answer is known:

- Keyword as the first word, the last word, and within `window` words of either end. Expected: window shortened only on the short side.
- Keyword followed by punctuation, capitalized, hyphenated, plural.
- Keyword split by line-break hyphenation.
- Multi-word keyword ("price stability").
- Two hits close together. Expected: both recorded, overlap reported.
- Zero hits. Expected: sentiment is NaN, not 0.

pytest is a small dependency for tests only.

Status: done. Tests cover the cases above except line-break hyphenation, which no longer arises because text comes from HTML. Zero hits now give NaN sentiment (191 of 270 meetings for "recession" had shown a fake 0.000).

### 1.5 Human audit

Generate `output/audit.html` showing a random sample of 30 to 50 hits per keyword, each with the keyword highlighted, the window boundaries marked, the page number and the score. Use a fixed random seed so the sample can be regenerated. A reader marks each hit correct or incorrect. This is the only check that the context is meaningful and not just correctly counted.

Status: built. `fedspeak audit` writes `output/audit/audit.html` (30 hits per keyword, seed 2026) and `audit_sample.csv`. The reader marks whether each hit is a real mention of the topic and the tone toward it; scores for every context variant are hidden until revealed. `fedspeak audit --labels <csv>` reports match precision and each variant's tone agreement with the reader. Awaiting a labelling pass.

### 1.6 Window definition

75 words on each side is about 150 words and usually spans several sentences, often including other keywords. Nearby hits produce overlapping windows, so the same text is scored more than once.

Option to evaluate: score the sentence (or sentence plus one on each side) around each hit. Compare the two methods on the audit sample before deciding. Keep the word window as a setting either way.

Status: sentence mode built (`CONTEXT_MODE`, `SENTENCE_NEIGHBORS`) and compared on every hit (`fedspeak verify context`, findings in `docs/context.md`). Default switched to "sentence" on 2026-11-08 on the corpus evidence; the audit labelling pass is deferred and remains the confirming check.

Clause mode (2026-11-09): `CONTEXT_MODE = "clause"` scores only the keyword's clause, split at contrast words. Built, tested and compared on every hit (findings in `docs/context.md`). Default switched to "clause" on 2026-11-09; the audit labelling pass remains the confirming check.

### Done when

- Extraction counts agree with the HTML minutes, or every remaining difference is explained.
- Frequency and sentiment use the same hits, and the consistency check passes for all meetings.
- The test suite passes.
- One audit pass has been completed and its findings recorded in `docs/context.md`.

## 2. Additional metrics

Constraint: 270 meetings from 1993, about eight a year, and many keywords are sparse. Prefer simple, interpretable statistics over models with many parameters. Windows count meetings, not calendar time.

| Metric | What it answers | Effort |
|---|---|---|
| EWMA | Smoothed trend that weights recent meetings more than a flat rolling mean. Built, then kept off the charts: it tracked the 4-meeting average at 0.90 to 0.98 correlation (2026-11-21). | Low |
| Trailing z-score | How unusual this meeting is compared with the previous two years. Puts keywords on a common scale and flags outlier meetings. Done. | Low |
| Bootstrap confidence intervals on sentiment | How much to trust each sentiment point. An average of 2 hits is mostly noise, an average of 40 is meaningful. Done. | Low |
| Loughran-McDonald net tone | Finance-specific tone. Already computed per hit and per document by `lm.py` (2026-11-08); the metrics table carries it. Remaining: compare it with VADER. | Low |
| Co-occurrence | Which words appear near a keyword, and how that changes ("transitory" giving way to "persistent"). | Medium |
| Change-point detection | Dates where a series shifts level, found objectively with CUSUM or `ruptures`. Directly supports the project aim of locating shifts in language. | Medium |

Notes:

- Minutes are released about three weeks after the meeting. Any comparison with market data must use the release date, not the meeting date. Add a release date column when that work starts.
- `ruptures` is a new dependency. Confirm before adding it.

Suggested order: EWMA, z-score and confidence intervals together, then net tone, then co-occurrence and change points.

### Built (2026-11-21)

`metrics.py` writes `output/metrics.csv` on every run: one row per meeting, keyword and measure (frequency, vader, lm, stance, plus the document-level LM tone and stance index under keyword `(document)`), with columns `value, n, ewma, zscore, ci_low, ci_high`. It is the one table a front end reads; nothing downstream recomputes a metric.

- Trend (`trend`, the line the charts draw): the last 4 meetings (`TREND_WINDOW`). Tone pools every mention in the window; frequency and document measures take the plain mean. `trend_ci_low`/`trend_ci_high` bootstrap the pooled hits.
- EWMA: span 8 meetings (`EWMA_SPAN`, about a year), in the table only. It tracked the 4-meeting average too closely to earn a place on the charts (context.md, 2026-11-21).
- Z-score: baseline is the previous 16 meetings (`ZSCORE_WINDOW`), current meeting excluded, NaN under 8 baseline values or with zero spread.
- Confidence intervals: 95% percentile bootstrap of the meeting's hit scores, 2,000 resamples, none under 3 hits. The seed is fixed per meeting, keyword and measure, so an interval does not move when the date range or keyword list changes. The table refuses to build if a meeting value is not the mean of its hits.
- Dashboard: the tone trend line is now pooled; no EWMA toggle. Z-scores and intervals are in the table only; they are on screen in the static page (`output/site/`, 2026-11-23).

### Event study (built 2026-11-22)

- `data/events.csv`: 14 episodes (3 NBER recessions, 5 first hikes, 6 first cuts since 1993), columns `date, end_date, kind, label, source, note`. `events.load_events` rejects unknown kinds, rows without a source, recessions without an end date and duplicate labels.
- Pinning: the first meeting dated on or after the event date minus `EVENT_PIN_SLACK_DAYS` (1); events outside the analysed meetings are dropped. `pin_lag_days` records the gap.
- `output/event_study.csv`: one row per event, offset (-`EVENT_BEFORE` to +`EVENT_AFTER`, 8 and 8), keyword and measure, with `value, n, baseline, baseline_meetings, change`. Baseline is the mean of the 8 meetings before (tone pooled over mentions), NaN under `EVENT_MIN_BASELINE` (4) values. Windows are cut short at the ends of the data.
- Dashboard: recession shading comes from the list; no event study panel; it is on the static page (`output/site/`, 2026-11-23).
- Findings in `docs/context.md` (2026-11-22).

Next candidates: change points, vocabulary shift, lead/lag against economic data, a count-based z-score for sparse words, and a check of whether event-study averages beat random placebo dates.

## 3. Dot plot quantification

### Background

- The dot plot is part of the Summary of Economic Projections (SEP), published at 4 of the 8 meetings each year (March, June, September, December), from 2012 onward.
- Each dot is one official's projection of the federal funds rate at the end of the current year, the next two or three years, and the longer run.
- Individual dots appear in a table in the HTML version of each SEP. FRED carries the median, range and central tendency series.

### Data

- Scrape the dot table from each SEP into `output/dots.csv` with columns: SEP date, horizon, rate level, number of officials.
- Use the FRED series as a check on the scraped medians.
- The projected years move forward with each SEP. Store both the calendar year and the relative horizon (current year, next year, two years ahead, longer run), and compare across time by relative horizon.

### Metrics per SEP and horizon

- Median and mean projected rate.
- Spread: standard deviation and interquartile range, a measure of disagreement within the committee.
- Revision of the median since the previous SEP: a hawkish or dovish shift.
- Implied rate moves: (median minus current rate) divided by 0.25.
- Longer-run median: the committee's estimate of the neutral rate and its drift.

### Visualization

- A new panel on the shared timeline under the keyword panels: median projection for a chosen horizon with a shaded band for the spread.
- A heatmap of SEP date against rate level, shaded by number of dots, to show clustering and divergence over time.

### Linking dots to language

Questions the combined data can test:

- Does dot spread rise when "uncertainty" frequency rises?
- Do hawkish revisions follow more negative tone around "inflation"?
- Does the longer-run median move with language about the neutral rate?

Align by meeting date: the dots and the minutes describe the same meeting, even though the minutes are published later. With about 55 SEPs since 2012, report correlations with caution and treat them as prompts for reading the text, not as findings.

Dot plot code lives in `dots.py` and its tables in the DuckDB file (see section 0).

## 4. Stance model (hawkish or dovish)

Chosen as the next step on 2026-11-09 (option a). Plumbing built on 2026-11-12 and tested with a fake classifier (`stance.py`, pipeline, dashboard, optional extra). Access granted and revision pinned 2026-11-20. Eval sample drawn 2026-11-20 (`fedspeak audit --stance`). Next: the user labels it, then `fedspeak verify stance --labels` is built and the model runs on the corpus, then the checks below.

### Model

- `gtfintechlab/FOMC-RoBERTa` on Hugging Face, a RoBERTa-large fine-tune from Shah et al. 2023, "Trillion Dollar Words" (ACL 2023, https://aclanthology.org/2023.acl-long.368). Labels: 0 dovish, 1 hawkish, 2 neutral. Weights: `pytorch_model.bin`, 1.42 GB.
- Training text: sentences from FOMC minutes, speeches and press conference transcripts. From memory of the paper, to confirm: sentences were also split at contrast words ("but", "however", "although", "while"), close to our clause mode. Confirm the date range and reported F1 from the paper before writing up results.
- License: model, data and code are CC BY-NC 4.0. Non-commercial use is allowed with attribution (credit, the license name and a link). Add attribution to README and `docs/context.md`. Recheck if the work becomes commercial.
- Access is gated: the user accepts the terms on Hugging Face with their own account and runs `hf auth login` once. Pin a model revision for reproducibility.

### Files

- New `src/fedspeak/stance.py`: loads the model at the pinned revision (GPU if present, CPU otherwise), classifies texts in batches, caches results.
- `config.py`: `STANCE_MODEL` (None means off, the default), `STANCE_MODEL_REVISION`, `STANCE_CACHE`.
- `pipeline.py`: when stance is on and the libraries are installed, scores each hit's context and adds stance columns and per-meeting averages. Otherwise prints a hint and skips stance, as with LM.
- `dashboard.py`: `"stance"` as a `DASHBOARD_SENTIMENT` option.
- `verify.py`: `fedspeak verify stance` summary for the checks below.

### Measures

- Per hit: `stance_label`, `p_hawkish`, `p_dovish`, `p_neutral`, and `stance_score = p_hawkish - p_dovish` (-1 to +1). Scored on the same clause VADER scores, with the keyword kept in: the model needs the whole clause to read it.
- Per meeting and keyword: mean `stance_score`, NaN when there are no hits.
- Per meeting, whole document (if approved): the paper's index, (hawkish sentences - dovish sentences) / all sentences. Keyword-free, about 120k sentences for the full corpus.

### Dependencies and runtime

- `torch` and `transformers` as an optional extra (`uv sync --extra stance`), so a plain `uv sync` stays light. CUDA torch on Windows needs a PyTorch index under `[tool.uv.sources]`. About 2.5 GB of install plus the 1.4 GB model in the Hugging Face cache.
- Cache keyed by a hash of (model, revision, text), git-ignored under `output/`, so reruns and keyword changes only score new text.
- Runtime: minutes on the RTX 4050 at half precision; an hour or more on CPU for the document index, so offer a hits-only setting for CPU runs.

### Tests (no network, no torch)

- `stance.py` accepts any classifier function. Tests pass a fake one with fixed probabilities and check: label and probability columns, the score formula, NaN for no hits, the document index, cache reuse without calling the classifier, and unchanged output with stance off.
- One optional smoke test with the real model, skipped when torch or the cached weights are missing.

### Checks

- Document index reads hawkish around 1994, 2004 to 2006 and 2022, dovish in 2001, 2008 and 2020.
- Correlation with VADER and LM tone. They measure different things; low agreement is expected and worth recording.
- Hand-read 20 to 30 hit clauses and record the results in `docs/context.md`.

### Labeled eval set (proposed 2026-11-15)

A blind, hand-labeled set that measures the model on our own clauses before any stance result is trusted. Labeling needs no model access, so it can be done while Hugging Face access is pending.

- **Sample:** about 150 hit clauses, stratified by keyword and era (1990s, 2000s, 2010s, 2020s), fixed seed. Drawn and labeled before the model runs, so its scores cannot anchor the labels.
- **Labels:** hawkish, dovish or neutral, following the paper's annotation guide so our labels mean what the model's labels mean. Read the guide before labeling. Mark clauses that are ambiguous rather than forcing a label.
- **Split:** about 50 dev clauses for any choice we tune (score thresholds, aggregation), about 100 held-out test clauses scored once, after all choices are fixed.
- **Built 2026-11-20:** 158 clauses (8 per keyword and decade, 6 for 1990s "recession"), 60 dev and 98 test, in `data/eval/stance_sample.csv`. "Unclear" labels are left out of the metrics and counted separately.
- **Metrics:** accuracy, weighted F1 (the paper reports weighted F1: 0.7128 on split minutes sentences) and macro-F1, confusion matrix, results by era and by keyword, and calibration: Brier score plus a reliability table (do clauses with `p_hawkish` near 0.8 turn out hawkish about 80 percent of the time?).
- **Baseline:** majority class. Optional: Claude labels the same clauses inside a Claude Code session (Pro subscription, no API or per-token billing), to see whether the fine-tuned model earns its 1.4 GB. The project uses no paid APIs.
- **Tooling:** add a stance question to `fedspeak audit` (scores stay hidden until revealed) and `fedspeak verify stance --labels <csv>` to compute the metrics above.
- **Pass mark:** decided before scoring the test split. Suggested: weighted F1 within 0.10 of the paper's 0.71 and no era far below the rest. If it fails, report stance with that caveat or not at all.
- **Training overlap:** clauses from meetings released 1996 to October 2022 may be in the model's training data. Check against the authors' public annotated sets and report in-period and out-of-period results apart.

### Decisions (2026-11-12)

1. Torch build: CUDA (cu128 index, Windows and Linux).
2. Scope: per-hit stance plus the whole-document index.
3. Dashboard: `DASHBOARD_SENTIMENT = "stance"` plus a fourth panel for the document index, shown only when the index is present. Reasoning in `docs/context.md`.

### Decisions (2026-11-20)

1. Pass mark: weighted F1 of at least 0.61 on the test split (the paper's 0.71 minus 0.10), and no decade more than 0.15 below the overall test figure. Fixed before any test clause is scored.
2. Claude baseline: yes. Claude labels the same 158 clauses in a Claude Code session after the user's labels are saved, so they cannot anchor them. Reported beside the model and the majority class.
3. Document index: follow the paper. Only sentences holding a word from the Gorodnichenko et al. dictionary (paper Table 1, panels A1 and B1) count, in the numerator and the denominator. Done 2026-11-20 (`stance.in_paper_filter`, matching as in the authors' code).

## 5. Minutes tone and Treasury yields (pre-registered 2026-12-04)

Labelling option 4 in `docs/context.md` and the lead/lag item in section 2. Question: when the minutes come out, does the change in their tone move the 2-year Treasury yield that day? Everything in this section is fixed before any tone is compared with any yield. Commit it before step 2 runs.

### Data

- Yields: FRED `DGS2` (main) and `DGS10` (secondary), daily, percent, from the public CSV download (no API key). Written by `fedspeak market fetch` to `data/market/treasury_yields.csv` and committed (Board of Governors H.15 data, public domain). Holidays are blank and skipped: a change is measured from the previous trading day with a value.
- Releases: `data/manifest.csv` release dates for meetings from 2004-12-14 on, the first minutes released before the next meeting. 175 releases (174 scheduled, 1 unscheduled), all on distinct days, none on a meeting day.
- Outcome: the release-day change in basis points, close to close.
- Signal: change in document Loughran-McDonald net tone (`doc_lm_tone`) from the previous release. The first release in the sample serves only as the baseline for the second.

### Periods

- Development: releases from 2005-01-01 to 2016-12-31. All choices are made here.
- Held out: releases from 2017-01-01 on. Run once, after every choice is fixed, and reported whatever it shows. The code refuses the held-out period unless asked for it by name.

### Steps and pass marks

1. **Do release days move more?** Mean absolute 2-year change on release days against other trading days in the period, leaving out FOMC decision days (every manifest meeting date), which are a different event. One-sided permutation test: 10,000 random sets of non-release days of the same size, seed 2026. Pass: p < 0.05. A fail means the minutes carry little news at daily frequency; later steps still run, reported as unlikely to find anything.
2. **Main test.** Release-day change = a + b x (tone change) + error, HC3 robust standard errors (computed in numpy, no new dependency). Prediction: b > 0, more optimistic minutes and yields rise. Pass: one-sided permutation p < 0.05 (tone changes shuffled across releases, 10,000 draws, seed 2026) in development, then the same sign with p < 0.10 in the held-out period.
3. **Placebos.** The same regression on trading days -5 to -1 and +1 to +5 around each release. The tone is unknown before release, so an effect on days -5 to -1 as large as on day 0 means the result is not about the minutes. Made precise 2026-12-04, before any placebo ran: a pre-release day counts as "as strong as day 0" when its one-sided permutation p is below 0.05 and no larger than day 0's, and its effect in bp per SD of tone change is at least day 0's in size. Days +1 to +5 are reported, never flagged (a late reaction is still about the minutes). Ten placebo days are run, so about one in two runs would show a p below 0.05 somewhere by chance; no correction is applied, the count is stated instead.
4. **Drift.** Cumulative change from day +1 to +5 on the tone change: the version a slower trader could act on. Rule: enter at the release-day close in the direction of the tone change, exit five trading days later, charged an assumed 0.5 bp per round trip (to be sourced before reporting). Reported whatever it shows. Cost sourced 2026-12-04, before the run: NY Fed Staff Report 886 puts the 2-year's inside spread at about 0.4 bp of yield in 2018 (detail in `docs/context.md`); 0.5 bp kept.
5. **Cross-check.** FRED yields against the Board's H.15 data download on every sample day. Pass: identical, or every difference listed.
6. **Memo.** One page in `docs/context.md`: result, effect size in basis points per standard deviation of tone change, the caveats below.

Secondary and exploratory, never the sole basis for a claim: the 10-year yield, and the tone of each keyword's mentions with a Holm correction across keywords.

### Added prediction: day +5 (2026-12-04, after step 3, before any held-out run)

Step 3 found an unplanned effect on the fifth trading day after the release in development (2-year b = +9.95, p = 0.002; all of it in 2005 to 2010). Because the development data suggested it, development cannot confirm it. It is fixed here as a secondary prediction for the held-out period:

- Test: the step 2 regression on trading day +5 (`placebo_table` or `tone_test` with `offset=5`), DGS2, held-out releases, same HC3 errors and permutations (10,000, seed 2026).
- Prediction: b > 0. Pass: one-sided permutation p < 0.10.
- 10-year: reported alongside, not a pass mark.
- Runs in the single held-out run with everything else, reported whatever it shows. It is secondary: it cannot rescue the main test, which failed in development.
- Wrong if: held-out b <= 0 or p >= 0.10. Then the development result was noise or belonged to 2005 to 2010.

### What would prove it wrong

- b <= 0 or p >= 0.05 in development: no effect at daily frequency, reported as such.
- Held-out b of the opposite sign: the development result was noise.
- A placebo on days -5 to -1 as strong as day 0.

### Caveats to state

- Minutes come out at 2 pm Eastern, so the close-to-close change includes everything else that happened that day.
- Daily data cannot show a profit an intraday trader could capture.
- About 95 development releases and 80 held-out: small samples, wide intervals.

### Decisions (2026-12-04)

1. Yield data committed under `data/market/`.
2. Signal: LM document tone. The stance index is a possible second pass after stance labels exist; running it earlier would break "labels first".
3. A control for economic data releases on the same day (needs a FRED API key in an environment variable, never committed) waits until the first results.
4. Added 2026-12-05, after the held-out run, for consideration in a second pass (not part of this test, which is closed): the 5-year yield and fed funds futures as outcomes. The 5-year (FRED `DGS5`, the same H.15 source) sits between the 2-year's policy path and the 10-year's longer-run terms. Fed funds futures read expected policy most directly, but they are not on FRED: a data source has to be chosen, and exchange data may have terms that keep it out of this public repo (check before committing any file). Either would need a new pre-registration with its own pass marks, development and held-out periods; neither may be read as a rescue of the LM tone result.

## Open decisions

- Front end for the outputs: decided 2026-11-23, a static web page (`src/fedspeak/web/`, `fedspeak export`, `output/site/`) ported from the mockup. It has the wanted features: click a meeting to read its clauses, z-score heatmap, interval bands, event kinds toggled on the timeline. Hosting not decided.
- New dependencies: `ruptures`, a Loughran-McDonald word list. Approved: uv, pytest (tests only), DuckDB.
