"""Treasury yields around minutes releases: the market test pre-registered in `docs/plan.md` section 5.

Yields come from FRED's public CSV download (no API key) and are committed to `data/market/`;
step 5 checks them against the Board's own H.15 download, which is fetched each time and not kept.
Changes are in basis points, close to close, measured from the previous trading day with a value
(FRED leaves holidays blank). Offsets count trading days, not calendar days.

Periods: releases up to `YIELD_TEST_DEV_END` are the development period, where every choice is made.
Later releases are held out and run once at the end; functions refuse them unless asked by name.
"""

from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd

from fedspeak.config import (
    DRIFT_DAYS, FETCH_START_YEAR, H15_SERIES, MANIFEST_CSV, OUTPUT_CSV, PERMUTATION_SEED, PERMUTATIONS, RELEASE_REACTION_CSV, TRADE_COST_BP,
    TREASURY_YIELDS_CSV, YIELD_CROSSCHECK_CSV, YIELD_OFFSETS, YIELD_SERIES, YIELD_TEST_DEV_END, YIELD_TEST_FIRST_MEETING,
)

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
# Board Data Download Program, H.15 package "Treasury constant maturities, nominal, daily" (all maturities).
# The series hash is the Board's own id for that package, copied from the download page.
H15_CSV_URL = "https://www.federalreserve.gov/datadownload/Output.aspx"
H15_PARAMS = {"rel": "H15", "series": "bf17364827e38702b42a58cf8eaa3f78", "lastobs": "", "from": "", "to": "",
              "filetype": "csv", "label": "include", "layout": "seriescolumn"}
PERIODS = ("dev", "holdout")


# --- Download ---

def parse_fred_csv(text, series):
    """FRED graph CSV to columns `date` plus one per series; blanks and "." become NaN."""
    df = pd.read_csv(StringIO(text))
    date_col = next((c for c in ("observation_date", "DATE") if c in df.columns), None)
    if date_col is None:
        raise ValueError(f"no date column in FRED download: {list(df.columns)}")
    missing = [s for s in series if s not in df.columns]
    if missing:
        raise ValueError(f"series not in FRED download: {missing}")
    out = df[[date_col] + list(series)].rename(columns={date_col: "date"})
    out["date"] = pd.to_datetime(out["date"])
    for s in series:
        out[s] = pd.to_numeric(out[s], errors="coerce")
    return out


def fetch_yields(series=YIELD_SERIES, path=TREASURY_YIELDS_CSV, start=f"{FETCH_START_YEAR}-01-01", session=None):
    """Download daily yields from FRED and write them to `path` from `start` on."""
    if session is None:
        # Plain session with requests' own User-Agent: FRED stalled requests carrying the
        # project's federalreserve.gov User-Agent (2026-12-04), and answered the library default.
        import requests
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry
        session = requests.Session()
        retry = Retry(total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504])
        session.mount("https://", HTTPAdapter(max_retries=retry))
    resp = session.get(FRED_CSV_URL, params={"id": ",".join(series), "cosd": start}, timeout=30)
    resp.raise_for_status()
    df = parse_fred_csv(resp.text, series)
    df = df[df["date"] >= pd.Timestamp(start)].reset_index(drop=True)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, date_format="%Y-%m-%d")
    return df


def load_yields(path=TREASURY_YIELDS_CSV):
    return pd.read_csv(path, parse_dates=["date"])


# --- Step 5: cross-check against the Board's H.15 download ---

def parse_h15_csv(text, series=H15_SERIES):
    """H.15 Data Download CSV to `date` plus one column per FRED name; "ND" (no data) becomes NaN.

    The file has five label rows, then a "Time Period" row holding the Board's series ids.
    """
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith('"Time Period"')), None)
    if start is None:
        raise ValueError("no 'Time Period' header in H.15 download")
    df = pd.read_csv(StringIO("\n".join(lines[start:])), dtype=str)
    missing = [h for h in series.values() if h not in df.columns]
    if missing:
        raise ValueError(f"series not in H.15 download: {missing}")
    out = df[["Time Period", *series.values()]].rename(columns={"Time Period": "date", **{h: f for f, h in series.items()}})
    out["date"] = pd.to_datetime(out["date"])
    for f in series:
        out[f] = pd.to_numeric(out[f], errors="coerce")
    return out


