# FedSpeak Project Context

## Purpose

The Federal Reserve communicates through careful, institutionally constrained language. A small wording change, such as dropping "transitory" or shifting from "patient" to "data-dependent", can signal a major policy shift, but those signals sit inside long documents most people never read in full. FedSpeak surfaces them systematically.

The deeper aim is to treat monetary policy as a narrative. The Fed sets rates, and it also manages expectations through language. The tool is meant to help answer questions such as:

- Did anxiety about inflation appear in the minutes before rate hikes?
- Did "resilient" appear more often as officials tried to project confidence during stress?
- Did sentiment around "employment" turn negative ahead of recession calls?

Episodes of interest: the 2013 taper tantrum, the 2018 rate path reversal, COVID, and the 2022 inflation surge.

Name: FedSpeak, an existing term for the deliberately vague language of central bankers.

## Current state

Originally run on roughly ten years of minutes (about 2016 to early 2026) stored in `D:\FOMC_Minutes`, an external drive that is no longer available. The 2016 start was chosen for a past research project and is not a project default.

Since version 6 the corpus is downloaded from federalreserve.gov with `fedspeak fetch` (1993 onward) and the analysis runs from VS Code with uv instead of Jupyter. Users choose keywords and date range per run.

Default keywords: uncertainty, inflation, employment, recession, tightening.

## Design decisions and reasoning

