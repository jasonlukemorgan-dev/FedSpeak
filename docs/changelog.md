# Changelog

Newest first.

## Version 6 (in progress): Foundation rebuild

- Environment moved from Anaconda and Jupyter to uv. `pyproject.toml`, `uv.lock` and `.python-version` (3.12) replace `requirements.txt`.
- Dependencies now resolve to pandas 3.1 and plotly 7.1. A smoke test on synthetic text confirmed counting, sentiment, dashboard, summary and date parsing run unchanged with no warnings.
- Removed unused `import nltk` (known issue 7). nltk was never in the requirements, so the import would fail in a clean environment.
- pytest added as a development dependency.
- `src/fedspeak.py` split into the `src/fedspeak/` package: `config`, `extract`, `match`, `sentiment`, `pipeline`, `dashboard`, `report`, `cli`. Code moved without changes to behavior. The only edit is that the dashboard filename now comes from `config.DASHBOARD_HTML` instead of being written inline.
- Equivalence check: the old script and the new package were run on the same synthetic meetings (three dated, one undated, nested subfolders). The data table, every snippet, the full console output, date parsing and the dashboard file size were identical.
- New entry points: `uv run fedspeak` and `python -m fedspeak`.
- First tests in `tests/test_basics.py`: date parsing, frequency per 1,000 words, case and partial-word matching, empty text.
- Downloader: `fedspeak fetch` collects minutes from 1993 onward. Links come from the FOMC calendar page (recent years) and the per-year historical pages (older years), read together with each meeting's heading and release date. Unscheduled meetings are included and tagged by `meeting_type`. Requests are spaced one second apart with retries, and files already on disk are skipped.
- `data/manifest.csv` records each meeting's date, label, type, release date, source URLs, local paths, SHA-256 checksums, sizes and fetch time.
- `PDF_DIR` now points at the downloaded PDFs. `START_DATE` and `END_DATE` in config limit the analysis to a date range (default: everything).
- Command line: `fedspeak run` (default) and `fedspeak fetch [--start-year] [--end-year] [--force]`.
- New dependencies: requests, beautifulsoup4. Parser tests in `tests/test_fetch.py` use fixtures copied from the real page layouts.
- HTML text extraction (`extract.extract_text_from_html`) for all site eras, with fixed encoding handling and shared character normalization (`normalize_text`) applied to PDF and HTML text.
- `fedspeak verify` compares PDF and HTML text for the 152 meetings with both. It found that 2008 to 2024 PDFs are spliced across columns and that pre-2020 PDFs include the Summary of Economic Projections. Full findings in `docs/context.md`.
- Text source switched from PDF to HTML for the whole pipeline. `data/text/` holds cleaned text for all 270 meetings (13 MB, committed), written by `fetch` for new meetings and rebuilt by `fedspeak extract --force`. `process_pdfs` is replaced by `process_minutes`, which reads `data/text/` and adds meeting type and release date to each row. The analysis now covers 1993 to 2026 instead of mid-2007 onward, and a full run takes about 17 seconds instead of several minutes.
- One keyword matcher, `match.find_hits`, now feeds both frequency and sentiment (plan 1.2). It returns each hit's position and word span, matches multi-word keywords, treats dashes as word separators, and handles hyphenated compounds per the new `MATCH_HYPHENATED` setting. Sentiment previously missed up to 18 percent of hits for some keywords; now every meeting's sentiment and frequency counts agree, enforced by a check in the pipeline. Tests in `tests/test_match.py`, including exact context-window boundaries.
- Keywords inside hyphenated compounds are no longer counted ("Inflation-Protected", "employment-to-population", "pre-recession"), except those in `HYPHENATED_EXCEPTIONS` ("maximum-employment"). Frequency falls 1.3 percent for inflation, 3.7 percent for employment and 17.2 percent for recession across the corpus. Reasoning in `docs/context.md`.
- Hit records (plan 1.3): `output/hits.csv` has one row per keyword hit with its position, words taken each side, overlap with the previous window, full context and stored score. Snippets are no longer truncated or re-scored, and snippets print for every keyword instead of a hardcoded "uncertainty". Outputs moved to `output/`. The records showed that 84 percent of windows overlap the previous one and that the window picks up tone from unrelated sentences; see `docs/context.md`.
- Sentiment is NaN, not 0, when a keyword is not mentioned (plan 1.4). The dashboard shows gaps and the summary says "not mentioned". Removed fake neutral scores from 191 of 270 meetings for "recession". Summary text now says the 4-meeting average is about six months, not one year.
- Sentence-based scoring added as an option (plan 1.6): `CONTEXT_MODE = "sentence"` scores the sentence containing each hit, plus `SENTENCE_NEIGHBORS` sentences each side. New sentence splitter aware of the abbreviations in the minutes. `fedspeak verify context` compares window and sentence scoring on every hit; findings in `docs/context.md`. Default unchanged until the audit is labelled.
- Audit page (plan 1.5): `fedspeak audit` samples 30 hits per keyword with a fixed seed and writes `output/audit/audit.html` for blind labelling (real mention? tone?), with scores hidden until revealed and labels saved in the browser and downloaded as CSV. `fedspeak audit --labels <csv>` reports agreement for the window, sentence and sentence-plus-one methods.
- Default sentiment context is now the hit's sentence (`CONTEXT_MODE = "sentence"`), replacing 75 words each side. Corpus averages change substantially, for example uncertainty +0.27 to -0.16 and recession +0.03 to -0.31. Window mode remains a setting.
- Fed vocabulary: `data/lexicon/fed_vader_overrides.csv` neutralizes finance nouns, topic and direction words VADER misreads ("interest", "crude", "growth", "low", "increase") and adds Fed terms it lacks ("elevated", "unanchored", "headwinds", "resilient"), with a reason per word. Each hit's own keyword no longer scores its sentence (`EXCLUDE_KEYWORD_FROM_SCORE`). 25 percent of hits change tone label; details and limits in `docs/context.md`.
- Loughran-McDonald measures (`lm.py`), unmodified LM word lists: per-hit positive, negative and uncertainty counts and net tone (keyword excluded), per-meeting averages, and whole-document rates per 1,000 words. Optional: the dictionary is downloaded separately and git-ignored because of its terms. `DASHBOARD_SENTIMENT` chooses which measure the dashboard plots. LM tone is most negative in 2001 and 2007 to 2008; details in `docs/context.md`.
- Clause scoring (`CONTEXT_MODE = "clause"`): the hit's sentence is split at contrast words ("but", "however", "although", "though", "while", "whereas", "even though", "even as") and only the keyword's clause is scored, with the contrast word left out. Rules come from a sample of keyword sentences and are listed in `sentiment.clause_bounds`. `hits.csv` gains a `split_at` column in this mode. `fedspeak verify context` adds a clause variant. 14 percent of hits are split; per-meeting averages correlate with sentence mode at 0.93 to 0.98. "clause" is now the default `CONTEXT_MODE`. Corpus averages move little (recession -0.11 to -0.08, uncertainty -0.01 to -0.03), single meetings by up to 0.83. Tests in `tests/test_clauses.py`. Findings in `docs/context.md`.
- Stance model plumbing (plan section 4), built while Hugging Face access to FOMC-RoBERTa is pending. New `stance.py`: hawkish, dovish and neutral probabilities and `stance_score` (hawkish minus dovish) for each hit's clause, `<kw>_stance` per meeting (NaN without hits), and the paper's whole-meeting index (`doc_stance_*`). Results are cached in `output/stance_cache.sqlite` keyed by model, revision and text; the model loads only when some text is not cached. Off by default (`STANCE_MODEL = None`), and output is unchanged when off. torch (CUDA 12.8 build) and transformers are an optional extra: `uv sync --extra stance`. The dashboard gains `DASHBOARD_SENTIMENT = "stance"` and, when the index is present, a fourth panel for it (height 1450, spacing 0.09; the three-panel layout is unchanged). Tests in `tests/test_stance.py` use a fake classifier; one smoke test with the real model is skipped until the weights are downloaded. Not yet run on the corpus.
- FOMC-RoBERTa access granted (2026-11-20). `STANCE_MODEL_REVISION` pinned to `1c0e40cc`; weights cached, smoke test passes on GPU. Stance stays off by default.
- Blind stance eval set (plan section 4): `fedspeak audit --stance` draws `data/eval/stance_sample.csv` (158 clauses stratified by keyword and decade, 60 dev and 98 test, committed) and writes a labelling page with no dates or model output. Shared page styling moved to `audit.STYLE`; the tone audit page is unchanged. Tests in `tests/test_stance_eval.py`.
- Document stance index now follows the paper: only sentences holding a term from its dictionary filter (Table 1, panels A1 and B1, `stance.PAPER_FILTER_TERMS`) are classified and counted, matched by plain substring as in the authors' code. Neutral boilerplate no longer pulls the index toward zero, and about 55 percent fewer sentences go to the model. New column `doc_stance_all_sentences`; `doc_stance_sentences` now counts filtered sentences.
- First run on real minutes (2020) worked end to end. It surfaced values the verification work must explain, for example `tightening` sentiment above +0.9 from single mentions and `uncertainty` reading +0.71 in December 2020.
- Section 2 metrics (`metrics.py`): EWMA, trailing z-score and bootstrap confidence intervals for every keyword and measure, written to `output/metrics.csv` on each run. numpy is now a direct dependency.
- Static web front end: `src/fedspeak/web/` (index.html, app.js, style.css), a no-framework port of the claude.ai mockup with timeline, around-events panel, z-score heatmap, most unusual meetings and a meeting panel with its clauses. `export.py` builds the page data from the run's tables and writes `output/site/` with `data.js`, so the page opens from disk without a server. Every run writes it; `fedspeak export` rebuilds it from the last run's CSVs. A run now opens the web page; the Plotly dashboard is still saved but no longer opens. New settings `WEB_DIR`, `SITE_DIR`, `OPEN_SITE`, `SITE_SENTENCES_PER_SIDE`. Tests in `tests/test_export.py`.
- Event study (`events.py`): episodes in `data/events.csv` (3 NBER recessions, first hikes and first cuts since 1993, one source per row), each pinned to a meeting, and `output/event_study.csv` with every keyword and measure from 8 meetings before to 8 after as a change from the episode's own pre-event baseline. Dashboard recession shading now comes from the list instead of hardcoded COVID dates; the console summary says so.
- Tone trend lines pool every mention in the 4-meeting window instead of averaging meeting means, with a bootstrap interval on the pooled trend (`trend`, `trend_ci_low`, `trend_ci_high` in `metrics.csv`). The EWMA toggle added earlier the same day was removed from the dashboard: the EWMA tracked the 4-meeting average too closely to be worth a second line. It stays in `metrics.csv`.
- Yield test (`market.py`, plan section 5, pre-registered 2026-12-04): `fedspeak market fetch` writes FRED daily 2- and 10-year Treasury yields to `data/market/treasury_yields.csv` (committed); `fedspeak market` writes `output/release_reaction.csv` (one row per minutes release, series and trading-day offset, -5 to +5) and prints step 1, a permutation test of release-day moves against other days. The held-out period (releases from 2017) is refused unless asked for by name. Step 2 (`tone_changes`, `tone_test`, `ols_hc3`): release-day change regressed on the change in document LM tone, HC3 errors in numpy, one-sided permutation p; `fedspeak market` prints it for the development period. Result: no effect (2-year b = -0.22, p = 0.52). Step 3 (`placebo_table`): the step 2 regression on each trading day from -5 to +5, flagging a pre-release day as strong as day 0 by a rule fixed in the plan before the run. No pre-release day flagged; an unplanned day +5 effect (2-year p = 0.002) is recorded in `docs/context.md` as a lead, not a finding. Step 4 (`drift_changes`, `trade_rule`, `drift_test`; the step 2 regression and permutation moved into a shared `_slope_test`): cumulative change over days +1 to +5 on the tone change, and the trade rule with a 0.5 bp round-trip cost (sourced from NY Fed Staff Report 886). 2-year p = 0.034, net +1.5 bp per trade, carried by day +5 and by 2005 to 2010. Step 5 (`fedspeak market check`, `fetch_h15`, `cross_check_yields`): the FRED file against the Board's H.15 download on every day; identical. Step 6: the development memo in `docs/context.md` (main test fails, day +5 is a lead for the held-out run, which runs once and unchanged). Held-out run (2026-12-05, 79 releases from 2017, once, unchanged): main test fails (2-year b = -4.83, p = 0.88), the day +5 prediction fails (b = -3.85, p = 0.83), the drift trade loses 1.46 bp per trade. LM tone does not move yields at daily frequency in either period; result in `docs/context.md`.