def fetch_h15(series=H15_SERIES, session=None):
    """Download the H.15 daily Treasury yields from the Board. Returned, not written: the committed file stays FRED's."""
    if session is None:
        from fedspeak.fetch import make_session
        session = make_session()
    resp = session.get(H15_CSV_URL, params=H15_PARAMS, timeout=60)
    resp.raise_for_status()
    return parse_h15_csv(resp.text, series)


def cross_check_yields(fred, h15, series=YIELD_SERIES):
    """Every FRED day and series where H.15 disagrees: `date, series, fred, h15, kind`.

    Compared on FRED's dates only (H.15 starts earlier). A value present on one side and missing on
    the other is listed, as is any value difference; both missing counts as agreement.
    """
    m = fred[["date", *series]].merge(h15[["date", *series]], on="date", how="left", suffixes=("_fred", "_h15"))
    parts = []
    for s in series:
        a, b = m[f"{s}_fred"], m[f"{s}_h15"]
        kind = pd.Series(pd.NA, index=m.index, dtype="object")
        kind[a.notna() & b.isna()] = "only in FRED"
        kind[a.isna() & b.notna()] = "only in H.15"
        kind[a.notna() & b.notna() & ((a - b).abs() > 1e-9)] = "values differ"
        keep = kind.notna()
        parts.append(pd.DataFrame({"date": m.loc[keep, "date"], "series": s, "fred": a[keep], "h15": b[keep], "kind": kind[keep]}))
    return pd.concat(parts, ignore_index=True).sort_values(["date", "series"], ignore_index=True)


