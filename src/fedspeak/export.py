"""Static web site: the page in src/fedspeak/web/ plus the run's numbers, written to output/site.

`build_site_data` turns the tables a run already produced (meetings, metrics, hits, events,
event study) into one dictionary; `write_site` copies the page and writes that dictionary
as data.js. Loading the data as a script, not with fetch(), lets index.html open straight
from disk with no server. Nothing here computes a metric: every number comes from
metrics.csv, hits.csv or event_study.csv, so the page and the CSVs cannot disagree.

NaN becomes null (JSON has no NaN) and the page shows it as a gap, never as zero.
"""

import json
import math
import re
import shutil
import webbrowser

import pandas as pd

from fedspeak.config import (
    CI_LEVEL, CI_MIN_HITS, CONTEXT_MODE, EXCLUDE_KEYWORD_FROM_SCORE, EVENT_AFTER, EVENT_BEFORE, EVENT_MIN_BASELINE, EVENT_STUDY_CSV, HITS_CSV,
    KEYWORDS, METRICS_CSV, OUTPUT_CSV, SITE_DIR, SITE_SENTENCES_PER_SIDE, TREND_WINDOW, WEB_DIR, ZSCORE_MIN_PERIODS,
    ZSCORE_WINDOW,
)
from fedspeak.events import KINDS, load_events, pin_events
from fedspeak.metrics import KEYWORD_MEASURES

DATA_PREFIX = "window.FEDSPEAK_DATA = "
CONTEXT_CHARS = 360  # longest clause shown on the page; longer ones are trimmed around the keyword
SERIES_COLUMNS = ["value", "trend", "trend_ci_low", "trend_ci_high", "zscore", "ci_low", "ci_high"]

# Wording the page shows for each measure, in metrics.KEYWORD_MEASURES order.
MEASURE_INFO = {
    "frequency": {"label": "Frequency", "short": "Per 1k", "title": "Mentions per 1,000 words",
                  "unit": "How much of each meeting's minutes is spent on the word"},
    "vader": {"label": "Tone (VADER)", "short": "Tone (VADER)", "title": "Tone around each mention",
              "unit": "VADER with the Fed word list, -1 negative to +1 positive"},
    "lm": {"label": "Tone (Loughran-McDonald)", "short": "Tone (LM)", "title": "Finance-dictionary tone around each mention",
           "unit": "Loughran-McDonald net tone, -1 to +1"},
    "stance": {"label": "Stance (FOMC-RoBERTa)", "short": "Stance", "title": "Hawkish or dovish stance around each mention",
               "unit": "Probability hawkish minus probability dovish, -1 dovish to +1 hawkish"},
}
# Episode kinds (events.KINDS): button label, legend wording, and the marker drawn for one-day events.
KIND_INFO = {
    "recession": {"label": "Recessions", "legend": "NBER recessions", "glyph": ""},
    "first_hike": {"label": "First hikes", "legend": "first hike", "glyph": "▲"},
    "first_cut": {"label": "First cuts", "legend": "first cut", "glyph": "▼"},
}


def _num(x, digits=4):
    if x is None or (isinstance(x, float) and math.isnan(x)) or pd.isna(x):
        return None
    return round(float(x), digits)


