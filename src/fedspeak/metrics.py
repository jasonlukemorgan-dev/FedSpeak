"""Section 2 metrics: EWMA trend, trailing z-score and bootstrap confidence intervals.

compute_metrics turns the per-meeting results and the hit records into one tidy table,
one row per meeting, keyword and measure, so any front end can read it without
recomputing anything. Windows count meetings, not calendar time.

NaN means "no mentions" throughout: a meeting without hits has no value, no trend
point, no z-score and no interval, never a 0 that would read as neutral tone.
"""

import zlib

import numpy as np
import pandas as pd

from fedspeak.config import (
    BOOTSTRAP_SAMPLES, BOOTSTRAP_SEED, CI_LEVEL, CI_MIN_HITS, EWMA_SPAN, TREND_WINDOW, ZSCORE_MIN_PERIODS,
    ZSCORE_WINDOW,
)

# measure: (suffix of the per-meeting column after the keyword, hit column it averages or None)
KEYWORD_MEASURES = {
    "frequency": ("", None),
    "vader": ("_sentiment", "score"),
    "lm": ("_lm_tone", "lm_tone"),
    "stance": ("_stance", "stance_score"),
}
# Whole-meeting measures, not tied to a keyword. No hit scores, so no interval.
DOCUMENT_MEASURES = {"lm": "doc_lm_tone", "stance": "doc_stance_index"}
DOCUMENT = "(document)"
COLUMNS = ["date", "keyword", "measure", "value", "n", "ci_low", "ci_high",
           "trend", "trend_ci_low", "trend_ci_high", "ewma", "zscore"]


def ewma(values, span=EWMA_SPAN):
    """Exponentially weighted mean over meetings.

    Weights follow meeting positions, so a meeting without a value (NaN) still ages the
    older values. Such meetings stay NaN in the output: a gap is not drawn as data.
    """
    s = pd.Series(values, dtype=float).reset_index(drop=True)
    return s.ewm(span=span, adjust=True, ignore_na=False).mean().where(s.notna())


def pooled_trend(values, n, window=TREND_WINDOW):
    """Mean over every mention in the last `window` meetings: sum(mean x n) / sum(n).

    Each mention counts once, so a meeting with 40 mentions outweighs one with 2 (a mean
    of meeting means would weigh them equally). Meetings without mentions add nothing.
    NaN when the window holds no mentions.
    """
    v = pd.Series(values, dtype=float).reset_index(drop=True)
    w = pd.Series(n, dtype=float).reset_index(drop=True).where(v.notna(), 0.0)
    total = (v.fillna(0.0) * w).rolling(window, min_periods=1).sum()
    count = w.rolling(window, min_periods=1).sum()
    return total / count.where(count > 0)


def trailing_zscore(values, window=ZSCORE_WINDOW, min_periods=ZSCORE_MIN_PERIODS):
    """(value - mean of the previous `window` meetings) / their standard deviation.

    The current meeting is not part of its own baseline. NaN when the baseline holds
    fewer than min_periods values, or has no spread (a word unused for two years).
    """
    s = pd.Series(values, dtype=float).reset_index(drop=True)
    base = s.shift(1).rolling(window, min_periods=min_periods)
    std = base.std()
    return (s - base.mean()) / std.where(std > 0)


def bootstrap_ci(scores, level=CI_LEVEL, min_n=CI_MIN_HITS, n_boot=BOOTSTRAP_SAMPLES, seed=BOOTSTRAP_SEED):
    """Percentile bootstrap interval for the mean of one meeting's hit scores.

    (NaN, NaN) with fewer than min_n scores. With few hits the interval is still too
    narrow (a bootstrap cannot see spread the sample does not show), so read it with n.
    """
    x = np.asarray(scores, dtype=float)
    if len(x) < min_n:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    means = rng.choice(x, size=(n_boot, len(x)), replace=True).mean(axis=1)
    tail = (1 - level) / 2
    lo, hi = np.quantile(means, [tail, 1 - tail])
    return float(lo), float(hi)