def yield_cross_check(fred_path=TREASURY_YIELDS_CSV, out_csv=YIELD_CROSSCHECK_CSV, session=None):
    """Step 5: download H.15, compare it with the committed FRED file, write and print the differences."""
    fred = load_yields(fred_path)
    diff = cross_check_yields(fred, fetch_h15(session=session))
    out_csv = Path(out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    diff.to_csv(out_csv, index=False, date_format="%Y-%m-%d")
    print(f"Step 5: FRED against H.15 on {len(fred)} FRED days ({fred['date'].min().date()} to {fred['date'].max().date()})")
    if diff.empty:
        print("  identical: no differences")
    else:
        print(diff.groupby(["series", "kind"]).size().rename("days").to_string())
        print(f"  every difference: {out_csv}")
    return diff


# --- Changes and release dates ---

def daily_changes(yields, series=YIELD_SERIES):
    """Long table `series, date, level, change_bp`, one row per trading day with a value."""
    parts = []
    for s in series:
        lv = yields[["date", s]].dropna().sort_values("date")
        part = pd.DataFrame({"series": s, "date": lv["date"].to_numpy(), "level": lv[s].to_numpy()})
        part["change_bp"] = (part["level"].diff() * 100).round(6)
        parts.append(part.iloc[1:])
    return pd.concat(parts, ignore_index=True)


def release_dates(manifest, first_meeting=YIELD_TEST_FIRST_MEETING):
    """Minutes releases in the test sample, one row per release, sorted by release date."""
    rel = manifest.loc[manifest["meeting_date"] >= pd.Timestamp(first_meeting),
                       ["meeting_date", "release_date", "meeting_type"]]
    if rel["release_date"].isna().any():
        raise ValueError(f"meetings without a release date: {list(rel.loc[rel['release_date'].isna(), 'meeting_date'])}")
    early = rel[rel["release_date"] <= rel["meeting_date"]]
    if len(early):
        raise ValueError(f"release on or before its meeting: {list(early['meeting_date'].dt.date)}")
    if not rel["release_date"].is_unique:
        raise ValueError("two meetings share a release date; the release-day test needs one release per day")
    return rel.sort_values("release_date").reset_index(drop=True)


def align_to_trading_days(dates, trading_days):
    """Each date moved to the first trading day on or after it (NaT past the end of the data)."""
    days = pd.DatetimeIndex(sorted(trading_days))
    dates = pd.DatetimeIndex(dates)
    pos = days.searchsorted(dates, side="left")
    trading = pd.DatetimeIndex([days[p] if p < len(days) else pd.NaT for p in pos])
    return pd.DataFrame({"date": dates, "trading_date": trading,
                         "lag_days": (trading - dates).days})


def _period(release_date, dev_end):
    return np.where(pd.DatetimeIndex(release_date) <= pd.Timestamp(dev_end), "dev", "holdout")


# --- Reaction table ---

def release_reaction(changes, releases, offsets=YIELD_OFFSETS, dev_end=YIELD_TEST_DEV_END):
    """One row per release, series and trading-day offset (-offsets to +offsets), cut at the ends of the data."""
    rows = []
    for s, ch in changes.groupby("series", sort=False):
        ch = ch.sort_values("date").reset_index(drop=True)
        aligned = align_to_trading_days(releases["release_date"], ch["date"])
        for rel, trading in zip(releases.itertuples(index=False), aligned["trading_date"]):
            if pd.isna(trading):
                continue
            i = ch.index[ch["date"] == trading][0]
            for o in range(-offsets, offsets + 1):
                if 0 <= i + o < len(ch):
                    rows.append((rel.meeting_date, rel.release_date, s, o, ch.at[i + o, "date"], ch.at[i + o, "change_bp"]))
    table = pd.DataFrame(rows, columns=["meeting_date", "release_date", "series", "offset", "date", "change_bp"])
    table["period"] = _period(table["release_date"], dev_end)
    return table


# --- Step 1: do release days move more? ---

def volatility_test(changes, releases, decisions, series, dev_end=YIELD_TEST_DEV_END, period="dev",
                    allow_holdout=False, n_perm=PERMUTATIONS, seed=PERMUTATION_SEED):
    """Mean absolute change on release days against random sets of other days (decision days left out).

    One-sided permutation p-value: the share of `n_perm` random same-size sets of non-release,
    non-decision trading days in the period whose mean absolute change is at least the release days'.
    """
    if period not in PERIODS:
        raise ValueError(f"period must be one of {PERIODS}")
    if period == "holdout" and not allow_holdout:
        raise ValueError("the held-out period runs once, after every choice is fixed: pass allow_holdout=True")
    dev_end = pd.Timestamp(dev_end)
    ch = changes[changes["series"] == series].sort_values("date")
    rel = releases[_period(releases["release_date"], dev_end) == period]
    aligned = align_to_trading_days(rel["release_date"], ch["date"])["trading_date"].dropna()

    if period == "dev":
        start, end = aligned.min(), dev_end
    else:
        start, end = dev_end + pd.Timedelta(days=1), ch["date"].max()
    in_period = ch[(ch["date"] >= start) & (ch["date"] <= end)]
    is_release = in_period["date"].isin(aligned)
    is_decision = in_period["date"].isin(pd.DatetimeIndex(decisions))
    release_abs = in_period.loc[is_release, "change_bp"].abs().to_numpy()
    pool_abs = in_period.loc[~is_release & ~is_decision, "change_bp"].abs().to_numpy()

    observed = release_abs.mean()
    rng = np.random.default_rng(seed)
    draws = np.array([rng.choice(pool_abs, size=len(release_abs), replace=False).mean() for _ in range(n_perm)])
    return {
        "series": series,
        "period": period,
        "first_date": in_period["date"].min(),
        "last_date": in_period["date"].max(),
        "n_release": int(len(release_abs)),
        "n_other": int(len(pool_abs)),
        "mean_abs_release": float(observed),
        "mean_abs_other": float(pool_abs.mean()),
        "ratio": float(observed / pool_abs.mean()),
        "median_abs_release": float(np.median(release_abs)),
        "median_abs_other": float(np.median(pool_abs)),
        "p_value": float((1 + (draws >= observed).sum()) / (n_perm + 1)),
    }


# --- Step 2: does the tone change move the release-day yield? ---

def ols_hc3(x, y):
    """Least squares y = a + b x with HC3 robust standard errors (MacKinnon and White 1985)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    X = np.column_stack([np.ones_like(x), x])
    bread = np.linalg.inv(X.T @ X)
    beta = bread @ X.T @ y
    resid = y - X @ beta
    leverage = np.einsum("ij,jk,ik->i", X, bread, X)
    meat = (X * ((resid / (1 - leverage)) ** 2)[:, None]).T @ X
    cov = bread @ meat @ bread
    se_b = float(np.sqrt(cov[1, 1]))
    return {"a": float(beta[0]), "b": float(beta[1]), "se_b": se_b, "t_b": float(beta[1] / se_b),
            "n": int(len(x)), "r2": float(1 - (resid @ resid) / ((y - y.mean()) @ (y - y.mean())))}


def tone_changes(analysis, releases, column="doc_lm_tone"):
    """Each release's tone minus the previous release's; the first release is only a baseline."""
    tone = analysis[["date", column]].rename(columns={"date": "meeting_date", column: "tone"})
    out = releases.merge(tone, on="meeting_date", how="left").sort_values("release_date")
    if out["tone"].isna().any():
        raise ValueError(f"releases with no tone: {list(out.loc[out['tone'].isna(), 'meeting_date'].dt.date)}")
    out["tone_change"] = out["tone"].diff()
    return out.iloc[1:].reset_index(drop=True)


def _period_tones(tones, dev_end, period, allow_holdout):
    if period not in PERIODS:
        raise ValueError(f"period must be one of {PERIODS}")
    if period == "holdout" and not allow_holdout:
        raise ValueError("the held-out period runs once, after every choice is fixed: pass allow_holdout=True")
    return tones[_period(tones["release_date"], dev_end) == period]


def _slope_test(data, outcome, n_perm, seed):
    """HC3 fit of `outcome` on tone change, effect per SD, and a one-sided permutation p for b > 0.

    Tone changes are shuffled across the releases `n_perm` times; p is the share of shuffles with a
    slope at least the observed one.
    """
    data = data.dropna(subset=["tone_change", outcome])
    x, y = data["tone_change"].to_numpy(), data[outcome].to_numpy()
    fit = ols_hc3(x, y)
    # Shuffling x keeps its variance, so each shuffled slope is a dot product.
    xc, yc = x - x.mean(), y - y.mean()
    rng = np.random.default_rng(seed)
    shuffled = rng.permuted(np.tile(xc, (n_perm, 1)), axis=1)
    slopes = shuffled @ yc / (xc @ xc)
    sd = float(x.std(ddof=1))
    return data, {
        **fit, "first_release": data["release_date"].min(), "last_release": data["release_date"].max(),
        "sd_tone_change": sd, "bp_per_sd": fit["b"] * sd,
        "p_value": float((1 + (slopes >= fit["b"] - 1e-12).sum()) / (n_perm + 1)),
    }


def tone_test(reaction, tones, series, offset=0, dev_end=YIELD_TEST_DEV_END, period="dev", allow_holdout=False,
              n_perm=PERMUTATIONS, seed=PERMUTATION_SEED):
    """Regress the change on trading day `offset` after each release on that release's tone change."""
    t = _period_tones(tones, dev_end, period, allow_holdout)
    day = reaction[(reaction["series"] == series) & (reaction["offset"] == offset)]
    _, res = _slope_test(t.merge(day[["release_date", "change_bp"]], on="release_date"), "change_bp", n_perm, seed)
    return {"series": series, "period": period, "offset": offset, **res}


# --- Step 3: placebo days around the release ---

def placebo_table(reaction, tones, series, offsets=YIELD_OFFSETS, dev_end=YIELD_TEST_DEV_END, period="dev",
                  allow_holdout=False, n_perm=PERMUTATIONS, seed=PERMUTATION_SEED, alpha=0.05):
    """Step 2's regression on every trading day from -offsets to +offsets, day 0 included for comparison.

    The tone is unknown before the release, so a pre-release day is flagged as strong as day 0 when its
    p-value is below `alpha` and no larger than day 0's, and its effect per SD is at least day 0's in size.
    Days after the release are reported but never flagged: a late reaction is still about the minutes.
    """
    table = pd.DataFrame([tone_test(reaction, tones, series, offset=o, dev_end=dev_end, period=period,
                                    allow_holdout=allow_holdout, n_perm=n_perm, seed=seed)
                          for o in range(-offsets, offsets + 1)])
    day0 = table.loc[table["offset"] == 0].iloc[0]
    table["as_strong_as_day0"] = ((table["offset"] < 0) & (table["p_value"] < alpha)
                                  & (table["p_value"] <= day0["p_value"])
                                  & (table["bp_per_sd"].abs() >= abs(day0["bp_per_sd"])))
    return table


# --- Step 4: drift after the release, as a trade ---

def drift_changes(reaction, series, days=DRIFT_DAYS):
    """Cumulative change over trading days +1 to +days after each release (the release-day close to the
    close `days` later). Releases without a value on every one of those days are dropped."""
    w = reaction[(reaction["series"] == series) & reaction["offset"].between(1, days)]
    g = w.groupby("release_date")["change_bp"].agg(["sum", "count"])
    g = g[g["count"] == days]
    return g["sum"].rename("drift_bp").reset_index()


def trade_rule(signal, outcome_bp, cost_bp=TRADE_COST_BP):
    """Bet on yields moving the way the tone moved: P&L in bp of yield is sign(signal) x outcome, less
    `cost_bp` per round trip. A zero signal means no trade."""
    signal, outcome_bp = np.asarray(signal, float), np.asarray(outcome_bp, float)
    traded = np.sign(signal) != 0
    gross = np.sign(signal[traded]) * outcome_bp[traded]
    net = gross - cost_bp
    n = len(net)
    sd = float(net.std(ddof=1)) if n > 1 else float("nan")
    return {
        "n_trades": int(n), "n_no_trade": int((~traded).sum()), "cost_bp": cost_bp,
        "gross_mean_bp": float(gross.mean()), "net_mean_bp": float(net.mean()), "net_total_bp": float(net.sum()),
        "net_sd_bp": sd, "net_t": float(net.mean() / (sd / np.sqrt(n))), "hit_rate": float((net > 0).mean()),
    }


def drift_test(reaction, tones, series, days=DRIFT_DAYS, cost_bp=TRADE_COST_BP, dev_end=YIELD_TEST_DEV_END,
               period="dev", allow_holdout=False, n_perm=PERMUTATIONS, seed=PERMUTATION_SEED):
    """Step 4: the step 2 regression on the cumulative change over days +1 to +days, and the trade rule:
    enter at the release-day close in the direction of the tone change, exit `days` trading days later."""
    t = _period_tones(tones, dev_end, period, allow_holdout)
    data, res = _slope_test(t.merge(drift_changes(reaction, series, days), on="release_date"), "drift_bp",
                            n_perm, seed)
    return {"series": series, "period": period, "days": days, **res,
            **trade_rule(data["tone_change"], data["drift_bp"], cost_bp)}


# --- Command line report ---

def market_report(yields_path=TREASURY_YIELDS_CSV, manifest_path=MANIFEST_CSV, out_csv=RELEASE_REACTION_CSV,
                  analysis_csv=OUTPUT_CSV):
    """Write the reaction table and print steps 1 to 4 for the development period (never the held-out one)."""
    manifest = pd.read_csv(manifest_path, parse_dates=["meeting_date", "release_date"])
    releases = release_dates(manifest)
    changes = daily_changes(load_yields(yields_path))
    table = release_reaction(changes, releases)
    Path(out_csv).parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(out_csv, index=False)

    late = align_to_trading_days(releases["release_date"], changes.loc[changes["series"] == YIELD_SERIES[0], "date"])
    moved = late[late["lag_days"] > 0]
    print(f"{len(releases)} releases from the {YIELD_TEST_FIRST_MEETING} meeting on; "
          f"{(_period(releases['release_date'], YIELD_TEST_DEV_END) == 'dev').sum()} in development "
          f"(to {YIELD_TEST_DEV_END}), the rest held out.")
    if len(moved):
        print(f"Releases moved to the next trading day: {list(moved['date'].dt.date)}")
    print(f"Saved {len(table)} rows to {out_csv}\n")
    print("Step 1, development period: mean absolute daily change (bp), release days against other days "
          "(FOMC decision days left out)")
    for s in YIELD_SERIES:
        r = volatility_test(changes, releases, manifest["meeting_date"], s)
        print(f"  {s}: release {r['mean_abs_release']:.2f} (n={r['n_release']}), other {r['mean_abs_other']:.2f} "
              f"(n={r['n_other']}), ratio {r['ratio']:.2f}, medians {r['median_abs_release']:.1f} vs "
              f"{r['median_abs_other']:.1f}, permutation p = {r['p_value']:.4f}")

    if not Path(analysis_csv).exists():
        print(f"\nStep 2 skipped: {analysis_csv} not found (run `fedspeak` first, with the LM dictionary).")
        return table
    tones = tone_changes(pd.read_csv(analysis_csv, parse_dates=["date"]), releases)
    print("\nStep 2, development period: release-day change (bp) = a + b x (change in document LM net tone), "
          "HC3 errors, one-sided permutation p for b > 0")
    for s in YIELD_SERIES:
        r = tone_test(table, tones, s)
        print(f"  {s}: b = {r['b']:+.2f} bp per unit of tone (HC3 se {r['se_b']:.2f}, t {r['t_b']:+.2f}), "
              f"n={r['n']}, R2 {r['r2']:.3f}; {r['bp_per_sd']:+.2f} bp per SD of tone change "
              f"({r['sd_tone_change']:.3f}); permutation p = {r['p_value']:.4f}")

    print(f"\nStep 3, development period: the step 2 regression on each trading day from -{YIELD_OFFSETS} to "
          f"+{YIELD_OFFSETS}; * marks a pre-release day as strong as day 0")
    for s in YIELD_SERIES:
        print(f"  {s}:")
        for _, r in placebo_table(table, tones, s).iterrows():
            print(f"    day {r['offset']:+d}: b = {r['b']:+6.2f} (se {r['se_b']:.2f}), {r['bp_per_sd']:+.2f} bp per SD, "
                  f"n={r['n']}, p = {r['p_value']:.4f}{' *' if r['as_strong_as_day0'] else ''}")

    print(f"\nStep 4, development period: cumulative change over days +1 to +{DRIFT_DAYS} on the tone change, and "
          f"the trade (enter at the release-day close in the tone's direction, exit {DRIFT_DAYS} trading days later, "
          f"{TRADE_COST_BP} bp per round trip)")
    for s in YIELD_SERIES:
        r = drift_test(table, tones, s)
        print(f"  {s}: b = {r['b']:+.2f} (HC3 se {r['se_b']:.2f}, t {r['t_b']:+.2f}), {r['bp_per_sd']:+.2f} bp per SD, "
              f"n={r['n']}, permutation p = {r['p_value']:.4f}")
        print(f"        trade: {r['n_trades']} trades ({r['n_no_trade']} skipped, no tone change), "
              f"gross {r['gross_mean_bp']:+.2f} bp, net {r['net_mean_bp']:+.2f} bp per trade (sd {r['net_sd_bp']:.2f}, "
              f"t {r['net_t']:+.2f}), net total {r['net_total_bp']:+.1f} bp, hit rate {r['hit_rate']:.0%}")
    return table
