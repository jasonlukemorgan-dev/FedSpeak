"""Section 2 metrics: EWMA, trailing z-score, bootstrap confidence intervals."""

import math
import statistics

import pandas as pd
import pytest

from fedspeak.extract import text_filename
from fedspeak.metrics import COLUMNS, bootstrap_ci, compute_metrics, ewma, pooled_trend, trailing_zscore
from fedspeak.pipeline import process_minutes
from test_pipeline import make_corpus

NAN = float("nan")


# --- EWMA ---

def test_ewma_weights_recent_meetings_more_than_a_flat_mean():
    values = [0, 0, 0, 1]
    flat = sum(values) / 4
    assert ewma(values, span=4).iloc[-1] > flat


def test_ewma_leaves_meetings_without_mentions_missing():
    out = ewma([0.5, NAN, 0.5], span=4)
    assert math.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(0.5)


def test_ewma_gap_still_ages_older_values():
    # A meeting with no mentions still counts as a meeting: the older value loses weight.
    with_gap = ewma([1, NAN, 0], span=4).iloc[-1]
    without_gap = ewma([1, 0], span=4).iloc[-1]
    assert with_gap < without_gap


# --- Trailing z-score ---

def test_zscore_compares_with_previous_meetings_only():
    base = [1, 2] * 4
    z = trailing_zscore(base + [10], window=8, min_periods=4)
    expected = (10 - statistics.mean(base)) / statistics.stdev(base)
    assert z.iloc[-1] == pytest.approx(expected)


def test_zscore_missing_until_baseline_is_long_enough():
    z = trailing_zscore([1, 2, 1, 2, 1, 2], window=8, min_periods=4)
    assert z.iloc[:4].isna().all() and z.iloc[4:].notna().all()


def test_zscore_missing_when_baseline_has_no_spread():
    z = trailing_zscore([0] * 8 + [1], window=8, min_periods=4)
    assert math.isnan(z.iloc[-1])


def test_zscore_missing_for_meeting_without_mentions():
    z = trailing_zscore([1, 2] * 4 + [NAN], window=8, min_periods=4)
    assert math.isnan(z.iloc[-1])


# --- Bootstrap intervals ---

def test_ci_brackets_the_mean_and_narrows_with_more_hits():
    few = [-0.5, 0.0, 0.5, 0.2]
    many = few * 10
    lo_few, hi_few = bootstrap_ci(few, seed=1)
    lo_many, hi_many = bootstrap_ci(many, seed=1)
    mean = statistics.mean(few)
    assert lo_few <= mean <= hi_few and lo_many <= mean <= hi_many
    assert hi_many - lo_many < hi_few - lo_few


def test_ci_missing_below_min_hits():
    lo, hi = bootstrap_ci([0.3, 0.4], min_n=3, seed=1)
    assert math.isnan(lo) and math.isnan(hi)


def test_ci_same_seed_same_interval():
    assert bootstrap_ci([0.1, 0.5, -0.2, 0.3], seed=7) == bootstrap_ci([0.1, 0.5, -0.2, 0.3], seed=7)


# --- The metrics table ---

KW = ["inflation", "recession"]


def run_corpus(tmp_path, **kwargs):
    text_dir, manifest = make_corpus(tmp_path)
    return process_minutes(text_dir, KW, manifest_path=manifest, lm_path=None, **kwargs)


def test_metrics_table_has_a_row_per_meeting_keyword_and_measure(tmp_path):
    df, hits = run_corpus(tmp_path)
    m = compute_metrics(df, hits, KW)
    assert list(m.columns) == COLUMNS
    assert set(m.measure) == {"frequency", "vader"}   # no LM dictionary, no stance in this run
    assert len(m) == len(df) * len(KW) * 2
    row = m[(m.keyword == "recession") & (m.measure == "frequency") & (m.date == "2020-03-15")].iloc[0]
    assert row.n == 5 and row.value == pytest.approx(df.loc[1, "recession"])


def test_metrics_keep_no_mentions_missing_not_zero(tmp_path):
    df, hits = run_corpus(tmp_path)
    m = compute_metrics(df, hits, KW)
    row = m[(m.keyword == "recession") & (m.measure == "vader") & (m.date == "2020-01-29")].iloc[0]
    assert row.n == 0
    assert all(math.isnan(row[c]) for c in ["value", "ewma", "ci_low", "ci_high"])


