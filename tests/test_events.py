"""Episode list (data/events.csv), pinning to meetings, and the event study table."""

import math

import pandas as pd
import pytest

from fedspeak.config import EVENTS_CSV, MANIFEST_CSV
from fedspeak.events import COLUMNS, event_study, load_events, pin_events

NAN = float("nan")


def write_events(tmp_path, rows):
    path = tmp_path / "events.csv"
    pd.DataFrame(rows, columns=["date", "end_date", "kind", "label", "source", "note"]).to_csv(path, index=False)
    return path


# --- The committed list ---

def test_committed_events_load_with_a_source_for_every_row():
    ev = load_events()
    assert ev["kind"].value_counts().to_dict() == {"first_cut": 6, "first_hike": 5, "recession": 3}
    assert ev["source"].str.startswith("https://").all()


def test_committed_events_pin_to_the_meeting_that_made_the_decision():
    # The 1999 meeting is dated by its first day; the 2001 cut came on a call between meetings.
    meetings = pd.read_csv(MANIFEST_CSV, parse_dates=["meeting_date"])["meeting_date"]
    pinned = pin_events(load_events(), meetings).set_index("label")
    assert len(pinned) == 14
    assert pinned.loc["First hike 1999", "event_meeting"] == pd.Timestamp("1999-06-29")
    assert pinned.loc["First cut 2001", "event_meeting"] == pd.Timestamp("2001-01-31")
    turns = pinned[pinned["kind"] != "recession"].drop(index="First cut 2001")
    assert turns["pin_lag_days"].abs().max() <= 1, turns["pin_lag_days"]


# --- Checks on the file ---

@pytest.mark.parametrize("row, message", [
    (["2001-03-01", "2001-11-30", "slump", "A", "src", ""], "kind must be one of"),
    (["2001-03-01", "", "recession", "A", "src", ""], "need an end_date"),
    (["2004-06-30", "2004-07-30", "first_hike", "A", "src", ""], "must not have one"),
    (["2004-06-30", "", "first_hike", "A", "", ""], "label and a source"),
    (["2001-03-01", "2000-11-30", "recession", "A", "src", ""], "end_date before date"),
])
def test_bad_event_rows_are_rejected(tmp_path, row, message):
    with pytest.raises(ValueError, match=message):
        load_events(write_events(tmp_path, [row]))


def test_duplicate_labels_are_rejected(tmp_path):
    row = ["2004-06-30", "", "first_hike", "A", "src", ""]
    with pytest.raises(ValueError, match="duplicate labels"):
        load_events(write_events(tmp_path, [row, row]))


# --- Pinning ---

MEETINGS = pd.to_datetime(["2020-01-01", "2020-02-01", "2020-03-01", "2020-04-01"])


def events(*dates):
    return pd.DataFrame({"date": pd.to_datetime(list(dates)), "kind": "first_cut",
                         "label": [f"e{i}" for i in range(len(dates))]})


def test_event_between_meetings_pins_to_the_next_one():
    pinned = pin_events(events("2020-02-10"), MEETINGS)
    assert pinned.loc[0, "event_meeting"] == pd.Timestamp("2020-03-01")
    assert pinned.loc[0, "pin_lag_days"] == 20  # 2020 is a leap year


def test_slack_keeps_a_second_day_decision_at_its_own_meeting():
    assert pin_events(events("2020-02-02"), MEETINGS, slack_days=1).loc[0, "event_meeting"] == pd.Timestamp("2020-02-01")
    assert pin_events(events("2020-02-02"), MEETINGS, slack_days=0).loc[0, "event_meeting"] == pd.Timestamp("2020-03-01")


def test_events_outside_the_meetings_are_dropped():
    pinned = pin_events(events("2019-06-01", "2020-01-01", "2020-05-01"), MEETINGS)
    assert list(pinned["label"]) == ["e1"]


# --- Event study ---

def metrics_table(keyword, measure, values, n=None):
    dates = pd.date_range("2020-01-01", periods=len(values), freq="MS")
    return pd.DataFrame({"date": dates, "keyword": keyword, "measure": measure, "value": values,
                         "n": n if n is not None else [1.0] * len(values)})


def one_event(date):
    return pd.DataFrame({"date": [pd.Timestamp(date)], "kind": ["recession"], "label": ["E"]})


def test_change_is_measured_from_the_plain_mean_of_the_meetings_before():
    m = metrics_table("inflation", "frequency", [1.0, 2.0, 3.0, 10.0, 4.0])
    out = event_study(m, one_event("2020-04-01"), before=3, after=1, min_baseline=2)
    assert list(out.columns) == COLUMNS
    assert list(out["offset"]) == [-3, -2, -1, 0, 1]
    assert out["baseline"].iloc[0] == pytest.approx(2.0)
    assert list(out["change"]) == pytest.approx([-1.0, 0.0, 1.0, 8.0, 2.0])


def test_tone_baseline_pools_every_mention():
    # 1 mention at +1.0 and 3 at -1.0: pooled mean -0.5, a mean of meeting means would give 0.
    m = metrics_table("inflation", "vader", [1.0, -1.0, 0.2], n=[1, 3, 5])
    out = event_study(m, one_event("2020-03-01"), before=2, after=0, min_baseline=2)
    assert out["baseline"].iloc[0] == pytest.approx(-0.5)
    assert out.loc[out["offset"] == 0, "change"].iloc[0] == pytest.approx(0.7)


def test_meetings_without_mentions_stay_missing_and_a_thin_baseline_is_missing():
    m = metrics_table("recession", "vader", [NAN, -0.4, NAN, -0.2, NAN], n=[0, 2, 0, 2, 0])
    out = event_study(m, one_event("2020-04-01"), before=3, after=1, min_baseline=2)
    assert out["baseline_meetings"].iloc[0] == 1
    assert out["baseline"].isna().all() and out["change"].isna().all()
    loose = event_study(m, one_event("2020-04-01"), before=3, after=1, min_baseline=1)
    assert loose["baseline"].iloc[0] == pytest.approx(-0.4)
    assert math.isnan(loose.loc[loose["offset"] == 1, "change"].iloc[0])


def test_window_is_cut_short_at_the_edges_of_the_data():
    m = metrics_table("inflation", "frequency", [1.0, 2.0, 3.0])
    out = event_study(m, one_event("2020-02-01"), before=8, after=8, min_baseline=1)
    assert list(out["offset"]) == [-1, 0, 1]


# --- Dashboard shading ---

def test_dashboard_shades_every_recession_from_the_event_list(tmp_path, monkeypatch):
    import fedspeak.dashboard as dashboard
    from test_metrics import KW, run_corpus

    monkeypatch.setattr(dashboard, "DASHBOARD_HTML", tmp_path / "dash.html")
    df, _ = run_corpus(tmp_path)
    ev = write_events(tmp_path, [
        ["2001-03-01", "2001-11-30", "recession", "R1", "src", ""],
        ["2020-02-01", "2020-04-30", "recession", "R2", "src", ""],
        ["2022-03-16", "", "first_hike", "H", "src", ""],
    ])
    fig = dashboard.build_dashboard(df.copy(), KW, measure="vader", show=False, events=load_events(ev))
    starts = sorted({str(s.x0)[:10] for s in fig.layout.shapes if s.type == "rect"})
    assert starts == ["2001-03-01", "2020-02-01"]
