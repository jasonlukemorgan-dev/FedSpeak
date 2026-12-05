"""Treasury yields and the minutes-release test (plan section 5). No network: downloads use a fake session."""

import numpy as np
import pandas as pd
import pytest

from fedspeak.config import MANIFEST_CSV, TREASURY_YIELDS_CSV
from fedspeak.market import (
    align_to_trading_days, cross_check_yields, daily_changes, drift_changes, drift_test, fetch_h15, fetch_yields, load_yields, ols_hc3, parse_fred_csv, parse_h15_csv, placebo_table,
    release_dates, release_reaction, tone_changes, tone_test, trade_rule, volatility_test,
)

FRED_TEXT = """observation_date,DGS2,DGS10
1992-12-31,4.50,6.70
1993-01-04,4.52,6.71
1993-01-05,,
1993-01-06,4.49,6.68
"""


class FakeSession:
    def __init__(self, text):
        self.text, self.calls = text, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return FakeResponse(self.text)


class FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


# --- Download and parsing ---

def test_parse_fred_csv_reads_blanks_as_missing():
    df = parse_fred_csv(FRED_TEXT, ["DGS2", "DGS10"])
    assert list(df.columns) == ["date", "DGS2", "DGS10"]
    assert df["DGS2"].isna().sum() == 1
    assert df.loc[df["date"] == "1993-01-06", "DGS10"].item() == 6.68


def test_parse_fred_csv_accepts_the_older_date_header():
    df = parse_fred_csv(FRED_TEXT.replace("observation_date", "DATE"), ["DGS2"])
    assert list(df.columns) == ["date", "DGS2"]


def test_parse_fred_csv_rejects_a_missing_series():
    with pytest.raises(ValueError, match="DGS5"):
        parse_fred_csv(FRED_TEXT, ["DGS2", "DGS5"])


def test_fetch_yields_writes_the_file_from_the_start_date(tmp_path):
    session = FakeSession(FRED_TEXT)
    path = tmp_path / "market" / "yields.csv"
    fetch_yields(["DGS2", "DGS10"], path=path, start="1993-01-01", session=session)
    saved = load_yields(path)
    assert saved["date"].min() == pd.Timestamp("1993-01-04")
    assert len(saved) == 3
    assert session.calls[0][1]["id"] == "DGS2,DGS10"


# --- Daily changes ---

def test_changes_skip_holidays_and_are_in_basis_points():
    ch = daily_changes(parse_fred_csv(FRED_TEXT, ["DGS2", "DGS10"]), ["DGS2"])
    # 1993-01-05 is blank: the 01-06 change is measured from 01-04.
    assert list(ch["date"]) == [pd.Timestamp("1993-01-04"), pd.Timestamp("1993-01-06")]
    assert list(ch["change_bp"]) == [2.0, -3.0]


# --- Release dates ---

def test_committed_manifest_gives_175_releases_on_distinct_non_meeting_days():
    manifest = pd.read_csv(MANIFEST_CSV, parse_dates=["meeting_date", "release_date"])
    rel = release_dates(manifest)
    assert len(rel) >= 175
    upto = rel[rel["meeting_date"] <= "2026-09-16"]
    assert len(upto) == 175
    assert upto["meeting_type"].value_counts().to_dict() == {"scheduled": 174, "unscheduled": 1}
    assert rel["release_date"].is_unique
    assert not rel["release_date"].isin(manifest["meeting_date"]).any()
    assert rel["meeting_date"].min() == pd.Timestamp("2004-12-14")
    assert (rel["release_date"] > rel["meeting_date"]).all()


def test_release_dates_reject_a_release_before_its_meeting():
    manifest = pd.DataFrame({"meeting_date": pd.to_datetime(["2005-02-02"]),
                             "release_date": pd.to_datetime(["2005-01-01"]), "meeting_type": ["scheduled"]})
    with pytest.raises(ValueError, match="before its meeting"):
        release_dates(manifest)


