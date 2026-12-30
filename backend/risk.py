"""
Aegis GRC - 5x5 Risk Methodology

Single source of truth for risk scoring, documented in
03-risk-management/risk-methodology.md. The dashboard mirrors this logic in
`getDefensibleRisk` (dashboard/app.js); keep the two in step.
"""
import math
from typing import NamedTuple

CONTROL_STATUSES = ("PASSED", "WARNING", "FAILED", "EXEMPT")
TREATMENTS = ("Mitigate", "Transfer", "Avoid", "Accept")

CONTROL_EFFECTIVENESS = {"PASSED": 0.75, "EXEMPT": 0.50, "WARNING": 0.35, "FAILED": 0.0}

# How strongly an effective control reduces each axis.
LIKELIHOOD_WEIGHT = 0.65
IMPACT_WEIGHT = 0.45

# Transferring a risk (insurance, indemnity) mostly absorbs its impact.
TRANSFER_LIKELIHOOD_WEIGHT = 0.5
TRANSFER_IMPACT_FACTOR = 0.4

RISK_TIERS = ((20, "Critical"), (12, "High"), (6, "Medium"))


class RiskScore(NamedTuple):
    inherent_score: int
    effectiveness: float
    residual_likelihood: int
    residual_impact: int
    residual_score: int


def round_half_up(value: float) -> int:
    """Round .5 upwards. Python's round() uses banker's rounding (2.5 -> 2)."""
    return math.floor(value + 0.5)


def risk_tier(score: int) -> str:
    for threshold, tier in RISK_TIERS:
        if score >= threshold:
            return tier
    return "Low"


def calculate_defensible_risk(
    inherent_likelihood: int,
    inherent_impact: int,
    control_status: str,
    treatment: str = "Mitigate",
) -> RiskScore:
    """Score a risk before and after its control and treatment are applied."""
    effectiveness = CONTROL_EFFECTIVENESS.get(control_status, 0.0)

    if treatment == "Avoid":
        likelihood = impact = 1
    elif treatment == "Transfer":
        likelihood = inherent_likelihood * (1 - effectiveness * TRANSFER_LIKELIHOOD_WEIGHT)
        impact = inherent_impact * TRANSFER_IMPACT_FACTOR
    else:  # Mitigate and Accept both rely on the control alone.
        likelihood = inherent_likelihood * (1 - effectiveness * LIKELIHOOD_WEIGHT)
        impact = inherent_impact * (1 - effectiveness * IMPACT_WEIGHT)

    residual_likelihood = max(1, round_half_up(likelihood))
    residual_impact = max(1, round_half_up(impact))
    return RiskScore(
        inherent_likelihood * inherent_impact,
        effectiveness,
        residual_likelihood,
        residual_impact,
        residual_likelihood * residual_impact,
    )
