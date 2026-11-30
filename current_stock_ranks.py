"""Sector-relative screens using comparable, dated stock returns."""
import numpy as np
import pandas as pd

SCREENS = {
    "Sustained momentum": "Average sector standing across one-, three- and six-month returns.",
    "Improving momentum": "Latest one-month return minus the compound monthly pace of the preceding two months, in percentage points.",
    "Consistent leadership": "The stock’s weakest sector standing across the three periods. A high score requires strength in every period.",
}
PERIODS = ["1M", "3M", "6M"]


def rank_snapshot(snapshot, screen):
    columns = ["Type", "Symbol", "Sector", "Name", "Data As Of", *PERIODS]
    stocks = snapshot.reindex(columns=columns).loc[lambda frame: frame.Type.eq("Stock")].copy()
    dates = pd.to_datetime(stocks["Data As Of"], errors="coerce", utc=True).dt.normalize()
    latest = dates.max()
    recent = stocks.loc[dates.eq(latest)].dropna(subset=["Symbol", "Sector"]).copy()
    recent = recent.loc[~recent.Sector.str.strip().str.lower().isin(["", "unknown", "n/a", "unclassified"])]
    recent = recent.drop_duplicates("Symbol", keep="last")
    returns = recent[PERIODS].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    recent[PERIODS] = returns.where(returns >= -100)
    needed = PERIODS[:2] if screen == "Improving momentum" else PERIODS
    recent = recent.dropna(subset=needed)
    if screen == "Improving momentum":
        recent = recent.loc[recent["1M"] > -100].copy()
        prior = ((1 + recent["3M"]/100) / (1 + recent["1M"]/100)) ** 0.5 - 1
        recent["Acceleration (pp)"] = recent["1M"] - 100 * prior
    groups = recent.groupby("Sector")
    recent["Peers incl. stock"] = groups.Symbol.transform("size")
    recent = recent.loc[recent["Peers incl. stock"] >= 2].copy()
    fields = ["Acceleration (pp)"] if screen == "Improving momentum" else PERIODS
    ranks = recent.groupby("Sector")[fields].rank(method="average")
    standings = (ranks - 1).div(recent["Peers incl. stock"] - 1, axis=0) * 100
    recent["Score"] = standings.min(axis=1) if screen == "Consistent leadership" else standings.mean(axis=1)
    recent["Sector rank"] = recent.groupby("Sector").Score.rank(ascending=False, method="min").astype(int)
    return recent.sort_values(["Sector", "Sector rank", "Symbol"]), latest, stocks.Symbol.nunique()


def render_current_ranks(snapshot):
    import streamlit as st

    screen = st.selectbox("Ranking method", list(SCREENS))
    st.caption(SCREENS[screen])
    ranked, date, total = rank_snapshot(snapshot, screen)
    if pd.isna(date):
        st.info("Waiting for a dated market snapshot.")
        return
    st.caption(f"Returns through {date:%B %d, %Y} · {len(ranked)} of {total} tracked stocks eligible · {ranked.Sector.nunique()} sectors")
    if ranked.empty:
        st.info("This snapshot has too few comparable stocks to rank.")
        return
    sector = st.selectbox("Sector", ["All sectors", *sorted(ranked.Sector.unique())])
    if sector != "All sectors":
        ranked = ranked.loc[ranked.Sector == sector]
    if st.checkbox("Show top five per sector", value=True):
        ranked = ranked.loc[ranked["Sector rank"] <= 5]
    from top12_ui import (_latest_persisted_run, _persisted_display_table,
                          _ranking_factor_config, load_targets)
    ranked = ranked.copy()
    ranked["Momentum data date"] = str(date.date())
    if "Acceleration (pp)" not in ranked:
        accelerating, _, _ = rank_snapshot(snapshot, "Improving momentum")
        ranked["Acceleration (pp)"] = ranked.Symbol.map(accelerating.set_index("Symbol")["Acceleration (pp)"])
    # Each ticker gets one complete model observation, with its original date.
    runs = []
    for kind in ("Recession", "Max Profit"):
        _, run, holdings = _latest_persisted_run(kind)
        if run and not holdings.empty:
            holdings = holdings.copy()
            holdings["Model run date"] = (run.get("Metadata") or {}).get("Ranking Generated") or run.get("Timestamp")
            runs.append(holdings)
    if runs:
        evidence = pd.concat(runs).sort_values("Model run date", kind="stable").drop_duplicates("Symbol", keep="last")
        fields = evidence.columns.difference([*ranked.columns, "Rank", "Why Selected", "Price"])
        ranked = ranked.join(evidence.set_index("Symbol")[fields], on="Symbol")
    ranked["Why Selected"] = SCREENS[screen]
    display = _persisted_display_table(ranked, "Current", snapshot, load_targets(tuple(ranked.Symbol)))
    config = _ranking_factor_config(display)
    config["Score"]["help"] = "Sector-relative score from 0 to 100. " + SCREENS[screen]
    st.dataframe(display, hide_index=True, width="stretch", column_config=config)
    st.caption("Sector rank follows the selected momentum method. Rank applies to the two strategy lists. Model evidence appears for matched stocks from saved strategy runs.")
    st.caption("Scores run from 0 to 100 within each sector. Even the leader can have negative returns. Rankings use the latest snapshot date, require complete inputs and at least two eligible stocks per sector, and share ranks for ties.")