def test_align_moves_a_non_trading_day_to_the_next_one():
    days = pd.to_datetime(["2025-07-03", "2025-07-07"])
    out = align_to_trading_days(pd.to_datetime(["2025-07-03", "2025-07-04"]), days)
    assert list(out["trading_date"]) == [pd.Timestamp("2025-07-03"), pd.Timestamp("2025-07-07")]
    assert list(out["lag_days"]) == [0, 3]


# --- Synthetic market for the tests below ---

def synthetic(release_size=10.0, other_size=1.0, n_days=400, every=20, seed=0):
    """Business days with alternating-sign changes; every 20th day from day 10 is a release."""
    dates = pd.bdate_range("2005-01-03", periods=n_days)
    rng = np.random.default_rng(seed)
    change = other_size * rng.choice([-1.0, 1.0], n_days)
    is_release = np.zeros(n_days, bool)
    is_release[10::every] = True
    change[is_release] = release_size * rng.choice([-1.0, 1.0], is_release.sum())
    changes = pd.DataFrame({"series": "DGS2", "date": dates, "change_bp": change})
    rel_dates = dates[is_release]
    releases = pd.DataFrame({"meeting_date": rel_dates - pd.Timedelta(days=21), "release_date": rel_dates,
                             "meeting_type": "scheduled"})
    decisions = pd.DatetimeIndex(rel_dates - pd.Timedelta(days=21))
    return changes, releases, decisions


# --- Reaction table ---

def test_release_reaction_counts_trading_days_and_marks_periods():
    changes, releases, _ = synthetic(n_days=60)
    table = release_reaction(changes, releases, offsets=2, dev_end="2005-02-28")
    first = table[table["release_date"] == releases["release_date"].iloc[0]]
    assert list(first["offset"]) == [-2, -1, 0, 1, 2]
    day0 = first[first["offset"] == 0]
    assert day0["date"].item() == releases["release_date"].iloc[0]
    # Releases fall on Mondays here: offset -1 is the Friday before, not the Sunday.
    assert day0["date"].item().day_of_week == 0
    assert first.loc[first["offset"] == -1, "date"].item().day_of_week == 4
    assert set(table["period"]) == {"dev", "holdout"}


def test_release_reaction_cuts_windows_at_the_end_of_the_data():
    changes, releases, _ = synthetic(n_days=52)   # last release on day 50, one day of data after it
    table = release_reaction(changes, releases, offsets=3, dev_end="2030-01-01")
    last = table[table["release_date"] == releases["release_date"].iloc[-1]]
    assert last["offset"].max() == 1


# --- Step 1: do release days move more? ---

def test_volatility_test_finds_large_release_day_moves():
    changes, releases, decisions = synthetic(release_size=10.0)
    res = volatility_test(changes, releases, decisions, "DGS2", dev_end="2030-01-01", n_perm=2000, seed=1)
    assert res["mean_abs_release"] == 10.0
    assert res["mean_abs_other"] == 1.0
    assert res["p_value"] < 0.01


def test_volatility_test_finds_nothing_when_release_days_are_ordinary():
    changes, releases, decisions = synthetic(release_size=1.0)
    res = volatility_test(changes, releases, decisions, "DGS2", dev_end="2030-01-01", n_perm=2000, seed=1)
    assert res["p_value"] > 0.5


def test_volatility_test_leaves_decision_days_out_of_the_comparison():
    changes, releases, decisions = synthetic(release_size=1.0)
    # Make every decision day huge: if they leaked into the pool, release days would look calm.
    on_decision = changes["date"].isin(decisions)
    changes.loc[on_decision, "change_bp"] = 100.0
    res = volatility_test(changes, releases, decisions, "DGS2", dev_end="2030-01-01", n_perm=500, seed=1)
    assert res["mean_abs_other"] == 1.0


def test_volatility_test_is_reproducible():
    changes, releases, decisions = synthetic(release_size=2.0)
    a = volatility_test(changes, releases, decisions, "DGS2", dev_end="2030-01-01", n_perm=500, seed=7)
    b = volatility_test(changes, releases, decisions, "DGS2", dev_end="2030-01-01", n_perm=500, seed=7)
    assert a == b


