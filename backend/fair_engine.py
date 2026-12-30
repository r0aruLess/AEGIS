"""
Aegis GRC - FAIR (Factor Analysis of Information Risk) Simulation Engine

Monte Carlo estimate of annual loss, for comparison with ordinal 5x5 scores.
"""
import random

HISTOGRAM_BINS = 10


def sample_pert(rng: random.Random, low: float, likely: float, high: float, gamma: float = 4.0) -> float:
    """Sample a Beta-PERT distribution, the usual FAIR model for expert estimates."""
    if low == high:
        return low
    alpha = 1 + gamma * (likely - low) / (high - low)
    beta = 1 + gamma * (high - likely) / (high - low)
    return low + rng.betavariate(alpha, beta) * (high - low)


def _check_range(name: str, low: float, likely: float, high: float):
    if not 0 <= low <= likely <= high:
        raise ValueError(f"{name} must satisfy 0 <= low <= likely <= high")


def _simulate_year(rng, tef, loss, vulnerability: float) -> float:
    """Total loss for one simulated year."""
    threat_events = round(sample_pert(rng, *tef))
    loss_events = sum(rng.random() < vulnerability for _ in range(threat_events))
    return sum(sample_pert(rng, *loss) for _ in range(loss_events))


def _histogram(losses: list) -> list:
    bin_size = max(losses) / HISTOGRAM_BINS or 1.0
    counts = [0] * HISTOGRAM_BINS
    for loss in losses:
        counts[min(HISTOGRAM_BINS - 1, int(loss / bin_size))] += 1
    return [
        {"min": round(i * bin_size), "max": round((i + 1) * bin_size), "count": count}
        for i, count in enumerate(counts)
    ]


def run_fair_monte_carlo(
    iterations: int = 10000,
    tef_low: float = 2.0,
    tef_likely: float = 12.0,
    tef_high: float = 35.0,
    control_strength: float = 0.75,
    loss_low: float = 25000.0,
    loss_likely: float = 120000.0,
    loss_high: float = 750000.0,
    seed: int = 42,
) -> dict:
    """
    Simulate `iterations` years and summarise the annual loss distribution.

    tef_*             threat event frequency (attempts per year)
    control_strength  share of attempts the controls stop, from 0 to 1
    loss_*            loss per successful event, in dollars
    seed              fixed so that the same inputs always give the same result
    """
    if iterations < 1:
        raise ValueError("iterations must be at least 1")
    if not 0 <= control_strength <= 1:
        raise ValueError("control strength must be between 0 and 1")
    _check_range("threat event frequency", tef_low, tef_likely, tef_high)
    _check_range("loss", loss_low, loss_likely, loss_high)

    rng = random.Random(seed)
    tef = (tef_low, tef_likely, tef_high)
    loss = (loss_low, loss_likely, loss_high)
    losses = sorted(_simulate_year(rng, tef, loss, 1.0 - control_strength) for _ in range(iterations))

    def percentile(fraction: float) -> float:
        return losses[int(iterations * fraction)]

    mean_ale = sum(losses) / iterations
    return {
        "iterations": iterations,
        "control_strength_pct": round(control_strength * 100),
        "mean_ale": round(mean_ale, 2),
        "percentile_10": round(percentile(0.10), 2),
        "median_50": round(percentile(0.50), 2),
        "percentile_90_var": round(percentile(0.90), 2),
        "percentile_95_var": round(percentile(0.95), 2),
        "max_simulated_loss": round(losses[-1], 2),
        "histogram_bins": _histogram(losses),
    }


if __name__ == "__main__":
    result = run_fair_monte_carlo()
    print("FAIR Monte Carlo Simulation completed successfully:")
    print(f"Mean ALE: ${result['mean_ale']:,.2f}")
    print(f"90% VaR:  ${result['percentile_90_var']:,.2f}")
