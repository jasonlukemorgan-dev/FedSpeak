"""Static site export: the data the web page reads, and the files written to output/site."""

import json
import math

import pandas as pd
import pytest

from fedspeak import config
from fedspeak.export import DATA_PREFIX, build_site_data, open_site, split_context, write_site
from fedspeak.metrics import COLUMNS as METRIC_COLUMNS

NAN = float("nan")
DATES = pd.to_datetime(["2020-01-29", "2020-03-15", "2020-04-29"])


def meetings():
    return pd.DataFrame({"date": DATES, "release_date": ["2020-02-19", "", "2020-05-20"],
                         "meeting_type": ["scheduled", "unscheduled", "scheduled"]})


def metrics(keywords=("inflation", "recession"), measures=("frequency", "vader", "lm")):
    rows = []
    for k, kw in enumerate(keywords):
        for measure in measures:
            for i, d in enumerate(DATES):
                value = NAN if (kw == "recession" and i == 0 and measure != "frequency") else 0.1 * (i + 1) + k
                rows.append({"date": d, "keyword": kw, "measure": measure, "value": value, "n": i + 1,
                             "ci_low": NAN, "ci_high": NAN, "trend": value, "trend_ci_low": NAN, "trend_ci_high": NAN,
                             "ewma": value, "zscore": NAN if i < 2 else 1.5})
    # Document-level rows are not shown by the page and must not break the export.
    rows.append({"date": DATES[0], "keyword": "(document)", "measure": "lm", "value": 0.0, "n": NAN})
    return pd.DataFrame(rows).reindex(columns=METRIC_COLUMNS)


def hits(scores=(-0.9, -0.5, 0.0, 0.3, 0.8), lm=True):
    rows = [{"date": DATES[1], "keyword": "inflation", "matched": "Inflation", "score": s,
             "context": f"Inflation was clause {j} here."} for j, s in enumerate(scores)]
    df = pd.DataFrame(rows)
    if lm:
        df["lm_tone"] = [0.5, -0.5, 0.2, -0.9, 0.0][: len(df)]
    return df


def events():
    return pd.DataFrame({
        "date": pd.to_datetime(["2019-01-01", "2020-02-01", "2020-03-15"]),
        "end_date": pd.to_datetime([None, "2020-04-30", None]),
        "kind": ["first_cut", "recession", "first_cut"],
        "label": ["Too early", "COVID recession", "Emergency cut"],
        "source": ["https://a", "https://b", "https://c"], "note": ["", "", ""]})


def study():
    rows = []
    for off, ch in [(-1, NAN), (0, 0.25), (1, -0.5)]:
        rows.append({"event": "COVID recession", "kind": "recession", "keyword": "inflation", "measure": "vader",
                     "offset": off, "change": ch, "baseline": 0.1, "baseline_meetings": 5})
    return pd.DataFrame(rows)


def build(**kw):
    args = dict(meetings=meetings(), metrics=metrics(), hits=hits(), events=events(), study=study(),
                keywords=["inflation", "recession"], sentences_per_side=2)
    args.update(kw)
    return build_site_data(**args)


# --- Data ---

def test_series_follow_meeting_order_and_nan_becomes_null():
    data = build()
    assert [m["d"] for m in data["meetings"]] == ["2020-01-29", "2020-03-15", "2020-04-29"]
    assert data["meetings"][1] == {"d": "2020-03-15", "r": None, "t": "unscheduled"}
    vader = data["series"]["recession"]["vader"]
    assert vader["value"][0] is None and vader["value"][2] == pytest.approx(1.3)
    assert vader["zscore"] == [None, None, 1.5]
    assert vader["n"] == [1, 2, 3]
    json.dumps(data, allow_nan=False)  # a NaN anywhere would make the file invalid JSON


def test_keywords_come_from_the_argument_not_the_config():
    data = build(metrics=metrics(keywords=("tariff",)), hits=hits().iloc[:0], keywords=["tariff"], study=study().iloc[:0])
    assert data["keywords"] == ["tariff"]
    assert list(data["series"]) == ["tariff"]


def test_measures_listed_are_the_ones_the_run_produced():
    data = build(metrics=metrics(measures=("frequency", "vader")), hits=hits(lm=False))
    assert [m["id"] for m in data["measures"]] == ["frequency", "vader"]
    assert data["measures"][0]["tone"] is False and data["measures"][1]["tone"] is True
    sent = data["sentences"]["inflation|1"]
    assert all(set(s["scores"]) == {"vader"} for s in sent)


def test_metrics_out_of_line_with_the_meetings_raise():
    bad = metrics()
    bad = bad[~((bad["keyword"] == "inflation") & (bad["measure"] == "vader") & (bad["date"] == DATES[1]))]
    with pytest.raises(ValueError, match="inflation.*vader"):
        build(metrics=bad)