def test_volatility_test_uses_only_the_chosen_period():
    changes, releases, decisions = synthetic()
    dev_end = releases["release_date"].iloc[4]
    res = volatility_test(changes, releases, decisions, "DGS2", dev_end=dev_end, n_perm=100, seed=1)
    assert res["n_release"] == 5
    assert res["last_date"] <= dev_end


def test_held_out_period_needs_to_be_asked_for_by_name():
    changes, releases, decisions = synthetic()
    dev_end = releases["release_date"].iloc[4]
    with pytest.raises(ValueError, match="held-out"):
        volatility_test(changes, releases, decisions, "DGS2", dev_end=dev_end, period="holdout")
    res = volatility_test(changes, releases, decisions, "DGS2", dev_end=dev_end, period="holdout",
                          allow_holdout=True, n_perm=100, seed=1)
    assert res["n_release"] == len(releases) - 5


# --- The committed yield file ---

@pytest.mark.skipif(not TREASURY_YIELDS_CSV.exists(), reason="run `fedspeak market fetch` first")
def test_every_release_in_the_sample_is_a_trading_day_with_a_2_year_yield():
    manifest = pd.read_csv(MANIFEST_CSV, parse_dates=["meeting_date", "release_date"])
    rel = release_dates(manifest)
    ch = daily_changes(load_yields(), ["DGS2"])
    covered = rel[rel["release_date"] <= ch["date"].max()]
    assert covered["release_date"].isin(ch["date"]).all()


# --- Step 2: does the tone change move the release-day yield? ---

def test_ols_hc3_matches_the_textbook_formula():
    x = np.array([0.0, 1.0, 2.0, 3.0, 5.0])
    y = np.array([1.0, 2.5, 2.0, 4.5, 6.0])
    res = ols_hc3(x, y)
    # Written out the long way: residuals, leverages, sandwich.
    X = np.column_stack([np.ones_like(x), x])
    beta = np.linalg.solve(X.T @ X, X.T @ y)
    e = y - X @ beta
    bread = np.linalg.inv(X.T @ X)
    h = np.array([X[i] @ bread @ X[i] for i in range(len(x))])
    meat = sum((e[i] / (1 - h[i])) ** 2 * np.outer(X[i], X[i]) for i in range(len(x)))
    cov = bread @ meat @ bread
    assert res["a"] == pytest.approx(beta[0])
    assert res["b"] == pytest.approx(beta[1])
    assert res["se_b"] == pytest.approx(np.sqrt(cov[1, 1]))
    assert res["n"] == 5


def analysis_for(releases, tone):
    return pd.DataFrame({"date": releases["meeting_date"], "release_date": releases["release_date"],
                         "doc_lm_tone": tone})


def test_tone_changes_are_taken_from_the_previous_release_and_drop_the_first():
    _, releases, _ = synthetic(n_days=100)
    tone = [0.1, 0.3, 0.2, 0.6, 0.6]
    out = tone_changes(analysis_for(releases, tone), releases)
    assert len(out) == 4
    assert list(out["tone_change"]) == pytest.approx([0.2, -0.1, 0.4, 0.0])
    assert out["release_date"].iloc[0] == releases["release_date"].iloc[1]


def test_tone_changes_refuse_a_release_without_tone():
    _, releases, _ = synthetic(n_days=100)
    analysis = analysis_for(releases, [0.1, 0.3, 0.2, 0.6, 0.6]).iloc[:-1]
    with pytest.raises(ValueError, match="no tone"):
        tone_changes(analysis, releases)


def tone_market(slope, n_days=2000, noise=1.0, seed=0):
    """Synthetic releases whose day-0 change is `slope` x tone change plus noise."""
    changes, releases, _ = synthetic(n_days=n_days, seed=seed)
    rng = np.random.default_rng(seed + 1)
    tone = np.cumsum(rng.normal(0, 0.1, len(releases)))
    analysis = analysis_for(releases, tone)
    tones = tone_changes(analysis, releases)
    day0 = changes["date"].isin(tones["release_date"])
    changes.loc[day0, "change_bp"] = slope * tones["tone_change"].to_numpy() + noise * rng.normal(0, 0.1, day0.sum())
    return release_reaction(changes, releases, offsets=2, dev_end="2030-01-01"), tones