## Version 5: Layout spacing

- `make_subplots` `vertical_spacing` raised from 0.06 to 0.12.
- Figure `height` raised from 950 to 1100.
- Reason: year labels added in version 4 overlapped the titles of the panels below. A further step to spacing 0.14 and height 1200 is available if still tight.

## Version 4: Year labels and plain English summary

- Year tick labels on panels 1 and 2 (`tickformat="%Y"`, `dtick="M12"`, `tickangle=-45`).
- Removed `annotation_text` and `annotation_position` from the COVID shading to reduce clutter. Shading stays.
- Added `print_summary(df, keywords)`: a guide to reading each panel, a sentiment score scale, and a snapshot of the latest meeting with a tone label per keyword.
- `print_summary` is called after `build_dashboard` in the run block.
- Removed decorative characters from the summary text. Removed the claim that bottom-right scatter points are historically a leading signal, since the project has not tested that.

## Version 3: Robustness updates

- `os.walk` replaces `os.listdir` so PDFs in year or month subfolders are found.
- Guard for an empty result: prints a message and exits instead of crashing.
- `PDF_DIR` set to `D:\FOMC_Minutes`.
- Run block wrapped in `if __name__ == "__main__"`.

## Version 2: Sentiment and interactivity

- VADER sentiment scored on a 75-word window around each keyword hit.
- Plotly dashboard replaces the static matplotlib chart: frequency panel, sentiment panel, frequency vs sentiment scatter.
- 4-meeting rolling averages.
- `export_snippets` helper for sanity-checking sentiment.
- Hover templates, legend grouping so one click toggles all of a keyword's traces, dark theme, COVID shading.

## Version 1: Initial script

- pdfplumber text extraction.
- Regex keyword counts normalized per 1,000 words.
- Date parsing from filenames (`YYYYMMDD` or `YYYY-MM-DD`).
- Matplotlib line chart.

## Setup notes from Jupyter and Anaconda use

- `pdfplumber`, `vaderSentiment` and `plotly` are not in base Anaconda. If `ModuleNotFoundError` persists after install, use the kernel's own interpreter:
  ```python
  import sys
  !{sys.executable} -m pip install pdfplumber vaderSentiment plotly
  ```
  then restart the kernel.
- For inline charts in a notebook: `import plotly.io as pio` and `pio.renderers.default = "notebook"`.