def test_sentences_keep_the_most_negative_and_positive_for_every_tone_measure():
    data = build()
    sent = data["sentences"]["inflation|1"]
    picked = {s["post"] for s in sent}
    # VADER extremes: clauses 0, 1 (negative) and 3, 4 (positive); LM extremes add clause 2 (+0.2 is 2nd most positive)
    # and keep 3 (-0.9) and 1 (-0.5); every clause appears once.
    assert picked == {f" was clause {j} here." for j in range(5)}
    assert len(sent) == 5
    assert [s["scores"]["vader"] for s in sent] == sorted(s["scores"]["vader"] for s in sent)
    assert sent[0]["mid"] == "Inflation" and sent[0]["pre"] == ""


def test_sentences_are_not_capped_when_per_side_is_none():
    data = build(hits=hits(lm=False), metrics=metrics(measures=("frequency", "vader")), sentences_per_side=1)
    assert len(data["sentences"]["inflation|1"]) == 2
    data = build(hits=hits(lm=False), metrics=metrics(measures=("frequency", "vader")), sentences_per_side=None)
    assert len(data["sentences"]["inflation|1"]) == 5


def test_split_context_highlights_the_match_and_trims_long_text():
    assert split_context("Core INFLATION rose.", "inflation", 100) == ["Core ", "INFLATION", " rose."]
    pre, mid, post = split_context("a" * 300 + " inflation " + "b" * 300, "inflation", 101)
    assert mid == "inflation"
    assert pre.startswith("…") and post.endswith("…")
    assert len(pre) + len(mid) + len(post) <= 101 + 2
    assert split_context("no match here", "inflation", 100) == ["no match here", "", ""]


def test_split_context_uses_the_hit_position_from_the_matcher():
    # words_left (hits.csv) is the hit's word index in the context, so the third word is marked, not the first.
    assert split_context("inflation and inflation's rise", "inflation", 100, words_left=2) == \
        ["inflation and ", "inflation", "'s rise"]
    # Without a position (or a NaN one) it falls back to the first whole-word match.
    assert split_context("inflation and inflation", "inflation", 100, words_left=NAN)[0] == ""


def test_split_context_highlights_the_whole_word_not_a_longer_word_containing_it():
    # The hit is the second word; "Inflationary" is not a hit for the matcher, so it must not be highlighted.
    assert split_context("Inflationary pressures eased and inflation fell.", "inflation", 100) == \
        ["Inflationary pressures eased and ", "inflation", " fell."]


def test_events_are_pinned_to_meetings_and_out_of_range_ones_dropped():
    data = build()
    by_label = {e["label"]: e for e in data["events"]}
    assert set(by_label) == {"COVID recession", "Emergency cut"}
    assert by_label["COVID recession"] == {"label": "COVID recession", "kind": "recession", "d": "2020-02-01",
                                           "e": "2020-04-30", "i": 1, "lag": 43, "source": "https://b"}
    assert by_label["Emergency cut"]["e"] is None and by_label["Emergency cut"]["i"] == 1


def test_event_study_is_nested_by_keyword_measure_and_episode():
    data = build()
    ep = data["event_study"]["inflation"]["vader"]["COVID recession"]
    offsets = data["settings"]["event_offsets"]
    assert offsets == list(range(-config.EVENT_BEFORE, config.EVENT_AFTER + 1))
    assert ep["change"][offsets.index(-1)] is None
    assert ep["change"][offsets.index(1)] == -0.5
    assert ep["change"][offsets.index(-config.EVENT_BEFORE)] is None  # offsets outside the data stay empty
    assert ep["baseline"] == 0.1 and ep["base_n"] == 5


def test_settings_mirror_the_config():
    s = build()["settings"]
    assert s["trend_window"] == config.TREND_WINDOW
    assert s["z_window"] == config.ZSCORE_WINDOW
    assert s["ci_min_hits"] == config.CI_MIN_HITS
    assert s["ci_level"] == config.CI_LEVEL
    assert s["event_min_baseline"] == config.EVENT_MIN_BASELINE


# --- Files ---

def test_write_site_copies_the_page_and_writes_loadable_data(tmp_path):
    out = write_site(build(), out_dir=tmp_path / "site")
    assert (out / "index.html").exists() and (out / "app.js").exists() and (out / "style.css").exists()
    text = (out / "data.js").read_text(encoding="utf-8")
    assert text.startswith(DATA_PREFIX)
    data = json.loads(text[len(DATA_PREFIX):].rstrip().rstrip(";"))
    assert data["keywords"] == ["inflation", "recession"]


def test_open_site_opens_the_written_page_in_the_browser(tmp_path):
    out = write_site(build(), out_dir=tmp_path / "site")
    opened = []
    uri = open_site(out, opener=opened.append)
    assert opened == [uri] and uri == (out / "index.html").resolve().as_uri()


def test_committed_page_works_offline():
    # The page opens from disk: data comes from data.js, and no script is loaded from the network.
    html = (config.WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert '<script src="data.js"></script>' in html and '<script src="app.js"></script>' in html
    assert "<script src=\"http" not in html and "fetch(" not in (config.WEB_DIR / "app.js").read_text(encoding="utf-8")


def test_page_hardcodes_no_keyword():
    for name in ("index.html", "app.js"):
        text = (config.WEB_DIR / name).read_text(encoding="utf-8").lower()
        for kw in config.KEYWORDS:
            assert kw not in text, f"{name} mentions {kw!r}"