def test_tone_test_finds_a_planted_positive_slope():
    reaction, tones = tone_market(slope=5.0)
    res = tone_test(reaction, tones, "DGS2", dev_end="2030-01-01", n_perm=2000, seed=1)
    assert res["b"] == pytest.approx(5.0, abs=0.5)
    assert res["p_value"] < 0.01
    assert res["n"] == len(tones)
    assert res["bp_per_sd"] == pytest.approx(res["b"] * tones["tone_change"].std(ddof=1))


def test_tone_test_is_one_sided():
    reaction, tones = tone_market(slope=-5.0)
    res = tone_test(reaction, tones, "DGS2", dev_end="2030-01-01", n_perm=2000, seed=1)
    assert res["b"] < 0
    assert res["p_value"] > 0.99


def test_tone_test_finds_nothing_without_a_link():
    reaction, tones = tone_market(slope=0.0)
    res = tone_test(reaction, tones, "DGS2", dev_end="2030-01-01", n_perm=2000, seed=1)
    assert 0.05 < res["p_value"] < 0.95


def test_tone_test_is_reproducible_and_reads_the_chosen_offset():
    reaction, tones = tone_market(slope=5.0)
    a = tone_test(reaction, tones, "DGS2", dev_end="2030-01-01", n_perm=500, seed=7)
    assert a == tone_test(reaction, tones, "DGS2", dev_end="2030-01-01", n_perm=500, seed=7)
    # Day -1 carries only the synthetic noise, not the planted slope.
    before = tone_test(reaction, tones, "DGS2", offset=-1, dev_end="2030-01-01", n_perm=500, seed=7)
    assert before["offset"] == -1
    assert abs(before["b"]) < 3.5


def test_tone_test_needs_the_held_out_period_by_name():
    reaction, tones = tone_market(slope=5.0)
    dev_end = tones["release_date"].iloc[40]
    with pytest.raises(ValueError, match="held-out"):
        tone_test(reaction, tones, "DGS2", dev_end=dev_end, period="holdout")
    dev = tone_test(reaction, tones, "DGS2", dev_end=dev_end, n_perm=100, seed=1)
    held = tone_test(reaction, tones, "DGS2", dev_end=dev_end, period="holdout", allow_holdout=True,
                     n_perm=100, seed=1)
    assert dev["n"] == 41
    assert held["n"] == len(tones) - 41


def plant(reaction, tones, offset, slope, seed=5):
    """Overwrite the DGS2 change on trading day `offset` with `slope` x tone change plus small noise."""
    out = reaction.copy()
    rng = np.random.default_rng(seed)
    rows = (out["series"] == "DGS2") & (out["offset"] == offset)
    tone = out.loc[rows, ["release_date"]].merge(tones[["release_date", "tone_change"]], on="release_date", how="left")
    out.loc[rows, "change_bp"] = slope * tone["tone_change"].to_numpy() + rng.normal(0, 0.1, rows.sum())
    return out


def test_placebo_table_runs_step_2_on_every_day_around_the_release():
    reaction, tones = tone_market(slope=5.0)
    table = placebo_table(reaction, tones, "DGS2", offsets=2, dev_end="2030-01-01", n_perm=500, seed=1)
    assert list(table["offset"]) == [-2, -1, 0, 1, 2]
    day0 = tone_test(reaction, tones, "DGS2", dev_end="2030-01-01", n_perm=500, seed=1)
    assert table.loc[table["offset"] == 0, "b"].item() == pytest.approx(day0["b"])
    assert table.loc[table["offset"] == 0, "p_value"].item() == pytest.approx(day0["p_value"])


def test_placebo_flags_nothing_when_only_day_0_moves():
    reaction, tones = tone_market(slope=5.0)
    table = placebo_table(reaction, tones, "DGS2", offsets=2, dev_end="2030-01-01", n_perm=2000, seed=1)
    assert not table["as_strong_as_day0"].any()


