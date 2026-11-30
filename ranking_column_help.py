"""Column header descriptions shared by the stock ranking tables."""
HELP = {
    "Ticker": "Trading symbol that identifies the stock.",
    "Company": "Company or share-class name associated with the ticker.",
    "Sector": "Industry group used to organize stocks for comparison.",
    "Rank": "Position among all stocks selected by this strategy after the five-per-sector limit. The highest final score ranks first.",
    "Current Price": "Latest available share price used for target comparisons. Check Price As Of for its date.",
    "Forecast status": "Whether the forward model produced a forecast and what limitations apply.",
    "Expected Investment Return %": "The forward model’s assumed annual compound return before costs and taxes.",
    "Median Target Upside %": "Percentage change from the displayed price to the median analyst target. Negative values imply a lower target.",
    "Current Price Minus Low Target": "Displayed share price minus the lowest analyst target, in dollars. A positive value means the price is above that target.",
    "Price As Of": "Date of the displayed quote, or its available snapshot timing.",
    "Target Retrieved At": "When the selected set of analyst targets was collected.",
    "Target Source": "Provider or snapshot supplying the displayed analyst targets.",
    "Median Target Retrieved At": "When the displayed median analyst target was collected.",
    "Target Data Status": "Explains whether a median was available or an older dated target set was retained.",
    "Final Recession Score": "Weighted defensive factor score after risk and recession penalties, on a 0–100 scale. Higher scores indicate stronger modeled resilience.",
    "Final Max-Profit Score": "Weighted performance, forecast and quality factors after the risk penalty, on a 0–100 scale. Higher scores rank ahead.",
    "Defense Score (30%)": "Compares average stress-period returns and, where available, performance against SPY and sector peers during those periods.",
    "Drawdown Score (20%)": "Combines the standing for smaller historical declines (60%) and lower historical volatility (40%).",
    "Recovery Score (15%)": "Rewards faster recovery from the worst historical decline. Unrecovered peaks receive the slowest standing.",
    "Bear Model Score (15%)": "Combines the stock’s standing on the bear scenario’s 10th-percentile (55%) and 25th-percentile (45%) returns.",
    "Consistency Score (10% recession / 5% max-profit)": "Ranks how often the stock had a positive calendar year. The two strategies give this factor different weights.",
    "Current Strength Score (5%)": "Average of the fundamentals score and six-month relative strength score.",
    "Profitability Score (5%)": "Ranks historical compound investment returns. This factor measures stock performance rather than company profit margins.",
    "Historical Performance (25%)": "Ranks a blend of recent, five-year and ten-year compound returns, emphasizing the longer record.",
    "Recent Performance (15%)": "Ranks a blend of three- and ten-year compound returns. The model uses available longer-history fallbacks when needed.",
    "Fundamentals Score (10%)": "Company fundamentals score supplied to the model. The ranking uses a neutral 50 when no score is supplied.",
    "Relative Strength Score (5%)": "Ranks the six-month return against other eligible stocks.",
    "Downside Quality Score (5%)": "Combines standings for the lower two forecast outcomes (P10 and P25) and historical maximum drawdown.",
    "Risk Penalty": "Up to 20 points deducted for high volatility, deep historical declines and negative P25 projected returns.",
    "Recession Penalty": "Up to 15 additional points deducted for negative bear P25 returns, an unrecovered peak or missing stress events.",
    "Worst Stress Return %": "Lowest cumulative return observed across the stress windows available for this stock.",
    "Mean Stress Return %": "Average cumulative return across the stock’s observed stress windows.",
    "Stress Market Excess %": "Average difference in percentage points between the stock’s return and SPY’s return over matched stress windows.",
    "Stress Sector Excess %": "Average difference in percentage points between the stock’s return and its sector peers’ median return over matched stress windows.",
    "Stress Drawdown %": "Average of the peak-to-trough declines measured inside the available stress windows.",
    "Stress Events": "Number of historical stress windows with enough data for this stock.",
    "Stress Evidence Basis": "Indicates whether stress results use monthly observations or annual approximations.",
    "Max Drawdown %": "Largest historical drop from a previous peak, as a percentage of that peak.",
    "Recovery Time": "Periods from the peak before the worst decline until that peak was regained. Read Recovery Basis for the unit. Blank means recovery was not observed.",
    "Recovery Basis": "Shows whether recovery time is counted in months or years.",
    "Positive Years %": "Percentage of observed historical years with a return above zero.",
    "Historical CAGR %": "Compound annual growth rate across the available historical return series.",
    "Best Historical Year %": "Highest observed single-year return in the history used by the ranking.",
    "Worst Historical Year %": "Lowest observed single-year return in the history used by the ranking.",
    "Data Quality Score": "Coverage score based on years observed, availability of at least 60 monthly observations and quality of the model inputs.",
    "Data Confidence": "Coverage grade from the data quality score. Below 60 is Low, 60–84 is Medium, and 85 or higher is High.",
    "Why Selected": "Strategy-specific explanation highlighting factors and observations for this stock.",
    "Sector rank": "Position within this stock’s sector for the selected method. Rank 1 is strongest. Equal scores share a rank.",
    "Peers incl. stock": "Number of eligible stocks in the sector, including this stock, before the top-five display filter.",
    "Acceleration (pp)": "Latest one-month return minus the compound monthly pace over the preceding two months, in percentage points.",
}
HELP["Symbol"] = HELP["Ticker"]
HELP["Name"] = HELP["Company"]
for months in (1, 3, 6):
    HELP[f"{months}M"] = f"Cumulative percentage return over the trailing {months}-month period ending on the snapshot date."
for years in (3, 5, 10):
    HELP[f"{years}Y CAGR %"] = f"Annual compound growth rate over the last {years} completed calendar years. Requires a return for every year."
for label, detail in [("Low", "lowest"), ("Median", "middle"), ("High", "highest")]:
    HELP[f"Target Price {label}"] = f"The {detail} analyst price target in the selected source data, in dollars per share."
for p in (10, 25, 50, 75, 90):
    for column, scenario in [(f"P{p} Future Return %", "base"), (f"Bear P{p} %", "bear")]:
        HELP[column] = f"Annualized five-year return at the {p}th percentile of the {scenario} simulation. About {p}% of modeled outcomes are at or below this value."
for p, weight in [(50, 20), (75, 15)]:
    HELP[f"Future P{p} Score ({weight}%)"] = f"Ranks each stock’s {p}th-percentile modeled annual return against the other eligible stocks."
    HELP[f"P{p} Projected Profit"] = f"{p}th-percentile modeled dollar gain or loss on a $100,000 starting investment over five years."

HELP.update({
    "Score": "Sector-relative momentum score, from 0 to 100. The two strategy tables show sustained momentum.",
    "Momentum data date": "Snapshot date used to calculate momentum and peer standings.",
    "Model run date": "When the displayed strategy scores and model projections were generated.",
})
