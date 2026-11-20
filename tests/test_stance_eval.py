"""Blind stance eval set (plan section 4): sample drawing and the labelling page."""

import pandas as pd

from fedspeak.audit import build_stance_audit, draw_stance_sample
from fedspeak.extract import text_filename
from fedspeak.match import find_hits
from fedspeak.sentiment import score_hits

DATES = ["1994-02-04", "1996-03-26", "2003-05-06", "2008-12-16", "2012-06-20", "2015-12-16",
         "2020-03-15", "2022-06-15"]


def corpus(tmp_path):
    """Eight meetings over four decades, each with several clauses per keyword."""
    d = tmp_path / "text"
    d.mkdir()
    for n, date in enumerate(DATES):
        text = " ".join(
            f"Members said inflation was firm in district {n}{i}, but employment was soft in area {n}{i}. "
            f"Uncertainty about the outlook {n}{i} remained high."
            for i in range(4))
        (d / text_filename(date)).write_text(text, encoding="utf-8")
    return d


KW = ["inflation", "employment", "uncertainty"]


def test_sample_is_stratified_by_keyword_and_era_with_a_fixed_split(tmp_path):
    s = draw_stance_sample(KW, per_stratum=3, dev_per_stratum=1, seed=7, text_dir=corpus(tmp_path))
    assert set(s.era) == {"1990s", "2000s", "2010s", "2020s"}
    counts = s.groupby(["keyword", "era"]).size()
    assert len(counts) == 12 and (counts == 3).all()
    splits = s.groupby(["keyword", "era"]).split.value_counts().unstack()
    assert (splits["dev"] == 1).all() and (splits["test"] == 2).all()


def test_sample_is_reproducible_and_seed_dependent(tmp_path):
    text_dir = corpus(tmp_path)
    a = draw_stance_sample(KW, per_stratum=3, dev_per_stratum=1, seed=7, text_dir=text_dir)
    b = draw_stance_sample(KW, per_stratum=3, dev_per_stratum=1, seed=7, text_dir=text_dir)
    c = draw_stance_sample(KW, per_stratum=3, dev_per_stratum=1, seed=8, text_dir=text_dir)
    assert a.equals(b)
    assert a.id.tolist() != c.id.tolist()


def test_clause_is_exactly_the_text_the_pipeline_sends_to_the_model(tmp_path):
    text_dir = corpus(tmp_path)
    s = draw_stance_sample(KW, per_stratum=2, dev_per_stratum=1, seed=7, text_dir=text_dir)
    for row in s.itertuples():
        text = (text_dir / text_filename(row.date)).read_text(encoding="utf-8")
        (hit,) = [h for h in find_hits(text, [row.keyword]) if h.start == row.char_start]
        (rec,) = score_hits(text, [hit], mode="clause", lm_path=None)
        assert row.clause == rec["context"]
        assert row.keyword in row.clause.lower()
    # the clause is cut at the contrast word, not the whole sentence
    assert not s[s.keyword == "employment"].clause.str.contains("inflation").any()


def test_duplicate_clauses_are_dropped(tmp_path):
    d = tmp_path / "text"
    d.mkdir()
    # both keywords sit in one clause, so they would give the same text twice
    (d / text_filename("2001-01-31")).write_text(
        "Inflation and employment were both steady. Inflation rose sharply.", encoding="utf-8")
    s = draw_stance_sample(["inflation", "employment"], per_stratum=5, dev_per_stratum=1, seed=1, text_dir=d)
    assert s.clause.is_unique
    assert len(s) == 2


def test_page_is_blind_and_existing_sample_is_reused(tmp_path):
    text_dir = corpus(tmp_path)
    sample_csv = tmp_path / "eval" / "stance_sample.csv"
    page, n = build_stance_audit(KW, per_stratum=2, dev_per_stratum=1, seed=7, sample_csv=sample_csv,
                                 out_dir=tmp_path / "out", text_dir=text_dir)
    html = page.read_text(encoding="utf-8")
    sample = pd.read_csv(sample_csv)
    assert n == len(sample) == 24
    for value in ("Hawkish", "Dovish", "Neutral", "Unclear"):
        assert f'value="{value.lower()}"' in html
    # blind: no dates, no source links, no scores of any kind
    assert not any(date in html for date in sample.date)
    assert "federalreserve.gov" not in html and "score" not in html.lower()

    # a second build reads the saved sample instead of drawing again, even with another seed
    sample.loc[0, ["clause", "sentence", "clause_hit_start", "clause_hit_len", "sentence_clause_start"]] = \
        ["Inflation in a hand edited clause.", "Inflation in a hand edited clause.", 0, 1, 0]
    sample.to_csv(sample_csv, index=False)
    page, _ = build_stance_audit(KW, per_stratum=5, seed=99, sample_csv=sample_csv,
                                 out_dir=tmp_path / "out", text_dir=text_dir)
    assert "<mark>Inflation</mark> in a hand edited clause." in page.read_text(encoding="utf-8")
    assert len(pd.read_csv(sample_csv)) == 24


def test_page_script_joins_csv_lines_with_an_escaped_newline(tmp_path):
    """A raw line break inside the JS string literal is a syntax error that kills the whole script."""
    page, _ = build_stance_audit(KW, per_stratum=1, dev_per_stratum=1, seed=7, sample_csv=tmp_path / "s.csv",
                                 out_dir=tmp_path / "out", text_dir=corpus(tmp_path))
    html = page.read_text(encoding="utf-8")
    assert r'lines.join("\n")' in html     # backslash + n: JS turns it into a newline at run time
    assert 'lines.join("\n")' not in html   # a raw line break inside the string literal
