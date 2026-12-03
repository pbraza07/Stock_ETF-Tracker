"""Peak-to-trough drawdown and recovery on a dated return series."""

import numpy as np


def drawdown_path(returns):
    values = np.asarray(returns, float)
    wealth = np.r_[1.0, np.cumprod(1 + values)]
    drawdown = wealth / np.maximum.accumulate(wealth) - 1
    trough = int(np.argmin(drawdown))
    old_peak = int(np.argmax(wealth[: trough + 1]))
    recovery = np.flatnonzero(wealth[trough:] >= wealth[old_peak])
    return (
        float(drawdown[trough] * 100),
        int(trough + recovery[0] - old_peak) if len(recovery) else None,
        trough - 1 if trough else None,
    )


def path_metrics(returns):
    drawdown, recovery, _ = drawdown_path(returns)
    return drawdown, recovery


def dated_drawdown(returns):
    drawdown, _, trough = drawdown_path(returns)
    return drawdown, str(returns.index[trough]) if trough is not None else None
