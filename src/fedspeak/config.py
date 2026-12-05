"""Run settings. Edit here until config.toml and command line options replace this."""

from pathlib import Path

# --- Locations ---
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
RAW_MINUTES_DIR = DATA_DIR / "raw" / "minutes"   # html/ and pdf/ subfolders, re-downloadable
MANIFEST_CSV = DATA_DIR / "manifest.csv"         # one row per meeting: dates, type, URLs, checksums
TEXT_DIR = DATA_DIR / "text"                     # cleaned minutes text from HTML, one file per meeting (committed)

# --- Fetching ---
FETCH_START_YEAR = 1993   # first year of minutes in their current form

# --- Analysis ---
KEYWORDS = ["uncertainty", "inflation", "employment", "recession", "tightening"]
START_DATE = None         # "YYYY-MM-DD" to limit the analysis, None for no lower limit
END_DATE = None           # "YYYY-MM-DD", None for no upper limit
MATCH_HYPHENATED = False  # count keywords inside hyphenated compounds ("pre-recession", "Inflation-Protected")?
HYPHENATED_EXCEPTIONS = ["maximum-employment"]   # compounds that still count (mandate language)
CONTEXT_MODE = "clause"   # "clause" (the hit's clause, split at "but", "although", ...), "sentence" or "window"
CONTEXT_WINDOW = 75       # window mode: words on each side of keyword to extract for sentiment
SENTENCE_NEIGHBORS = 0    # sentence mode: extra sentences on each side of the hit's sentence
FED_LEXICON = DATA_DIR / "lexicon" / "fed_vader_overrides.csv"  # Fed adjustments to VADER's words; None for plain VADER
EXCLUDE_KEYWORD_FROM_SCORE = True  # the keyword's own words do not score its sentence ("recession" is not counted as negative)
LM_DICTIONARY = DATA_DIR / "lexicon" / "external" / "Loughran-McDonald_MasterDictionary_1993-2025.csv"  # optional, not committed
DASHBOARD_SENTIMENT = "vader"      # sentiment shown on the dashboard: "vader" (Fed-adjusted), "lm" (Loughran-McDonald net tone) or "stance"

# --- Metrics (plan section 2; all windows count meetings, not calendar time) ---
TREND_WINDOW = 4          # trend line: the last 4 meetings (about six months); tone pools every mention in the window
EWMA_SPAN = 8             # exponentially weighted trend, kept in metrics.csv only; 8 meetings is about one year
ZSCORE_WINDOW = 16        # trailing baseline for the z-score: the previous 16 meetings, about two years
ZSCORE_MIN_PERIODS = 8    # z-score is NaN until the baseline holds this many values
CI_LEVEL = 0.95           # bootstrap confidence interval on each meeting's mean hit score
CI_MIN_HITS = 3           # fewer hits than this: no interval (NaN), the spread is not estimable
BOOTSTRAP_SAMPLES = 2000
BOOTSTRAP_SEED = 2026     # combined with meeting, keyword and measure, so intervals do not depend on the run's range

# --- Events (data/events.csv: recessions, first hikes and cuts, one source per row) ---
EVENTS_CSV = DATA_DIR / "events.csv"
EVENT_BEFORE = 8          # event study window: meetings before the event (also the baseline for `change`)
EVENT_AFTER = 8           # meetings after the event
EVENT_MIN_BASELINE = 4    # baseline is NaN unless this many of the EVENT_BEFORE meetings have a value
EVENT_PIN_SLACK_DAYS = 1  # a few two-day meetings are dated by their first day; see events.py

# --- Market test (plan section 5, pre-registered 2026-12-04; change nothing here without a dated note there) ---
TREASURY_YIELDS_CSV = DATA_DIR / "market" / "treasury_yields.csv"  # FRED daily yields, committed (`fedspeak market fetch`)
YIELD_SERIES = ["DGS2", "DGS10"]       # 2-year (main) and 10-year (secondary) Treasury constant maturity, percent
H15_SERIES = {"DGS2": "RIFLGFCY02_N.B", "DGS10": "RIFLGFCY10_N.B"}  # step 5: the same yields in the Board's H.15 download
YIELD_TEST_FIRST_MEETING = "2004-12-14"  # first minutes released before the next meeting
YIELD_TEST_DEV_END = "2016-12-31"      # releases up to here are the development period; later ones are held out
YIELD_OFFSETS = 5                      # trading days on each side of a release in the reaction table
PERMUTATIONS = 10_000
PERMUTATION_SEED = 2026
DRIFT_DAYS = 5                         # step 4: hold from the release-day close for this many trading days
TRADE_COST_BP = 0.5                    # step 4: assumed round-trip cost, bp of yield (sourced in docs/context.md)

# --- Stance model (optional: `uv sync --extra stance`, gated on Hugging Face, CC BY-NC 4.0) ---
STANCE_MODEL = None                # "gtfintechlab/FOMC-RoBERTa" to score hawkish/dovish stance; None leaves it off
STANCE_MODEL_REVISION = "1c0e40cc6f364fe60f92482ffa496f65647f4a34"  # pinned 2026-11-20 (main as of 2026-11-03); None follows the main branch
STANCE_DOCUMENT_INDEX = True       # also score every sentence for a whole-meeting index (about 120k sentences; slow on CPU)
STANCE_BATCH_SIZE = 32             # texts per model call; lower it if the GPU runs out of memory

# --- Outputs (git-ignored) ---
OUTPUT_DIR = PROJECT_ROOT / "output"
OUTPUT_CSV = OUTPUT_DIR / "fomc_analysis.csv"      # one row per meeting
HITS_CSV = OUTPUT_DIR / "hits.csv"                 # one row per keyword hit, with scored context
METRICS_CSV = OUTPUT_DIR / "metrics.csv"           # one row per meeting, keyword and measure: value, EWMA, z-score, CI
EVENT_STUDY_CSV = OUTPUT_DIR / "event_study.csv"   # one row per event, offset, keyword and measure
RELEASE_REACTION_CSV = OUTPUT_DIR / "release_reaction.csv"  # one row per release, series and trading-day offset
YIELD_CROSSCHECK_CSV = OUTPUT_DIR / "verify" / "yield_crosscheck.csv"  # step 5: every FRED vs H.15 difference
DASHBOARD_HTML = OUTPUT_DIR / "fomc_dashboard.html"
WEB_DIR = Path(__file__).parent / "web"                  # the static web page (committed); `fedspeak export` copies it
SITE_DIR = OUTPUT_DIR / "site"                     # web page plus data.js: open index.html, no server needed
OPEN_SITE = True             # open output/site/index.html in the browser after a run (the Plotly dashboard is saved, not opened)
SITE_SENTENCES_PER_SIDE = 3  # per meeting, keyword and tone measure: most negative and most positive clauses; None for all
STANCE_CACHE = OUTPUT_DIR / "stance_cache.sqlite"  # model results keyed by (model, revision, text); safe to delete
SNIPPETS_PER_KEYWORD = 3  # most sentiment-charged snippets printed per keyword after a run