def _day(x):
    if x is None or (isinstance(x, str) and not x.strip()) or pd.isna(x):
        return None
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def split_context(context, matched, max_chars=CONTEXT_CHARS, words_left=None):
    """[before, match, after] for highlighting; long text is trimmed evenly around the match with an ellipsis.

    `words_left` (hits.csv) is the hit's word index in the context, which sentiment.score_hits
    joins with single spaces, so the highlight starts at the matcher's own hit. Without it,
    the first whole-word match is marked ("inflationary" is not a hit for "inflation").
    """
    context = str(context)
    word = re.escape(str(matched))
    m = None
    if words_left is not None and not pd.isna(words_left):
        offset = sum(len(w) + 1 for w in context.split(" ")[:int(words_left)])
        m = re.compile(word, flags=re.IGNORECASE).search(context, offset)
    m = (m or re.search(rf"(?<![\w-]){word}(?![\w-])", context, flags=re.IGNORECASE)
         or re.search(word, context, flags=re.IGNORECASE))
    if not m:
        return [context[:max_chars], "", ""]
    pre, mid, post = context[:m.start()], context[m.start():m.end()], context[m.end():]
    room = max(0, max_chars - len(mid))
    if len(pre) + len(post) > room:
        keep_pre = min(len(pre), room // 2)
        keep_post = min(len(post), room - keep_pre)
        keep_pre = min(len(pre), room - keep_post)
        pre = "…" + pre[len(pre) - keep_pre:] if len(pre) > keep_pre else pre
        post = post[:keep_post] + "…" if len(post) > keep_post else post
    return [pre, mid, post]


def _present_measures(metrics, keywords):
    on = metrics[metrics["keyword"].isin(keywords)]["measure"].unique()
    return [m for m in KEYWORD_MEASURES if m in on]


def _series(metrics, keywords, measures, dates):
    series = {}
    for kw in keywords:
        series[kw] = {}
        for measure in measures:
            m = metrics[(metrics["keyword"] == kw) & (metrics["measure"] == measure)].sort_values("date")
            if list(pd.to_datetime(m["date"])) != dates:
                raise ValueError(f"metrics for {kw!r} {measure!r} do not line up with the {len(dates)} meetings")
            s = {c: [_num(v) for v in m[c]] for c in SERIES_COLUMNS}
            s["n"] = [0 if pd.isna(v) else int(v) for v in m["n"]]
            series[kw][measure] = s
    return series


def _sentences(hits, keywords, measures, index_of, per_side, max_chars):
    tone = {m: KEYWORD_MEASURES[m][1] for m in measures
            if KEYWORD_MEASURES[m][1] is not None and KEYWORD_MEASURES[m][1] in hits.columns}
    hits = hits[hits["keyword"].isin(keywords)].copy()
    hits["date"] = pd.to_datetime(hits["date"])
    out = {}
    for (date, kw), g in hits.groupby(["date", "keyword"], sort=True):
        if date not in index_of:
            continue
        g = g.drop_duplicates("context")
        if per_side is None:
            pick = g
        elif tone:
            keep = set()
            for col in tone.values():
                ranked = g.dropna(subset=[col]).sort_values(col, kind="stable")
                keep |= set(ranked.head(per_side).index) | set(ranked.tail(per_side).index)
            pick = g.loc[sorted(keep)]
        else:
            pick = g.head(2 * per_side)
        if tone:
            pick = pick.sort_values(next(iter(tone.values())), kind="stable")
        out[f"{kw}|{index_of[date]}"] = [
            {"scores": {m: _num(r[col], 3) for m, col in tone.items()},
             **dict(zip(["pre", "mid", "post"],
                        split_context(r["context"], r["matched"], max_chars, r.get("words_left"))))}
            for _, r in pick.iterrows()
        ]
    return out


def _events(events, dates):
    pinned = pin_events(events, dates)
    return [{"label": r["label"], "kind": r["kind"], "d": _day(r["date"]), "e": _day(r["end_date"]),
             "i": int(r["meeting_index"]), "lag": int(r["pin_lag_days"]), "source": r["source"]}
            for _, r in pinned.iterrows()]


def _event_study(study, keywords, measures, offsets):
    out = {}
    study = study[study["keyword"].isin(keywords) & study["measure"].isin(measures)]
    for (kw, measure, label), g in study.groupby(["keyword", "measure", "event"], sort=False):
        by_offset = dict(zip(g["offset"].astype(int), g["change"]))
        base_n = g["baseline_meetings"].iloc[0]
        out.setdefault(kw, {}).setdefault(measure, {})[label] = {
            "change": [_num(by_offset.get(o)) for o in offsets],
            "baseline": _num(g["baseline"].iloc[0]), "base_n": 0 if pd.isna(base_n) else int(base_n),
        }
    return out


def build_site_data(meetings, metrics, hits, events, study, keywords, sentences_per_side=SITE_SENTENCES_PER_SIDE,
                    max_chars=CONTEXT_CHARS):
    """Everything the page shows, as plain JSON-ready values. Raises ValueError if a series misses a meeting."""
    meetings = meetings.assign(date=pd.to_datetime(meetings["date"])).sort_values("date").reset_index(drop=True)
    dates = list(meetings["date"])
    index_of = {d: i for i, d in enumerate(dates)}
    measures = _present_measures(metrics, keywords)
    offsets = list(range(-EVENT_BEFORE, EVENT_AFTER + 1))
    return {
        "keywords": list(keywords),
        "measures": [{"id": m, "tone": KEYWORD_MEASURES[m][1] is not None,
                      **MEASURE_INFO.get(m, {"label": m, "short": m, "title": m, "unit": ""})} for m in measures],
        "missing_measures": [{"id": m, "label": MEASURE_INFO[m]["label"]} for m in MEASURE_INFO if m not in measures],
        "meetings": [{"d": _day(r["date"]), "r": _day(r.get("release_date")), "t": r.get("meeting_type") or None}
                     for _, r in meetings.iterrows()],
        "series": _series(metrics, keywords, measures, dates),
        "sentences": _sentences(hits, keywords, measures, index_of, sentences_per_side, max_chars),
        "event_kinds": [{"id": k, **KIND_INFO[k]} for k in KINDS],
        "events": _events(events, dates),
        "event_study": _event_study(study, keywords, measures, offsets),
        "settings": {
            "trend_window": TREND_WINDOW, "z_window": ZSCORE_WINDOW, "z_min_periods": ZSCORE_MIN_PERIODS,
            "ci_min_hits": CI_MIN_HITS, "ci_level": CI_LEVEL, "context_mode": CONTEXT_MODE,
            "exclude_keyword": EXCLUDE_KEYWORD_FROM_SCORE,
            "sentences_per_side": sentences_per_side, "event_before": EVENT_BEFORE, "event_after": EVENT_AFTER,
            "event_min_baseline": EVENT_MIN_BASELINE, "event_offsets": offsets,
        },
    }


def write_site(data, out_dir=SITE_DIR, web_dir=WEB_DIR):
    """Copy the page from web_dir and write data.js beside it. Returns out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(web_dir, out_dir, dirs_exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    (out_dir / "data.js").write_text(DATA_PREFIX + payload + ";\n", encoding="utf-8")
    return out_dir


def open_site(out_dir=SITE_DIR, opener=None):
    """Open the written page in the default browser. Returns the file URI it opened."""
    uri = (out_dir / "index.html").resolve().as_uri()
    (opener or webbrowser.open)(uri)
    return uri


def export_site(out_dir=SITE_DIR):
    """Rebuild the site from the CSVs of the last run, without running the analysis again."""
    missing = [p for p in (OUTPUT_CSV, METRICS_CSV, HITS_CSV, EVENT_STUDY_CSV) if not p.exists()]
    if missing:
        raise FileNotFoundError(f"run `fedspeak` first; missing {', '.join(str(p) for p in missing)}")
    meetings = pd.read_csv(OUTPUT_CSV, dtype={"release_date": str})
    metrics = pd.read_csv(METRICS_CSV)
    hits = pd.read_csv(HITS_CSV)
    study = pd.read_csv(EVENT_STUDY_CSV)
    keywords = [kw for kw in KEYWORDS if kw in set(metrics["keyword"])]
    data = build_site_data(meetings, metrics, hits, load_events(), study, keywords)
    return write_site(data, out_dir), data