def test_placebo_flags_a_pre_release_day_as_strong_as_day_0():
    reaction, tones = tone_market(slope=5.0)
    reaction = plant(reaction, tones, offset=-1, slope=8.0)
    table = placebo_table(reaction, tones, "DGS2", offsets=2, dev_end="2030-01-01", n_perm=2000, seed=1)
    assert table.set_index("offset")["as_strong_as_day0"].to_dict() == {-2: False, -1: True, 0: False, 1: False, 2: False}


def test_placebo_never_flags_a_day_after_the_release():
    reaction, tones = tone_market(slope=5.0)
    reaction = plant(reaction, tones, offset=1, slope=8.0)
    table = placebo_table(reaction, tones, "DGS2", offsets=2, dev_end="2030-01-01", n_perm=2000, seed=1)
    assert table.loc[table["offset"] == 1, "p_value"].item() < 0.01
    assert not table["as_strong_as_day0"].any()


def test_placebo_needs_a_significant_pre_release_day():
    reaction, tones = tone_market(slope=0.0)
    reaction = plant(reaction, tones, offset=-1, slope=0.0)
    table = placebo_table(reaction, tones, "DGS2", offsets=2, dev_end="2030-01-01", n_perm=2000, seed=1)
    assert not table["as_strong_as_day0"].any()


def test_placebo_needs_the_held_out_period_by_name():
    reaction, tones = tone_market(slope=5.0)
    with pytest.raises(ValueError, match="allow_holdout"):
        placebo_table(reaction, tones, "DGS2", offsets=1, dev_end="2005-06-30", period="holdout", n_perm=100)


def test_drift_changes_sum_days_1_to_n_and_drop_incomplete_windows():
    rd = pd.to_datetime(["2010-01-05", "2010-02-05"])
    rows = [(rd[0], "DGS2", o, v) for o, v in [(-1, 9.0), (0, 9.0), (1, 1.0), (2, 2.0), (3, 4.0)]]
    rows += [(rd[1], "DGS2", o, v) for o, v in [(0, 9.0), (1, 1.0), (2, np.nan)]]
    rows += [(rd[0], "DGS10", 1, 50.0)]
    reaction = pd.DataFrame(rows, columns=["release_date", "series", "offset", "change_bp"])
    out = drift_changes(reaction, "DGS2", days=3)
    assert list(out["release_date"]) == [rd[0]]
    assert out["drift_bp"].item() == 7.0


def test_trade_rule_trades_the_tone_direction_and_charges_the_cost():
    r = trade_rule(np.array([0.2, -0.1, 0.0, 0.3]), np.array([3.0, 2.0, 5.0, -1.0]), cost_bp=0.5)
    # trades: +3, -2, (no trade), -1 gross; net 2.5, -2.5, -1.5
    assert r["n_trades"] == 3 and r["n_no_trade"] == 1
    assert r["gross_mean_bp"] == pytest.approx(0.0)
    assert r["net_mean_bp"] == pytest.approx(-0.5)
    assert r["net_total_bp"] == pytest.approx(-1.5)
    assert r["hit_rate"] == pytest.approx(1 / 3)
    assert r["net_t"] == pytest.approx(-0.5 / (np.std([2.5, -2.5, -1.5], ddof=1) / np.sqrt(3)))


def plant_drift(reaction, tones, slope, days=2, seed=7):
    """Spread `slope` x tone change evenly over DGS2 days 1..days, plus small noise."""
    out = reaction.copy()
    for o in range(1, days + 1):
        out = plant(out, tones, offset=o, slope=slope / days, seed=seed + o)
    return out