- **Frequency per 1,000 words.** Minutes vary in length, so raw counts mislead. Raw counts are still stored with a `_raw` suffix.
- **Word boundary regex.** `\b` matching avoids partial matches. Stemming (for example via nltk Porter) would also catch "uncertainties" and "inflationary" if wanted.
- **Sentiment from a context window.** For every keyword hit, take 75 words either side, score with VADER, and average per meeting. Window size is the main tunable: too narrow loses meaning, too wide dilutes the signal.
- **VADER.** Rule-based, no training or GPU, handles negation and intensifiers. Note it is tuned on social media and news style text, not central bank language, so a domain lexicon is recommended (see roadmap).
- **Rolling average of 4 meetings** overlaid on raw series to show trend without hiding meeting-to-meeting variation.
- **One trend line: the 4-meeting window, with tone pooled over mentions** (2026-11-21, superseding the EWMA decision below the same day). On the full corpus the EWMA and the 4-meeting average correlated 0.90 to 0.98 for every keyword and measure, differed by about 0.2 of the series' spread, and changed direction about as often, so a second smoother added nothing to read. The 4-meeting average is easier to explain. For tone the window now pools every mention (sum of meeting mean x mentions / mentions) instead of averaging meeting means, so a meeting with 2 mentions no longer counts as much as one with 40; this moves the line by 0.06 to 0.16 of its spread, most for tightening and uncertainty. Frequency keeps the plain mean of meeting rates (word counts per meeting are not stored). The EWMA stays as a column in `metrics.csv` and is off the charts.
- **EWMA beside the 4-meeting average, not replacing it** (2026-11-21, the user's first choice, superseded above once the mockup showed the two lines). Span 8 meetings (centre of mass 3.5 meetings back, about a year) rather than span 4 (same lag as the rolling mean, so nearly the same line) or a calendar half-life (meetings are not evenly spaced, and unscheduled meetings would count oddly). Gaps (no mentions) stay NaN but age older values; the dashboard bridges them in the EWMA line only.
- **Z-score baseline in meetings** (16, about two years, current meeting excluded) rather than calendar years, since meetings are the unit everywhere else. NaN when the baseline has no spread, rather than infinite or a floored standard deviation.
- **Percentile bootstrap intervals, minimum 3 hits.** Simple and assumption-light; a t interval would assume normal scores, which VADER's bounded, often zero scores are not. Below 3 hits there is nothing useful to resample. Seeds come from meeting, keyword and measure so intervals are stable across runs with different ranges.
- **Recursive file search** with `os.walk` because the minutes sit in year or month subfolders.
- **Empty-data guard** so a wrong path exits with a clear message instead of a crash.
- **Plain English summary** printed after the dashboard, with a how-to for the sentiment score and a snapshot of the most recent meeting, chosen over on-chart annotations because the charts were already dense.
- **Annotations removed** from the COVID shading for the same reason.
- **Episodes live in `data/events.csv`** (2026-11-22, the user's choice): the three NBER recessions plus the first hike and first cut of each cycle since 1993, 14 rows, one source per row. Recessions are shaded from the first day of the NBER peak month to the last day of the trough month. Market crises (LTCM, Lehman, taper tantrum, SVB) were left out: their dates are judgement calls.
- **Event study aligned on meeting count, measured as change from each episode's own baseline** (2026-11-22, the user's choice): offsets -8 to +8 meetings from the first meeting on or after the event, and `change` = value minus the mean of the 8 meetings before (tone pooled over mentions, as the trend line). Meeting count matches every other window in the project; the per-episode baseline removes 30 years of drift so episodes share a zero. A baseline needs values in at least 4 of the 8 meetings, otherwise NaN.
- **Pinning allows one day of slack** (2026-11-22): 8 two-day meetings before 2000 are dated in the manifest by their first day, because the Fed's own file name uses it (for example 19990629.htm for the June 29-30, 1999 meeting). Without slack the June 1999 hike, decided on the 30th, would pin to the August meeting. Renaming those files was not done: it touches the committed text and the date parser for little gain.
- **Static web page as the front end** (2026-11-23, the user's choice over Streamlit and Dash): `src/fedspeak/web/` holds a plain HTML, CSS and JavaScript port of the claude.ai mockup, no framework and no scripts from the network. `fedspeak export` (and every run) writes it with `data.js` to `output/site/`; the data loads as a script, not with fetch(), so `index.html` opens straight from disk. The page only draws: every number comes from `metrics.csv`, `hits.csv` and `event_study.csv`, and keywords, measures and event kinds all come from the data. Limit: a keyword not in `KEYWORDS` needs a local run and export; the page cannot run the pipeline. The Plotly dashboard stays for now.
- **Year labels** added to panels 1 and 2 so the timeframe is readable without hovering, then **spacing increased** (0.06 to 0.12, height 950 to 1100) after labels overlapped subplot titles.

## Dynamic behavior

Changing `KEYWORDS` updates frequency, sentiment and all three chart panels on the next run. Recession shading comes from `data/events.csv` (2026-11-22); nothing else in the charts is hardcoded to a period. There is no UI, so changing keywords means editing the list and rerunning.

## Known issues

1. Fixed in version 6: snippets are printed for every keyword in `KEYWORDS`.
2. Fixed 2026-11-22: recession shading comes from `data/events.csv`, which also holds the first hikes and cuts used by the event study.
11. Eight meetings from 1995 to 1999 are dated by their first day, not their last (the Fed's file names), against the naming rule in CLAUDE.md. Harmless so far; the event study pins with one day of slack because of it.
3. Fixed in version 6: sentiment is NaN when a keyword has no mentions, and the dashboard leaves gaps. Across 270 meetings this removed fake 0.000 "neutral" scores from 191 meetings for "recession", 59 for "tightening" and 13 for "uncertainty". The `_sentiment_n` column could still drive marker size or filtering.
4. Fixed in version 6: the summary now describes the 4-meeting average as about six months.
5. Partly fixed in version 6: a Fed word list adjusts VADER (see Fed vocabulary for VADER above). "tightening" and "accommodative" were deliberately left unscored, since their tone depends on context. Sentence constructions a word list cannot read remain.
6. Fixed in version 6: `match.find_hits` handles multi-word keywords, and frequency and sentiment share it.
7. Fixed in version 6: unused `import nltk` removed.
8. Fixed in version 6: each hit stores its full context and score; `export_snippets` uses the stored score.
9. Fixed in version 6: text is extracted once into `data/text/` and the analysis reads those files.
10. Dashboard has a long, dense legend and many overlapping lines. A keyword selector or small multiples may read better as keyword count grows.

## Verification findings

### 1.1 Text extraction, PDF vs HTML (2026-11-08)

Run with `fedspeak verify` on the 152 meetings that have both versions (mid-2007 onward). Results in `output/verify/pdf_vs_html.csv`.

**PDF extraction is unreliable for 2008 to 2024.**
- Those PDFs use a two-column layout. pdfplumber reads across both columns line by line, splicing unrelated passages together. Example from June 2019: "the eligibility of counterparties in weak fi- could be an important factor determining whether a fa- nancial condition". Page headers come out garbled ("M__in_u_t_es_ _o_f") and attendance-list names land mid-sentence.
- Median 130 to 240 words per meeting are split across line breaks ("tight- ening"), so keywords inside them are missed.
- On average 3 of the 5 default keywords get a different count from the HTML in each meeting.
- Context windows built from this text mix two unrelated passages, so sentiment scores for these years in the original version of the tool are not trustworthy.

**PDFs before mid-2020 include the Summary of Economic Projections; the HTML does not.** The PDF for an SEP meeting has 5,000 to 7,000 extra words of projections narrative and tables. This accounts for most of the "uncertainty" gap (2,216 mentions in PDFs vs 890 in HTML; 1,398 of the difference is in those meetings). From late 2020 neither version includes it. Mixing the two would make frequency jump up and down with the SEP schedule for reasons unrelated to the minutes themselves.

**HTML extraction agrees with clean PDFs.** In 2025 and 2026 the Fed's PDFs are single-column. There, PDF and HTML keyword counts match exactly in every meeting for all five keywords, an independent check that the HTML extractor captures the minutes text correctly.

**HTML issues found and fixed** (each has a test in `tests/test_extract_html.py`):
- Content block differs by site era (`#article`, `#leftText`, `#content`, or the whole page for 1996 to 2007).
- 1990s pages repeat "[Return to top]" after every section; cutting at the first one lost up to 90 percent of a meeting (1996-11-13 kept 539 of 4,800 words).
- Site footers vary ("FOMC Home | Monetary policy", "Last update:") and are cut only at the end of the page.
- Many older pages declare no character encoding and automatic detection can choose the wrong one. Decoding is now fixed: UTF-8, else Windows-1252 (12 pages).
- 26 pages from 1999 to 2007 contain broken characters (U+FFFD) in the Fed's own files, usually lost apostrophes. Restored as apostrophes between letters, otherwise spaces.
- Soft hyphens inside words in 2016 to 2024 pages ("al­though") split words for matching. Removed for all text, along with zero-width joiners; non-breaking hyphens become ordinary hyphens.

### 1.2 Shared matcher (2026-11-08)

Before: `count_keywords` used `\b` regex on the whole text, while `keyword_sentiment` stripped non-letters from each token and compared it to the keyword. Sentiment therefore missed dash-joined forms ("inflation—as"), possessives ("inflation's"), hyphenated compounds and every multi-word keyword. Across all 270 meetings, sentiment was built on fewer hits than frequency in 175 meetings for "inflation" and 98 for "employment"; 18 percent of "recession" mentions never reached a sentiment score.

After: `match.find_hits` is the only matcher. Frequency counts are unchanged; sentiment hit counts now equal them in every meeting, and the pipeline raises an error if they ever differ. Mean change in per-meeting sentiment was small (0.001 to 0.025 by keyword), but individual meetings moved by up to 0.77 ("recession", a meeting whose only mentions were "pre-recession").

Decision, hyphenated compounds (2026-11-08): keywords inside hyphenated compounds are not counted, because most compounds name a security, a statistic or a time period rather than discuss the topic, and counting them inflates hits. Most common in the corpus: "Treasury Inflation-Protected Securities" (102, a bond name), "employment-to-population ratio" (100, a statistic), "inflation-indexed" (38), "pre-recession" (23, a time reference). Exception: "maximum-employment" (82) still counts, as mandate language. Settings: `MATCH_HYPHENATED = False`, `HYPHENATED_EXCEPTIONS = ["maximum-employment"]`. Double hyphens ("inflation--which") are typed dashes, not compounds, and still count.

Effect across 270 meetings: inflation 12,474 to 12,312 hits (minus 1.3 percent), employment 2,830 to 2,724 (minus 3.7 percent), recession 151 to 125 (minus 17.2 percent); uncertainty and tightening unchanged. This is a deliberate change in what the frequency series measures, so results from before this decision are not directly comparable.

### 1.3 Hit records (2026-11-08)

`output/hits.csv` has one row per keyword hit (17,153 across 270 meetings with the default keywords): meeting, keyword, exact matched text, character offsets, word span, words actually taken left and right, overlap with the previous hit's window, the full scored context and its score. Per-meeting counts and average sentiment in `fomc_analysis.csv` are reproduced exactly from these rows (tested).

What the records show about the 75-word window:
- Overlap is the norm. 84 percent of hits share words with the previous hit's window, median 127 of 151 words. Dense passages are scored many times over, so they dominate a meeting's average.
- The window picks up tone from neighbouring sentences. December 2020 "uncertainty" averaged +0.69. Four of its seven hits are genuinely positive ("reduced uncertainty following the U.S. election", "favorable news on COVID-19 vaccines"), but "Participants continued to see the uncertainty surrounding the economic outlook as elevated" also scored +0.876. Among the most positive "uncertainty" hits overall is "a major source of uncertainty in the outlook" (+0.986, September 2003).
- Only 19 hits have a window cut short by the start or end of a document.

These findings are the evidence for plan 1.6 (sentence-based scoring).

### 1.4 Zero mentions (2026-11-08)

Sentiment is now NaN when a keyword is not mentioned. With the default keywords this removed fake 0.000 "neutral" scores from 191 of 270 meetings for "recession", 59 for "tightening" and 13 for "uncertainty".

### 1.6 Window vs sentence context (2026-11-08)

`fedspeak verify context` scores all 17,153 hits three ways. Results in `output/verify/context_modes.csv`.

| | 75-word window | Sentence | Sentence plus one each side |
|---|---|---|---|
| Median words scored | 151 | 32 | 91 |
| Hits overlapping previous context | 84% | 27% (same sentence only) | 72% |
| Tone positive / neutral / negative | 72% / 2% / 26% | 47% / 20% / 33% | 66% / 4% / 30% |
| Scores at or beyond plus or minus 0.9 | 22% | 1% | 9% |
| Same tone label as window | | 55% | 80% |

Per-meeting averages correlate with the window at 0.48 to 0.72 (sentence) and 0.81 to 0.92 (sentence plus one), by keyword.

Reading: VADER's compound score saturates on long passages, so the window labels almost nothing neutral and pushes a fifth of hits to the extremes. Sentence scoring fixes the clearest failures: "Participants continued to see the uncertainty surrounding the economic outlook as elevated" moves from +0.876 to -0.340; three separate "major source of uncertainty in the outlook" sentences move to -0.19, -0.67 and -0.73 (window: +0.99, -0.97, +0.91). Sentence scoring still inherits VADER's general vocabulary, for example "inflation ... still were low" reads negative because "low" is a negative word in general English (known issue: finance lexicon).

The sentence splitter (`sentiment.sentence_spans`) handles titles, initials, "U.S.", "a.m." and similar; 61,612 sentences, median 26 words. A few attendance lists and tables form very long sentences (up to 1,039 words); keyword hits there are rare.

Decision (2026-11-08): default `CONTEXT_MODE` is now "sentence", on the corpus evidence above. The user chose not to label the audit first; the audit page remains available as a later confirmation (`fedspeak audit`, then `--labels`). The window stays available as a setting.

Effect on corpus averages (mean of per-meeting sentiment, window to sentence): uncertainty +0.27 to -0.16, recession +0.03 to -0.31, inflation +0.39 to +0.09, employment +0.41 to +0.20, tightening +0.43 to +0.13. Under the window, "uncertainty" and "recession" read as positive or neutral on average, which the text does not support. Results from before this change are not comparable.

Remaining weakness: VADER's general vocabulary. "Subject to substantial uncertainty" scored +0.96 because the same sentence contains "dissipate" and "increasing"; "inflation ... still were low" reads negative. Next step on the roadmap: a Fed-specific lexicon or Loughran-McDonald comparison.

### Fed vocabulary for VADER (2026-11-08)

Method: counted every VADER lexicon word in the 17,153 keyword sentences and ranked by total pull (count times valence). The top of that list showed systematic misreadings, which `data/lexicon/fed_vader_overrides.csv` corrects. Each row has the new valence, VADER's original, a category and a reason.

- Finance nouns VADER treats as emotion are set to no tone: interest (+2.0, "interest rates"), energy, crude (-2.7, "crude oil"), credit, securities, asset(s), treasury, united ("United States").
- Topic and procedural words: growth (+1.6; "growth slowed" is not positive, the modifier carries tone), demand, agreed, commitment, lags, well.
- Direction words whose tone depends on the subject: increase(d), low, lower, lowest. VADER was inconsistent here: "increase" +1.3 but "rise" and "decline" unscored, so "inflation increased" read positive and "inflation rose" neutral.
- Fed terms VADER lacks, added with moderate values: elevated (-0.8, 1,017 uses), deterioration and deteriorated (-1.5), unanchored (-1.5), anchored (+0.8), headwinds (-1.0), tailwinds (+1.0), resilient and resilience (+1.2).
- Left unscored on purpose because their tone depends on what they describe: subdued, moderate, firming, upside, slack, transitory, persistent, accommodative, restrictive.

Keyword self-exclusion (`EXCLUDE_KEYWORD_FROM_SCORE = True`): VADER scores "uncertainty" -1.4, "recession" -1.8 and "unemployment" -1.9, so every sentence about those topics started negative before any surrounding language counted. The hit's own keyword is now removed from the lexicon when scoring its sentence; other keywords in the sentence still count. This changes what the sentiment of a keyword means: it is now the tone of the language around the word ("reduced uncertainty" positive, "elevated uncertainty" negative), consistent with the project's definition. It can be switched off.

Effect on all hits (sentence mode; mean score, then positive / neutral / negative share):

| | Plain VADER | Fed words | Fed words and self-exclusion |
|---|---|---|---|
| uncertainty | -0.19, 27/5/69% | -0.34, 15/4/82% | -0.04, 33/23/44% |
| inflation | +0.09, 47/21/32% | +0.00, 33/34/33% | +0.00, 33/34/33% |
| employment | +0.21, 55/23/22% | +0.12, 44/32/24% | +0.12, 44/32/24% |
| recession | -0.33, 22/2/77% | -0.45, 12/2/86% | -0.13, 30/16/54% |
| tightening | +0.11, 51/17/31% | -0.02, 33/30/37% | -0.02, 33/30/37% |
| all hits | +0.09, 47/20/33% | -0.01, 33/31/36% | +0.02, 35/33/33% |

25 percent of hits changed tone label. Spot checks: descriptive and procedural sentences now read neutral; "elevated" and "upside risks" language reads negative; "inflation ... still were low" is no longer negative.

Limits a word list cannot fix: "How soon the gloom ... would dissipate was subject to substantial uncertainty" still scores +0.92 (from "pickup", "profits"); "a major source of uncertainty ... the strength of such investment" scores +0.23 once the keyword is excluded. The Statement on Longer-Run Goals, repeated in minutes since 2012, contributes the same boilerplate sentences each year. Loughran-McDonald (a finance dictionary) is free for academic research but needs a license for commercial use (sraf.nd.edu, checked 2026-11-08) and is not included.

### Loughran-McDonald measures (2026-11-08)

Added as a second, standard measure alongside Fed-adjusted VADER. Word lists are used unmodified so results stay comparable with the finance literature. Terms (sraf.nd.edu): free for academic research, commercial use needs a license; the user's work is non-commercial for now. The file is not committed (redistribution is not addressed); it sits in `data/lexicon/external/` and the pipeline runs without it.

Per hit: LM positive, negative and uncertainty word counts in the hit's sentence (keyword excluded) and net tone (positive - negative) / (positive + negative). Per meeting: `<kw>_lm_tone`, `<kw>_lm_uncertainty`, and whole-document rates per 1,000 words (`doc_lm_positive`, `doc_lm_negative`, `doc_lm_uncertainty`, `doc_lm_tone`).

How LM reads Fed vocabulary: it already treats "crude", "low", "increase", "growth" and "inflation" as neutral, but it was built from corporate filings, so it marks "easing" and "tightening" negative and lacks "elevated", "headwinds" and "anchored".

First results:
- Per hit, LM and Fed-adjusted VADER correlate at 0.48 and give the same tone label 54 percent of the time; 46 percent of hit sentences contain no LM tone words. Per meeting, correlation by keyword is 0.42 to 0.63. They measure different things and should be read side by side, not averaged.
- Whole-document LM tone is most negative in 2001 (-0.48), 2007 (-0.40) and 2008 (-0.62); negative words peak at 30.2 per 1,000 in 2001 and 27.7 in 2008. This matches the recessions and is a basic validity check.
- LM uncertainty peaks in 2007 (20.1 per 1,000) but is lowest in 2020 to 2023 (about 14). The uncertainty list includes hedging words ("may", "could", "depend"), so it tracks drafting style as well as uncertainty. Treat it with caution and read the text behind any movement.

### Clause scoring at contrast words (2026-11-09)

Problem: a sentence such as "Inflation remained subdued, but growth was disappointing" gives "inflation" the tone of the other half. `CONTEXT_MODE = "clause"` splits the hit's sentence at contrast words and scores only the keyword's clause, leaving the contrast word out (VADER weights everything after a leading "but" by 1.5).

Rules were set from a sample of 20 meetings (1,264 hits; 24 percent of keyword sentences contain a contrast word):
- "However" opened the sentence in 53 of 85 cases and "nonetheless" and "nevertheless" nearly always do. There they refer back to the previous sentence, so they do not split. "however" splits only after a semicolon.
- "yet" was a time word in every case ("not yet", "yet to be realized") and never splits.
- "while" splits after a comma or semicolon or at the start of a sentence. Without a comma it usually means "at the same time" ("depreciated against the yen while depreciating against the Canadian dollar"). Also excluded: "while" followed by an -ing word, and "a while".
- "though" splits after a comma or semicolon, except ", though," (an adverb: "Others, though, saw") and short asides closed by a comma within three words ("the probability, though minor, of a fall").
- "but" splits after a comma, semicolon or dash, not in "modest but rising" or "but also".
- A sentence opening with "Although", "Though", "Whereas" or "While" is cut at the first comma.
- A clause with fewer than three words besides the keyword falls back to the whole sentence.

Corpus results (17,153 hits, Fed-adjusted VADER, keyword excluded; `fedspeak verify context`):
- 2,423 hits (14 percent) are split: but 883, while 762, although 532, though 160, however 54, others under 20.
- Median words scored: 29 (sentence 32). Tone positive / neutral / negative: 33 / 35 / 32 percent (sentence 35 / 33 / 33).
- Of split hits, 72 percent keep the same tone label. Most changes go to neutral (314 positive and 219 negative become neutral); 119 flip sign.
- Mean score of split hits, sentence to clause: uncertainty +0.08 to +0.02, inflation +0.04 to +0.03, employment +0.06 to +0.08, recession -0.31 to -0.14 (20 hits), tightening unchanged.
- Per-meeting averages correlate with sentence mode at 0.93 to 0.98 by keyword; the largest single meeting shift is 0.83.

Spot checks (random sample of 15 split hits): most clauses are the right unit. "Recent developments had increased ... uncertainties ..., most members felt the risks continued to point toward rising inflation" moves from -0.67 to -0.27 once the uncertainty clause is dropped; "substantial uncertainty surrounded the outlook ... inflation", previously +0.15 from the clause before "however", now reads -0.38.

Known limits:
- A pronoun carries the keyword into the next clause: "Although inflation had moderated ..., it remained well above the Committee's goal" scores only "inflation had moderated" (0.00) and loses the main point.
- Elliptical clauses: "expect inflation to remain low ..., but to rise to 2 percent" keeps only the first half for "inflation".
- A sentence-initial clause with its own comma is cut too early ("Although energy prices, which are volatile, rose, ...").
- Shorter clauses contain fewer tone words, so more hits read neutral. Part of that is correct (the tone belonged to the other clause), part is VADER missing words ("concerns ... had increased appreciably" scores 0.00).

Decision (2026-11-09): default `CONTEXT_MODE` is now "clause", on the corpus evidence and spot checks above, again without audit labels (`fedspeak audit` shows the clause score beside the others for a later check). "sentence" stays available as a setting.

Effect on corpus averages (mean of per-meeting sentiment, sentence to clause; Fed-adjusted VADER): uncertainty -0.014 to -0.030, inflation +0.003 to +0.001, employment +0.103 to +0.104, recession -0.107 to -0.075, tightening -0.012 to -0.009. Loughran-McDonald net tone moves by at most 0.03 (tightening -0.34 to -0.30). Largest single-meeting shifts: recession 0.83, uncertainty 0.45, tightening 0.44. Frequency is unchanged. The change is small on average and concentrated in individual meetings, so results from before it are broadly but not exactly comparable.

### Stance model, FOMC-RoBERTa (2026-11-12; access 2026-11-20, not yet run on the corpus)

Why: VADER and Loughran-McDonald measure tone, not policy direction. "Inflation remained elevated" is negative in tone and hawkish in stance; a dictionary cannot tell those apart. A model fine-tuned on FOMC text can.

Model and attribution: `gtfintechlab/FOMC-RoBERTa`, Financial Services Innovation Lab, Georgia Tech; Shah, Paturi and Chava, "Trillion Dollar Words: A New Financial Dataset, Task & Market Analysis", ACL 2023 (https://aclanthology.org/2023.acl-long.368). Model, data and code are CC BY-NC 4.0: non-commercial use with attribution, which matches how the project is used now. Recheck if that changes. Access is gated and reviewed by the authors; the user requested access on 2026-11-12 (reviews happen about every 14 days).

Decisions (2026-11-12):
- CUDA build of torch, as an optional extra, so a plain `uv sync` stays light. The laptop's RTX 4050 (6 GB, driver CUDA 12.9) runs the model at half precision.
- Scope: per-hit stance and the whole-meeting index.
- Dashboard: `"stance"` as a `DASHBOARD_SENTIMENT` option and a fourth panel for the index. The user left the panel choice to Claude; the index is keyword-free, so it has no place in the per-keyword sentiment panel, and the plan's validity check (hawkish around 1994, 2004 to 2006 and 2022, dovish in 2001, 2008 and 2020) needs it on the timeline. The panel appears only when the index is in the results, so the three-panel layout settings are unchanged; with four panels the figure is 1450 high with spacing 0.09, about the same gap in pixels as before.
- Input: the same clause VADER scores, keyword kept in (the model needs the whole clause). The document index uses every sentence from `sentiment.sentence_spans`, labelled by the most likely class.
- Cache keyed by a hash of model, revision and text in `output/stance_cache.sqlite`. Only the small model config is fetched at startup, to confirm access; the weights load only when some text is not cached.

Access granted 2026-11-20. Revision pinned to `1c0e40cc6f364fe60f92482ffa496f65647f4a34` (main as of 2026-11-03); weights cached locally and the smoke test passes on the RTX 4050. Not yet run on the corpus: the blind eval set comes first (below).

Paper facts, confirmed 2026-11-20 from the paper text (arXiv 2305.07972):
- Training data: minutes and speeches released 1996-01-01 to 2022-10-15, press conferences 2011 to 2022. Our 1993 to 1995 meetings and anything released after 2022-10-15 are outside that range. Clauses from inside it may be in the model's own training set, which would flatter in-period accuracy; the annotated sets are public on the authors' GitHub, so overlap with our eval clauses can be checked.
- Labelled sentences were first filtered to those holding a word from the Gorodnichenko et al. dictionary (inflation, employment, unemployment, growth, interest rate, price, demand and others). "Inflation" and "employment" are in that list; "uncertainty", "recession" and "tightening" are not, so clauses for those keywords may sit further from what the model was trained on. Report eval results by keyword as well as by era.
- Reported score is **weighted** F1, averaged over three seeds, not macro-F1. RoBERTa-large: 0.7128 on split minutes sentences, 0.7113 on all split data, 0.7114 on a time-based test (train 1996 to 2019, test 2020 to 2022).
- Sentence splitting: at "but", "however", "even though", "although", "while" and ";", kept only when each part holds a dictionary word. Close to our clause mode but not identical (we also split at "though" and do not require a dictionary word on each side).
- Document measure: (hawkish - dovish) / total counts only the **filtered** sentences, not every sentence. Our `document_index` first divided by all sentences, so neutral boilerplate pulled it toward zero. Decided 2026-11-20 to follow the paper (plan section 4, decisions), and done the same day: `stance.PAPER_FILTER_TERMS` holds panels A1 and B1, and only sentences passing `in_paper_filter` are classified and counted (`doc_stance_sentences`; `doc_stance_all_sentences` keeps the total).
- Filter matching copies the authors' code (`code_model/rule_based.py` in their GitHub repo): a plain substring test on lowercased text, `any(word in s.lower() for word in A1)`. So "prices", "inflationary" and "unemployment" match, but "federal funds rate" does not match "fund rate". Kept as written to reproduce the paper's measure. On our corpus the filter keeps 27,748 of 61,612 sentences (45 percent; 43 to 48 percent in every decade). 1,792 sentences mention the funds rate and no other filter term, and are left out.
- Annotation guide (Table 10) is summarized on the labelling page.

### Stance eval set (2026-11-20)

`uv run fedspeak audit --stance` draws `data/eval/stance_sample.csv` once (seed 2026) and writes `output/audit/stance.html`. 158 clauses: 8 per keyword and decade (1990s to 2020s), except 6 for "recession" in the 1990s, which is every 1990s mention. 60 dev, 98 test, assigned within each stratum. Each clause is exactly the text the pipeline sends to the model; repeated clauses are kept once. The page is blind: no dates, source links or model output, items shuffled, opaque ids. Labels: hawkish, dovish, neutral or unclear. The sample is committed and reused on every later build, so it cannot drift if the corpus or matcher changes; labels go to `data/eval/stance_labels.csv`, also committed.

### Section 2 metrics on the full corpus (2026-11-21)

- 4,320 metric rows (frequency, VADER and LM for five keywords, plus document LM tone; stance absent until the model runs).
- 823 of 1,350 VADER meeting points have an interval; the rest have under 3 hits. Median interval width is 0.36 on the -1 to +1 scale, so a single meeting's sentiment is much less certain than the chart line suggests. Small-n intervals are also too narrow (a bootstrap cannot see spread the sample lacks); read them with `n`.
- Largest frequency z-scores: recession 2022-07-27 (12.4) and 2001-12-11 (8.5), tightening 2022-05-04 (8.3), employment 2010-08-10 (5.9), uncertainty 2025-03-19 (5.5). These match known episodes, a first sanity check.
- Pooled trend intervals (`trend_ci_low`, `trend_ci_high`, bootstrap of every hit in the 4-meeting window): 1,122 of 1,350 tone points have one, against 823 for single meetings. Median width 0.27 against 0.36 for VADER, 0.46 against 0.64 for LM.
- Limitation: for sparse words the baseline spread is tiny, so one or two mentions give very large z-scores (recession at 12.4 from 2 hits). Treat z as a ranking of unusual meetings, not a probability. A count-based alternative (Poisson surprise) is possible if this misleads.

### Event study on the full corpus (2026-11-22)

- 3,808 rows in `output/event_study.csv`; all 14 events fall inside the corpus. Rate turns pin to their own meeting (lag 0, or -1 for June 1999). The January 2001 cut was decided on a conference call and pins to the 2001-01-31 meeting (28 days); the recessions pin 10 to 43 days after the NBER peak month starts (COVID to the 2020-03-15 unscheduled meeting).
- Frequency has a clear shape. Around recessions "inflation" falls by 2.3 mentions per 1,000 words in meetings 0 to +2 and stays down. After first hikes "inflation" rises (+0.7, then +1.1 by +3 to +8) and "employment" falls (-0.7). After first cuts the reverse: "inflation" and "tightening" fall, "uncertainty" rises (+0.4 by +3 to +8).
- Tone barely moves and episodes disagree. Most VADER changes are within 0.1 to 0.3 and switch sign between episodes of the same kind; "employment" tone drops about 0.14 around recessions, the most consistent result. With 3 to 6 episodes per kind, read the average as a description, not a test.
- "recession" is too sparse before most events for a tone baseline: 19 percent of VADER and 15 percent of LM rows have none, and before first cuts no episode has one.

## Yield test memo: development period (plan section 5, step 6, 2026-12-04)

**Question.** When the FOMC minutes come out, does the change in their tone move the 2-year Treasury yield that day? Tone is document Loughran-McDonald net tone, compared with the previous release. Development period: 96 releases from 2005 to 2016, 95 tone changes. Releases from 2017 are held out and have not been run.

**Answer for development: no.** The pre-registered main test fails. A later effect, five trading days after the release, appeared that nobody predicted. It is recorded as a lead for the held-out run, not as a finding.

| Step | What it asks | 2-year result | Effect per SD of tone change | Verdict |
|---|---|---|---|---|
| 1 | Do release days move more than other days? | 3.69 bp against 3.05 bp mean absolute change, p = 0.053 | | fail, narrowly |
| 2 | Does the tone change predict the release-day change? (main test) | b = -0.22, p = 0.52 | -0.03 bp | fail: wrong sign |
| 3 | Is anything visible before the release? | no pre-release day flagged (smallest p 0.20) | | pass |
| 3 | Unplanned: day +5 | b = +9.95, p = 0.002 | +1.37 bp | lead only |
| 4 | Drift over days +1 to +5, as a trade at 0.5 bp per round trip | b = +12.09, p = 0.034; net +1.5 bp per trade, hit rate 58% | +1.67 bp | reported, no pass mark |
| 5 | FRED against the Board's H.15 | identical on every day | | pass |

The 10-year (secondary) agrees: nothing on release day (p = 0.41), the same day +5 effect (p = 0.005), drift p = 0.055.

**What the numbers mean.**

- On release day, a one-SD change in tone goes with a 2-year move of 0.03 bp. Release days move about 3.7 bp on average, so tone explains none of it.
- The day +5 effect is about 1.4 bp per SD. It is real enough to survive a Bonferroni correction across the ten placebo days and dropping the five most influential releases. But it is one day out of ten, there is no reason it should be the fifth day rather than the first, and it lives entirely in 2005 to 2010 (t 4.3) and not in 2011 to 2016 (t -0.7), when the 2-year sat near zero.
- The drift trade is the day +5 effect again. Days +1 to +4 alone earn +0.3 bp per trade (t 0.3). On the development evidence the trade is not worth taking.

**Caveats.**

- The minutes come out at 2 pm Eastern. A close-to-close change includes everything else that happened that day, which dilutes the minutes.
- Daily data cannot show a profit an intraday trader could capture.
- The samples are small: 95 development releases and about 80 held out. Intervals are wide.
- LM net tone counts positive against negative words. It does not measure hawkish against dovish, which is what should move rates. The stance index is the natural second signal, once stance labels exist.
- DGS2 is a constant-maturity yield, not a traded bond, so the trade's P&L is in bp of yield, not dollars. The 0.5 bp cost comes from 2018 interdealer spreads; 2008 and non-dealers paid more.
- Development was looked at five times (the run log), always on steps fixed in advance. The day +5 result came from looking, which is why only the held-out period can test it.

**Decision for the held-out run.** Run it once, unchanged, with every setting as committed (dfb79b2), and report whatever it shows:

1. Main test, step 2, on held-out releases. It already failed in development, so the held-out result cannot rescue it. It is reported for completeness.
2. The day +5 prediction (plan section 5, added 2026-12-04): 2-year b > 0 with one-sided p < 0.10. If it fails, the development result was noise or belonged to 2005 to 2010.
3. Steps 1, 3 and 4 on held-out releases, reported without new pass marks.

Not added before the held-out run: the control for same-day economic data releases (plan decision 3). It was planned for "after the first results", but adding it now would change the test after seeing development data. It belongs in a second pass, with the stance index, on a new pre-registration.

## Yield test: held-out result (2026-12-05)

Run once, settings as committed at dfb79b2. 79 releases, 2017-01-04 to 2026-10-07 (the latest meeting in `data/text/` is 2026-09-16), 79 tone changes.

**Answer: no, in either period.** Every 2-year measure in the held-out period has the wrong sign or no effect.

| Test | 2-year | 10-year (no pass mark) | Verdict |
|---|---|---|---|
| Step 1: release days against other days | 3.03 bp against 3.58 bp, p = 0.90 | 3.68 against 4.04, p = 0.82 | release days move less, not more |
| Step 2 (main test) | b = -4.83 (t -0.70), -0.66 bp per SD, p = 0.88 | b = -3.07, p = 0.78 | fail: wrong sign, as in development |
| Day +5 prediction | b = -3.85 (t -1.07), -0.52 bp per SD, p = 0.83 | b = -2.91, p = 0.74 | fail: wrong sign |
| Step 3 placebos | no pre-release day flagged; smallest p 0.06 (day +4) | day -5 flagged (p = 0.049, against day 0 p = 0.78); day +4 p = 0.03 | no pattern |
| Step 4 drift and trade | b = -3.60, p = 0.66; net -1.46 bp per trade (t -1.19), hit rate 43% | b = -10.35, p = 0.85; net -2.21 bp | the trade loses money |

**Reading.**

- The day +5 effect was noise, or belonged to 2005 to 2010, as the development memo warned. The pre-registered "wrong if" (held-out b <= 0) is met.
- Document LM net tone changes do not move Treasury yields at daily frequency in either period. That closes the question for LM tone; any further try (stance index, intraday data, controls for same-day data releases) needs a new pre-registration.
- The 10-year day -5 flag is on the secondary series, against a day 0 with no effect, and is one of 20 placebo tests (about one expected below 0.05 by chance). It does not count against the minutes and does not suggest anything.

## Yield test run log (plan section 5)

One line every time a pre-registered step runs on the real data, so the number of looks is on record. "Changes since last run" names any code, data or setting change that could affect a result. The held-out period runs once; a second held-out line would need a stated reason.

| Date | Step | Period | Result | Changes since last run |
|---|---|---|---|---|
| 2026-12-04 | 1: release-day volatility | development | 2-year p = 0.053, fail; 10-year p = 0.44 | first run |
| 2026-12-04 | 2: tone change against release-day change | development | 2-year b = -0.22, p = 0.52, fail; 10-year b = +0.95, p = 0.41 | step 2 code added; nothing in step 1 or the data changed |
| 2026-12-04 | 3: placebo days -5 to +5 | development | no pre-release day flagged (2-year: smallest pre-release p = 0.20, day -2); day +5 p = 0.002 (2-year) and 0.005 (10-year), unplanned | step 3 code added; flag rule written into the plan before the run; steps 1 and 2 and the data unchanged (same numbers) |
| 2026-12-04 | 4: drift days +1 to +5, as a trade | development | 2-year b = +12.09, p = 0.034; trade net +1.51 bp per trade (t 1.73), hit rate 58%; 10-year b = +15.91, p = 0.055 | step 4 code added; step 2 test moved into a shared helper (`_slope_test`), steps 1 to 3 reran with the same numbers; cost 0.5 bp sourced (session log); data unchanged |
| 2026-12-04 | 5: FRED against the Board's H.15 download | all 8,850 days in the FRED file (1993-01-01 to 2026-12-03), both series | identical: 8,485 values per series match exactly, the 365 holidays are blank in both; pass | step 5 code added (`fedspeak market check`); steps 1 to 4 and the data unchanged |
| 2026-12-05 | held-out run: steps 1 to 4 and the day +5 prediction | held out (79 releases, 2017-01-04 to 2026-10-07) | main test 2-year b = -4.83, p = 0.88, fail; day +5 2-year b = -3.85, p = 0.83, fail; step 1 p = 0.90; drift b = -3.60, p = 0.66, trade net -1.46 bp per trade | none since dfb79b2 (code and data unchanged; `output/fomc_analysis.csv` rebuilt 2026-12-05, so the run first reran development steps 2 to 4 as a guard and got the memo's numbers exactly); run from a script calling the `market.py` functions with `allow_holdout=True`, no code change |

## Session log

### 2026-12-04

- Yield test planned and pre-registered (`docs/plan.md` section 5): does the change in document LM tone between minutes releases move the 2-year Treasury yield on release day? Development period releases 2005 to 2016, held out from 2017. This is labelling option 4 and the lead/lag item of section 2.
- FRED's public CSV stalled for requests sent with the project's User-Agent and answered requests' own default, so `market.fetch_yields` uses a plain session.
- Step 1 result (development, 96 releases, 2,811 other trading days, FOMC decision days left out, 10,000 permutations, seed 2026):
  - 2-year: mean absolute change 3.69 bp on release days against 3.05 bp on other days (ratio 1.21, medians 3.0 against 2.0), permutation p = 0.053. **Fails the pre-registered pass mark of p < 0.05, narrowly.** Left as a fail; the mark is not moved.
  - 10-year: 4.39 against 4.33 bp, p = 0.44. No sign of extra movement.
  - Reading: the minutes carry at most modest news for the 2-year yield at daily frequency, and none visible for the 10-year. Close-to-close changes mix in the whole day's news, which dilutes a 2 pm release. Steps 2 to 4 still run as planned, reported as unlikely to find a strong effect.
- Step 2 result (development, 95 tone changes: the first of the 96 releases is only a baseline; HC3 errors; 10,000 shuffles of tone changes across releases, seed 2026):
  - 2-year: b = -0.22 bp per unit of LM net tone (HC3 se 3.53, t -0.06), R2 0.000; -0.03 bp per standard deviation of tone change (0.138). One-sided permutation p = 0.52. **Fails: b has the wrong sign and p is far above 0.05.** By the pre-registered rule this is "no effect at daily frequency".
  - 10-year (secondary): b = +0.95 (se 3.62), +0.13 bp per SD, p = 0.41. Nothing.
  - Reading: the change in document LM tone does not predict the release-day yield change. With step 1 near the line, release days move a little more than other days, but not in the direction LM tone points. Likely reasons, not tested: LM net tone measures positive against negative words, not hawkish against dovish, so it may be the wrong signal for rates (the stance index is the natural second pass, after labels); and close-to-close changes dilute a 2 pm release.
  - The held-out period has not been run. Plan: it runs once after steps 3 to 5, reported whatever it shows, though a development fail already settles the main question.
- Step 3 result (development, 95 tone changes per day, same regression and permutations as step 2 on each trading day from -5 to +5). Before the run, the plan's "as strong as day 0" was made precise: a pre-release day with p < 0.05, p no larger than day 0's and an effect per SD at least day 0's in size.
  - Pre-release days: nothing. 2-year p from 0.20 (day -2, +0.37 bp per SD) to 0.82; 10-year smallest p 0.088 (day -2). No day flagged. With day 0 already a fail, the placebo has no result to undo; it confirms that nothing in the tone change is anticipated by the market either.
  - Days +1 to +4: nothing (2-year p 0.31 to 0.67).
  - **Day +5, unplanned:** 2-year b = +9.95 (HC3 se 2.87), +1.37 bp per SD, p = 0.0016; 10-year b = +10.05 (se 3.53), +1.38 bp per SD, p = 0.0049. Right sign, and the 2-year p would survive a Bonferroni correction across the ten placebo days (0.005).
  - Checks on day +5 (exploratory, run once after seeing it, not committed code): rank correlation 0.33; the slope stays positive dropping the 1, 3 and 5 most influential releases (b 9.7, 7.8, 6.0; t 3.0, 2.6, 2.2); no day +5 falls on an FOMC decision day; mostly Wednesdays (62 of 95). It is all in 2005 to 2010 (47 releases, b = +18.2, t 4.3) and absent in 2011 to 2016 (48 releases, b = -1.6, t -0.7), when the 2-year yield sat near the zero bound. Several of the largest points are crisis dates (2007-02-28, 2007-07-26, 2007-11-28).
  - Reading: one day out of ten, no story for why the fifth day and not the first to fourth, and confined to one half of the sample. Treat it as a lead, not a finding. Step 4's pre-registered drift (days +1 to +5 cumulative) will include it, so step 4 should be read with this in mind. It was written into `docs/plan.md` section 5 as a secondary held-out prediction (2-year b > 0 on day +5, p < 0.10) on 2026-12-04, before any held-out run.
- Step 4 cost sourced (the plan's 0.5 bp per round trip, "to be sourced before reporting"): Fleming, Nguyen and Ruela, "Tick Size, Competition for Liquidity Provision, and Price Discovery: Evidence from the U.S. Treasury Market", Federal Reserve Bank of New York Staff Report 886, Table 2. On BrokerTec, September to November 2018, the on-the-run 2-year note's average inside bid-ask spread was 2.01/256 of a point (one tick, 1/4 of a 32nd, 99% of the time); the 10-year's 4.06/256. With a modified duration of about 1.9 for the 2-year and 8.5 for the 10-year (approximate, not from the paper), that is about 0.41 bp and 0.18 bp of yield. A round trip pays the full spread once (half on entry, half on exit), so 0.5 bp is slightly above the 2-year's cost and well above the 10-year's. Caveats: these are interdealer quotes for small size in a calm 2018 market; 2005 to 2010 includes 2008, when spreads were wider, and a non-dealer pays more. The 0.5 bp stays as the pre-registered figure.
- Step 4 result (development, 95 releases, every one traded: no tone change was exactly zero):
  - 2-year: cumulative change over days +1 to +5 on tone change, b = +12.09 (HC3 se 6.65, t 1.82), +1.67 bp per SD, one-sided permutation p = 0.034. Trade: gross +2.01 bp, net +1.51 bp per trade (sd 8.50, t 1.73), net total +143.5 bp over 95 trades in 12 years, hit rate 58%.
  - 10-year: b = +15.91 (se 11.70), +2.19 bp per SD, p = 0.055. Trade net +1.85 bp per trade (sd 13.17, t 1.37), hit rate 58%.
  - Checks (exploratory, run once, not committed code): days +1 to +4 alone give b = +2.14, p = 0.36, net +0.27 bp per trade (t 0.32), so the result is the day +5 effect from step 3. 2005 to 2010: b = +22.3 (t 1.92), net +4.07 bp per trade, hit rate 68%; 2011 to 2016: b = -2.2 (t -0.36), net -1.00 bp, hit rate 48%.
  - Reading: on paper the trade makes money after costs in development, but it is not a separate finding. It is the day +5 effect again, only in 2005 to 2010, and the drift window was not chosen to catch it (fixed in the plan before any data was compared). A trader would not take this on the development evidence: one day of five carries it, there is no mechanism, and it stopped working at the zero bound. The held-out period (with the day +5 prediction) is the test. DGS2 is a constant-maturity yield, not a traded bond, so the P&L is in basis points of yield, not dollars.
- Step 5 result: `fedspeak market check` downloaded the H.15 "Treasury constant maturities, nominal, daily" package from the Board's Data Download Program and compared the 2-year (RIFLGFCY02_N.B) and 10-year (RIFLGFCY10_N.B) with the committed FRED file on every FRED day, 1993-01-01 to 2026-12-03. Identical: 8,485 matching values per series, largest difference 0, and the 365 holiday rows are blank in both (H.15 writes "ND"). FRED republishes H.15 unchanged, so the data source is not a caveat. The comparison covers the held-out years too; it compares yields only, never tone, so it shows nothing about the held-out result. H.15 is fetched each time and not committed; differences, if any appear later, go to `output/verify/yield_crosscheck.csv`.

### 2026-11-24

- Read "Advanced Deep Learning Techniques for Analyzing Earnings Call Transcripts" (arXiv 2503.01886, a course project). Weak evidence: labels are 2-day price moves, there is no majority-class baseline, and stop-words were stripped before transformers. Its useful point is the "sugar coating" problem: general sentiment models misread a specialist register, the same reason for the Fed word list and FOMC-RoBERTa.
- FinBERT discussed as a later addition: technically a second classifier on the `stance.py` plumbing (clauses fit in 512 tokens, no fine-tuning). It measures tone, not stance, so its value is a contextual cross-check on VADER and LM (known issue 1). Score it with the audit labels when they exist; check the checkpoint licence first. Not decided or built.
- Labelling brainstorm widened (open question from 2026-11-20). Nothing decided or built. Full list, 1 to 4 from 2026-11-20:
  1. Rater calibration on the authors' held-out test split.
  2. Several raters with agreement statistics; experts see only disagreements.
  3. Model judges as extra raters and tie-breakers, not ground truth.
  4. Document index against Treasury yield moves on minutes release days.
  5. Expert survey (user's idea): Fed watchers label clauses as part of the research. Pitfalls: self-selected respondents, unverifiable expertise (use hidden gold items), fatigue (15 to 20 items each, overlapping assignments), hindsight if they recognise the era (keep the page blind), consent and no personal data in the public repo, differing ideas of "hawkish" (one-page guide plus the authors' Table 10), slow.
  6. Other annotated central bank datasets (for example CentralBankRoBERTa, Pfeifer and Marohl; what each released and its licence still to check) as an independent answer key.
  7. Ask the Trillion Dollar Words authors for raw rater disagreements, adjudication notes, a small review, or pointers to follow-up labelled sets.
  8. Policy decision as a meeting-level label: does the document index lean hawkish before hikes and dovish before cuts? Uses the existing event pinning.
  9. Dissents and their stated direction as weak meeting-level labels.
  10. Section structure: staff outlook clauses describe rather than take a stance; many hawkish or dovish calls there mean the model reads topic, not stance.
  11. Minimal pairs (CheckList-style behaviour tests): direction flips and negation should flip stance; changing the subject to "staff" or adding boilerplate should not. Needs logic, not expertise; also useful for VADER.
  12. Pairwise or best-worst judgements ("which is more hawkish?") in place of absolute labels; more consistent for non-experts, scaled with Bradley-Terry or best-worst scaling. Shortens any survey.
  13. Press and research-note characterisations of each minutes release ("hawkish minutes") as meeting-level expert labels. Store date, label and citation only, never their text.
  14. Narrative history labels for a dozen well-known meetings (histories, memoirs, the Fed's own transcripts released after five years).
  15. Label only where models disagree (FOMC-RoBERTa, Claude, possibly FinBERT); combine with 2 or 5.
  16. Name the reader: accept agreement with the user as a trained reader, built through repeated rounds of 1 until agreement levels off, and say so in the docs.
  17. Report a spread instead of a pass mark: show how far model, user labels, Claude and the market check disagree, as bootstrap intervals do for tone.
  Assistant's shortlist: 11 and 8 first (no outside help needed), then 6 and 13 (outside expert judgement without a survey), the survey last, on disagreements only (15) and with pairwise questions (12). The plan section 4 pass mark depends on the choice.

### 2026-11-23

- Front end chosen: static web page (`src/fedspeak/web/`, `export.py`, `fedspeak export`, `output/site/`), ported from the mockup. New over the mockup: toggles for which event kinds are drawn on the timeline, measures listed from the run (stance shows as "not run" until it is), links that keep keyword, measure and meeting (`#k=...&m=...&d=...`), arrow keys on the timeline.
- Sentence picker now keeps the most negative and most positive clauses on every tone measure (VADER and LM), not VADER only; data.js is 2.0 MB (mockup 1.4 MB).
- Found while checking the page: the highlight took the first substring match, so "inflation" was marked inside "inflationary" when the real hit came later in the clause. Fixed by taking the position from the hit record (`words_left` in hits.csv, the hit's word index in the context), so the highlight is the matcher's own hit; a whole-word search is only the fallback when the column is missing (tests added). `web/` sits in the package (`src/fedspeak/web/`) to keep the root unchanged (REVIEW.md).
- The run now opens the web page instead of the Plotly dashboard (user's choice after the dashboard popped up during a test run). The dashboard is still written to `output/fomc_dashboard.html` as a record of the project's earlier view. `OPEN_SITE = False` stops the page opening.
- Checked: 16 new tests, a Node smoke test rendering every keyword, measure and event kind (110 renders, no NaN or undefined), screenshots at desktop and narrow widths in headless Edge.

### 2026-11-22

- Event study built (plan section 2): `data/events.csv`, `events.py`, `output/event_study.csv`, dashboard shading from the list, `tests/test_events.py` (16 tests), and an "Around events" panel in the mockup (thin line per episode, bold average, episode type picker, click an episode to open its meeting).
- Decided: recessions plus first hikes and cuts; meeting-count alignment; change from each episode's pre-event baseline; CSV plus mockup view first, Plotly dashboard gets only the shading.
- Found: 8 early meetings are dated by their first day (known issue 11); pinning takes one day of slack.
- Mutation checks: pooling switched off fails the tone baseline test; slack removed fails both pinning tests.

### 2026-11-21

- Labelling approach still open; the user switched to section 2 metrics.
- Decided: EWMA beside the 4-meeting average; metrics first, then a UI mockup from real output before choosing a framework.
- Built `metrics.py`, `output/metrics.csv`, the dashboard Trend toggle and `tests/test_metrics.py`. numpy added as a direct dependency (already installed through pandas).
- UI mockup built as a private claude.ai design canvas from real output (data script kept outside the repo for now). The user liked IBM Plex type and the "no mentions" wording over a neutral score, and found the EWMA and 4-meeting lines near identical, which led to the single pooled trend above. Next chosen: configurable episodes and an event study view.
- Tried and fixed: the first date-range test passed even with one shared random generator, because the shared test corpus gives every hit the same score. It now uses varied scores and fails against that mutation.

### 2026-11-20

- Hugging Face access granted. Local login via `hf auth login` (device code shown in the terminal, not the browser). The claude.ai Hugging Face connector can read model cards and papers but cannot download weights for local use.
- Revision pinned, weights cached, smoke test passes on GPU.
- User chose the eval set before any corpus run (option 1). Built and drawn; labelling is next.
- The user asked that every test run show per-test results, with new tests shown failing before the fix. The new JS newline test exists because a manual check found a raw line break in the page script that the other tests missed.
- Document index switched to the paper's filtered sentences, with the authors' substring matching (above). Not blocked on labels; the model has still not scored any corpus text.
- Security review of both commits: no findings (page text is HTML-escaped, no secrets, no new SQL or file paths from input).
- Open question, raised by the user: one non-expert labeller makes the eval measure agreement with that person, not with expert Fed readers. Brainstormed, nothing decided or built:
  1. Rater calibration: the user labels 50 to 100 sentences from the authors' held-out test split (not their training data) blind, and agreement with the authors' labels shows how far the user's labels can be trusted.
  2. Several raters with agreement statistics (Cohen's or Fleiss' kappa, Krippendorff's alpha): peers, or screened crowd workers. Only clauses where raters disagree go to an expert, which keeps expert time small.
  3. Model judges (Claude in a Claude Code session, small open models on the local GPU) as extra raters and tie-breakers, not ground truth: they share errors and may have seen the minutes.
  4. Label-free check: the document index against Treasury yield moves on minutes release days (FRED), as the paper did. Meeting level only, and other news moves markets too.
  Leading idea: 1, plus 2 on the disagreements only, plus 4. The pass mark in plan section 4 may need revisiting once chosen. Labelling is on hold until this is decided.
- Commits `aa0a0f4` and `b7296b1` are local only; the user will push later.

### 2026-11-12

- Project folder moved to `Projects\Automation Projects\FedSpeak` during a PC reorganization. Two local commits (clause scoring, stance scoping) were pushed after a check that they held nothing sensitive.
- GitHub repo made public, after a scan of the code and history for secrets and third-party files (none found; the LM dictionary is git-ignored). It is linked from the user's GitHub profile.
- Stance model plumbing built and tested with a fake classifier (decisions and reasoning in "Stance model" above). Nothing was tried and abandoned.
- Fragile: `uv run` without `--extra stance` keeps torch installed today but a strict `uv sync` removes it; always pass the extra for stance runs. The Hugging Face access request is the only blocker for the first real run.

## Interpreting results with care

VADER measures lexical tone of the surrounding sentence, not the Fed's view or a market signal. A negative score around "inflation" can reflect description of a problem the Fed is addressing rather than concern about its own stance. Use `export_snippets` to read the text behind any pattern before drawing conclusions.

## Deployment (static page built 2026-11-23, not hosted)

`output/site/` is a self-contained static site and could be hosted free on GitHub Pages (a workflow that runs `fedspeak` and publishes the folder, or a `gh-pages` branch). Not done: publishing is the user's call. Before hosting publicly, recheck the Loughran-McDonald terms, since the page shows LM scores (derived numbers, not the dictionary). The earlier Streamlit idea (type any keyword, charts update) was set aside with the choice of a static page.
