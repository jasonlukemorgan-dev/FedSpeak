"""Episodes (data/events.csv) and the event study built on the metrics table.

Each event is pinned to a meeting, and every keyword and measure is then read in event
time: offsets in meetings from that meeting (EVENT_BEFORE before to EVENT_AFTER after).
`change` is the meeting's value minus the episode's own baseline, the mean of the
EVENT_BEFORE meetings before the event, so episodes from different decades share a zero.

Pinning: the first meeting dated on or after the event date minus EVENT_PIN_SLACK_DAYS.
The slack exists because a few two-day meetings in the manifest are dated by their first
day (the Fed's file name), so a decision on the second day would otherwise pin to the
next meeting. `pin_lag_days` records the gap for every event.

NaN means "no mentions", as in metrics.py: it never becomes 0 in a baseline or a change.
"""

import pandas as pd

from fedspeak.config import EVENT_AFTER, EVENT_BEFORE, EVENT_MIN_BASELINE, EVENT_PIN_SLACK_DAYS, EVENTS_CSV
from fedspeak.metrics import DOCUMENT, KEYWORD_MEASURES

KINDS = ("recession", "first_hike", "first_cut")
EVENT_COLUMNS = ["date", "end_date", "kind", "label", "source", "note"]
COLUMNS = ["event", "kind", "event_date", "event_meeting", "pin_lag_days", "offset", "date", "keyword",
           "measure", "value", "n", "baseline", "baseline_meetings", "change"]


def load_events(path=EVENTS_CSV):
    """Read and check the episode list. Raises ValueError naming the bad row."""
    ev = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in EVENT_COLUMNS if c not in ev.columns]
    if missing:
        raise ValueError(f"{path}: missing columns {missing}")
    for i, row in ev.iterrows():
        where = f"{path} row {i + 2} ({row['label'] or row['date']})"
        if row["kind"] not in KINDS:
            raise ValueError(f"{where}: kind must be one of {KINDS}, not {row['kind']!r}")
        if not row["label"] or not row["source"]:
            raise ValueError(f"{where}: every event needs a label and a source")
        if (row["kind"] == "recession") != bool(row["end_date"]):
            raise ValueError(f"{where}: recessions need an end_date, other events must not have one")
    if ev["label"].duplicated().any():
        raise ValueError(f"{path}: duplicate labels {sorted(ev.loc[ev['label'].duplicated(), 'label'])}")
    ev["date"] = pd.to_datetime(ev["date"], format="%Y-%m-%d")
    ev["end_date"] = pd.to_datetime(ev["end_date"].replace("", None), format="%Y-%m-%d")
    bad = ev[ev["end_date"] < ev["date"]]
    if not bad.empty:
        raise ValueError(f"{path}: end_date before date for {list(bad['label'])}")
    return ev.sort_values("date").reset_index(drop=True)


def pin_events(events, meeting_dates, slack_days=EVENT_PIN_SLACK_DAYS):
    """Add `meeting_index`, `event_meeting` and `pin_lag_days`; drop events outside the meetings.

    An event dated before the first meeting is outside the analysis range, not an event at
    that meeting, so it is dropped like one after the last meeting.
    """
    dates = pd.Series(pd.to_datetime(meeting_dates)).sort_values().reset_index(drop=True)
    slack = pd.Timedelta(days=slack_days)
    rows = []
    for _, ev in events.iterrows():
        if dates.empty or ev["date"] < dates.iloc[0]:
            continue
        i = int(dates.searchsorted(ev["date"] - slack))
        if i >= len(dates):
            continue
        rows.append({**ev.to_dict(), "meeting_index": i, "event_meeting": dates.iloc[i],
                     "pin_lag_days": (dates.iloc[i] - ev["date"]).days})
    return pd.DataFrame(rows, columns=[*events.columns, "meeting_index", "event_meeting", "pin_lag_days"])


def _pooled(measure, keyword):
    # Tone per keyword pools every mention (as metrics.pooled_trend); frequency and document measures do not.
    return keyword != DOCUMENT and KEYWORD_MEASURES.get(measure, ("", None))[1] is not None


def event_study(metrics, events, before=EVENT_BEFORE, after=EVENT_AFTER, min_baseline=EVENT_MIN_BASELINE,
                slack_days=EVENT_PIN_SLACK_DAYS):
    """Event-time table (COLUMNS): one row per event, offset, keyword and measure.

    `baseline` is the mean over the `before` meetings before the event (tone pooled over
    mentions), NaN when fewer than `min_baseline` of them have a value. Offsets that fall
    outside the meetings are left out, so an event near either end has a shorter window.
    """
    metrics = metrics.assign(date=pd.to_datetime(metrics["date"]))
    meeting_dates = pd.Series(sorted(metrics["date"].unique()))
    pinned = pin_events(events, meeting_dates, slack_days)
    frames = []
    for (keyword, measure), g in metrics.groupby(["keyword", "measure"], sort=False):
        g = g.set_index("date").reindex(meeting_dates)
        values = g["value"].to_numpy(dtype=float)
        n = g["n"].to_numpy(dtype=float)
        pooled = _pooled(measure, keyword)
        for _, ev in pinned.iterrows():
            i = ev["meeting_index"]
            lo, hi = max(0, i - before), min(len(meeting_dates) - 1, i + after)
            base_v, base_n = values[lo:i], n[lo:i]
            has = ~pd.isna(base_v)
            if has.sum() < min_baseline:
                baseline = float("nan")
            elif pooled:
                baseline = float((base_v[has] * base_n[has]).sum() / base_n[has].sum())
            else:
                baseline = float(base_v[has].mean())
            idx = range(lo, hi + 1)
            frames.append(pd.DataFrame({
                "event": ev["label"], "kind": ev["kind"], "event_date": ev["date"],
                "event_meeting": ev["event_meeting"], "pin_lag_days": ev["pin_lag_days"],
                "offset": [j - i for j in idx], "date": meeting_dates.iloc[lo:hi + 1].to_numpy(),
                "keyword": keyword, "measure": measure, "value": values[lo:hi + 1], "n": n[lo:hi + 1],
                "baseline": baseline, "baseline_meetings": int(has.sum()),
                "change": values[lo:hi + 1] - baseline,
            }))
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    return pd.concat(frames, ignore_index=True)[COLUMNS]
