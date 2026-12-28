"""Offline release assessment. Does not authorize orders or change runtime config."""
import math

FRAMES=("5M","15M","30M","1H","4H","1D","1W","1Mo")
# User's 2026-12-28 approval for the observed ISRG replay only.
# Do not silently waive larger gaps, a different replay, or missing data.
REFERENCE_SYMBOL="ISRG"
REFERENCE_ASOF=1798488480
APPROVED_GAPS={"30M":2.62,"1H":4.57}
REQUIRED_CHECKS=("extended_engine_integrated","scanner_feed_authenticated",
    "full_universe_coverage","scan_cadence_and_rate_budget",
    "all_five_strategy_compatibility","existing_position_protection",
    "duplicate_order_protection","no_test_live_orders")

def assess(symbol,asof,gaps,checks):
    scoped=(symbol==REFERENCE_SYMBOL and asof==REFERENCE_ASOF)
    results={}
    for frame in FRAMES:
        gap=gaps.get(frame)
        valid=type(gap) in (float,int) and math.isfinite(gap)
        cap=APPROVED_GAPS.get(frame,1.0) if scoped else 1.0
        results[frame]={"gap":gap,"limit":cap,"accepted":bool(valid and abs(gap)<=cap+1e-9),
                        "waived":bool(valid and scoped and frame in APPROVED_GAPS and 1<abs(gap)<=cap+1e-9)}
    parity=all(v["accepted"] for v in results.values())
    blockers=[name for name in REQUIRED_CHECKS if checks.get(name) is not True]
    return {"replayNumericalAcceptance":parity,"frames":results,
            "operationalBlockers":blockers,
            "eligibleForReleaseReview":parity and not blockers,
            "routingEligible":False}