def _seed(base, date, keyword, measure):
    # Fixed per meeting, keyword and measure, so an interval does not change with the date range or keyword list.
    return [base, zlib.crc32(f"{date:%Y-%m-%d}|{keyword}|{measure}".encode())]


def _rows(dates, keyword, measure, values, n, trend, span, window, min_periods):
    values = pd.Series(values, dtype=float).reset_index(drop=True)
    nan = float("nan")
    return pd.DataFrame({
        "date": dates, "keyword": keyword, "measure": measure, "value": values,
        "n": pd.Series(n, dtype=float).reset_index(drop=True), "ci_low": nan, "ci_high": nan,
        "trend": pd.Series(trend, dtype=float).reset_index(drop=True), "trend_ci_low": nan, "trend_ci_high": nan,
        "ewma": ewma(values, span), "zscore": trailing_zscore(values, window, min_periods),
    })


def compute_metrics(meetings, hits, keywords, span=EWMA_SPAN, window=ZSCORE_WINDOW,
                    min_periods=ZSCORE_MIN_PERIODS, level=CI_LEVEL, min_hits=CI_MIN_HITS,
                    n_boot=BOOTSTRAP_SAMPLES, seed=BOOTSTRAP_SEED, trend_window=TREND_WINDOW):
    """Metrics table (COLUMNS) from process_minutes output, or the same frames read back from CSV.

    `trend` is the line the charts draw: for tone, every mention in the last trend_window
    meetings pooled (pooled_trend), with its own interval from those pooled hits; for
    frequency and the document measures, the plain mean of the last trend_window values.

    Measures appear only when the run produced them (LM needs the dictionary, stance the model).
    Raises RuntimeError if a meeting's value is not the mean of its hit scores, which would
    mean the meetings and hits come from different runs.
    """
    meetings = meetings.assign(date=pd.to_datetime(meetings["date"])).sort_values("date").reset_index(drop=True)
    dates = meetings["date"]
    hits = hits.assign(date=pd.to_datetime(hits["date"]))
    by_meeting = dict(list(hits.groupby(["date", "keyword"])))
    frames = []

    for kw in keywords:
        n = meetings[f"{kw}_raw"]
        for measure, (suffix, hit_col) in KEYWORD_MEASURES.items():
            col = f"{kw}{suffix}"
            if col not in meetings:
                continue
            values = meetings[col]
            trend = pooled_trend(values, n, trend_window) if hit_col else \
                values.rolling(trend_window, min_periods=1).mean()
            rows = _rows(dates, kw, measure, values, n, trend, span, window, min_periods)
            if hit_col:
                per_meeting = []
                for i, (date, value) in enumerate(zip(dates, rows["value"])):
                    group = by_meeting.get((date, kw))
                    scores = group[hit_col].to_numpy(dtype=float) if group is not None else np.array([])
                    mean = scores.mean() if len(scores) else float("nan")
                    if not (np.isclose(mean, value) or (np.isnan(mean) and np.isnan(value))):
                        raise RuntimeError(f"{date:%Y-%m-%d} {kw} {measure}: meeting value {value} is not the "
                                           f"mean of its {len(scores)} hit scores ({mean}); are meetings and "
                                           f"hits from the same run?")
                    per_meeting.append(scores)
                    rows.loc[i, ["ci_low", "ci_high"]] = bootstrap_ci(
                        scores, level, min_hits, n_boot, _seed(seed, date, kw, measure))
                    pooled = np.concatenate(per_meeting[max(0, i - trend_window + 1):])
                    rows.loc[i, ["trend_ci_low", "trend_ci_high"]] = bootstrap_ci(
                        pooled, level, min_hits, n_boot, _seed(seed, date, kw, measure + "|trend"))
            frames.append(rows)

    for measure, col in DOCUMENT_MEASURES.items():
        if col in meetings:
            n = meetings["doc_stance_sentences"] if measure == "stance" and "doc_stance_sentences" in meetings else None
            trend = meetings[col].rolling(trend_window, min_periods=1).mean()
            frames.append(_rows(dates, DOCUMENT, measure, meetings[col], n, trend, span, window, min_periods))

    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    return pd.concat(frames, ignore_index=True)[COLUMNS]
