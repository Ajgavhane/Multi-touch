"""Win/loss draw with planted channel effects.

logit(p) = intercept + sum(ln(lift_c) * exposed_c). The intercept is solved by bisection so
that the mean win probability over all opportunities equals base_win_rate.
"""

from __future__ import annotations

import math

import numpy as np

from mta.generator.settings import CHANNELS, GeneratorSettings
from mta.generator.world import Opportunity

BISECTION_STEPS = 200


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def solve_intercept(log_odds: np.ndarray, target: float) -> float:
    """Intercept b with mean(sigmoid(b + log_odds)) == target."""
    if not 0 < target < 1:
        raise ValueError(f"target win rate must be in (0, 1), got {target}")
    low, high = -50.0, 50.0
    for _ in range(BISECTION_STEPS):
        mid = (low + high) / 2
        if _sigmoid(mid + log_odds).mean() < target:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def draw_outcomes(
    settings: GeneratorSettings, rng: np.random.Generator, opportunities: list[Opportunity]
) -> float:
    """Set win_probability and is_won on every opportunity; return the intercept."""
    beta = np.array([math.log(settings.channel_lift[c]) for c in CHANNELS])
    exposure = np.array(
        [[1.0 if c in opp.exposure else 0.0 for c in CHANNELS] for opp in opportunities]
    )
    log_odds = exposure @ beta
    intercept = solve_intercept(log_odds, settings.base_win_rate)
    probabilities = _sigmoid(intercept + log_odds)
    draws = rng.random(len(opportunities))
    for opp, p, u in zip(opportunities, probabilities, draws, strict=True):
        opp.win_probability = float(p)
        opp.is_won = bool(u < p)
    return intercept