def test_metrics_interval_does_not_depend_on_date_range(tmp_path):
    # Hit scores must vary, or every resample gives the same interval and the test proves nothing.
    text_dir = tmp_path / "text"
    text_dir.mkdir()
    varied = ("Inflation was good. Inflation was a terrible problem. Inflation was excellent news. "
              "Inflation was bad. Inflation was fine. ")
    for date in ["2020-01-29", "2020-03-15", "2021-01-27"]:
        (text_dir / text_filename(date)).write_text(varied * 2, encoding="utf-8")
    full = compute_metrics(*process_minutes(text_dir, KW, lm_path=None), KW)
    part = compute_metrics(*process_minutes(text_dir, KW, start_date="2020-03-01", lm_path=None), KW)
    assert len(part) < len(full)

    def ci(m):
        r = m[(m.keyword == "inflation") & (m.measure == "vader") & (m.date == "2021-01-27")].iloc[0]
        return r.ci_low, r.ci_high
    assert ci(full) == ci(part)


def test_metrics_refuse_hits_that_do_not_match_the_meeting_value(tmp_path):
    df, hits = run_corpus(tmp_path)
    hits.loc[hits.keyword == "inflation", "score"] += 0.1
    with pytest.raises(RuntimeError, match="inflation"):
        compute_metrics(df, hits, KW)


def test_metrics_read_hits_from_csv_with_string_dates(tmp_path):
    df, hits = run_corpus(tmp_path)
    hits_csv = tmp_path / "hits.csv"
    hits.to_csv(hits_csv, index=False)
    from_csv = compute_metrics(df, pd.read_csv(hits_csv), KW)
    pd.testing.assert_frame_equal(from_csv, compute_metrics(df, hits, KW))


# --- Pooled 4-meeting trend ---

def test_pooled_trend_counts_every_mention_once():
    # One mention at +1.0, then nine at 0.0: pooled is 0.1, the mean of meeting means would be 0.5.
    trend = pooled_trend([1.0, 0.0], [1, 9], window=4)
    assert trend.iloc[1] == pytest.approx(0.1)


def test_pooled_trend_skips_meetings_without_mentions_and_drops_old_ones():
    trend = pooled_trend([1.0, NAN, NAN, NAN, NAN], [2, 0, 0, 0, 0], window=4)
    assert trend.iloc[3] == pytest.approx(1.0)   # still inside the 4-meeting window
    assert math.isnan(trend.iloc[4])             # window holds no mentions any more


def test_metrics_trend_interval_pools_hits_across_the_window(tmp_path):
    # Two mentions per meeting: too few for a meeting interval, enough for a 4-meeting one.
    text_dir = tmp_path / "text"
    text_dir.mkdir()
    for i, date in enumerate(["2020-01-29", "2020-03-15", "2020-04-29", "2020-06-10"]):
        text = ["Inflation was good. Inflation was bad. ", "Inflation was terrible. Inflation was excellent. "][i % 2]
        (text_dir / text_filename(date)).write_text(text, encoding="utf-8")
    m = compute_metrics(*process_minutes(text_dir, ["inflation"], lm_path=None), ["inflation"])
    v = m[m.measure == "vader"].reset_index(drop=True)
    assert v.ci_low.isna().all()
    assert v.trend_ci_low.iloc[0:1].isna().all() and v.trend_ci_low.iloc[1:].notna().all()
    assert (v.trend_ci_low <= v.trend).iloc[1:].all() and (v.trend <= v.trend_ci_high).iloc[1:].all()


def test_dashboard_tone_trend_is_pooled_and_has_no_ewma_toggle(tmp_path, monkeypatch):
    import fedspeak.dashboard as dashboard
    monkeypatch.setattr(dashboard, "DASHBOARD_HTML", tmp_path / "dash.html")
    df, _ = run_corpus(tmp_path)
    fig = dashboard.build_dashboard(df.copy(), KW, measure="vader", show=False)
    trace = next(t for t in fig.data if t.name == "inflation sentiment (4-mtg avg)")
    expected = pooled_trend(df["inflation_sentiment"], df["inflation_raw"])
    assert list(trace.y) == pytest.approx(list(expected))
    assert not any("EWMA" in (t.name or "") for t in fig.data) and not fig.layout.updatemenus