def test_drift_test_finds_a_planted_drift_and_reports_the_trade():
    reaction, tones = tone_market(slope=0.0)
    reaction = plant_drift(reaction, tones, slope=6.0)
    r = drift_test(reaction, tones, "DGS2", days=2, cost_bp=0.5, dev_end="2030-01-01", n_perm=2000, seed=1)
    assert r["b"] == pytest.approx(6.0, abs=0.6)
    assert r["p_value"] < 0.01
    assert r["gross_mean_bp"] > 0 and r["net_mean_bp"] == pytest.approx(r["gross_mean_bp"] - 0.5)
    assert r["days"] == 2 and r["cost_bp"] == 0.5


def test_drift_test_finds_nothing_without_a_drift():
    reaction, tones = tone_market(slope=5.0)
    r = drift_test(reaction, tones, "DGS2", days=2, dev_end="2030-01-01", n_perm=2000, seed=1)
    assert r["p_value"] > 0.05


def test_drift_test_needs_the_held_out_period_by_name():
    reaction, tones = tone_market(slope=5.0)
    with pytest.raises(ValueError, match="allow_holdout"):
        drift_test(reaction, tones, "DGS2", days=2, dev_end="2005-06-30", period="holdout", n_perm=100)


# --- Step 5: FRED against the Board's H.15 download ---

H15_TEXT = """"Series Description","2-year","5-year","10-year"
"Unit:","Percent:_Per_Year","Percent:_Per_Year","Percent:_Per_Year"
"Multiplier:","1","1","1"
"Currency:","NA","NA","NA"
"Unique Identifier: ","H15/H15/RIFLGFCY02_N.B","H15/H15/RIFLGFCY05_N.B","H15/H15/RIFLGFCY10_N.B"
"Time Period","RIFLGFCY02_N.B","RIFLGFCY05_N.B","RIFLGFCY10_N.B"
1993-01-04,4.52,5.50,6.71
1993-01-05,ND,ND,ND
1993-01-06,4.49,5.40,6.68
"""


def test_parse_h15_csv_names_columns_like_fred_and_reads_nd_as_missing():
    df = parse_h15_csv(H15_TEXT)
    assert list(df.columns) == ["date", "DGS2", "DGS10"]
    assert df["date"].dt.strftime("%Y-%m-%d").tolist() == ["1993-01-04", "1993-01-05", "1993-01-06"]
    assert df["DGS2"].iloc[0] == 4.52 and df["DGS10"].iloc[2] == 6.68
    assert df.iloc[1][["DGS2", "DGS10"]].isna().all()


def test_parse_h15_csv_fails_loudly_when_a_series_is_missing():
    with pytest.raises(ValueError, match="RIFLGFCY10_N.B"):
        parse_h15_csv(H15_TEXT.replace("RIFLGFCY10_N.B", "RIFLGFCY30_N.B"))


def test_fetch_h15_parses_without_writing():
    session = FakeSession(H15_TEXT)
    df = fetch_h15(session=session)
    url, params = session.calls[0]
    assert len(df) == 3 and "federalreserve.gov" in url and params["rel"] == "H15"


def test_cross_check_is_empty_when_the_sources_agree():
    fred = parse_fred_csv(FRED_TEXT, ["DGS2", "DGS10"]).iloc[1:]
    assert cross_check_yields(fred, parse_h15_csv(H15_TEXT)).empty


def test_cross_check_lists_every_difference():
    fred = parse_fred_csv(FRED_TEXT, ["DGS2", "DGS10"])           # 1992-12-31 is not in H.15
    h15 = parse_h15_csv(H15_TEXT.replace("1993-01-06,4.49", "1993-01-06,4.50").replace("1993-01-05,ND,ND,ND", "1993-01-05,4.51,ND,ND"))
    diff = cross_check_yields(fred, h15)
    rows = {(d.strftime("%Y-%m-%d"), s): k for d, s, k in zip(diff["date"], diff["series"], diff["kind"])}
    assert rows == {
        ("1992-12-31", "DGS2"): "only in FRED", ("1992-12-31", "DGS10"): "only in FRED",
        ("1993-01-05", "DGS2"): "only in H.15",
        ("1993-01-06", "DGS2"): "values differ",
    }
    row = diff[diff["kind"] == "values differ"].iloc[0]
    assert (row["fred"], row["h15"]) == (4.49, 4.50)
