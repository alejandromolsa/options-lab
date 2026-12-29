"""Black-Scholes pricing for European options (no dividends)."""
from dataclasses import dataclass
from math import exp, log, sqrt
from statistics import NormalDist

_N = NormalDist()


@dataclass(frozen=True)
class Greeks:
    delta: float
    gamma: float
    vega: float   # per 1.00 change in volatility
    theta: float  # per year


def _check(kind, spot, strike):
    if kind not in ("call", "put"):
        raise ValueError("kind must be 'call' or 'put'")
    if spot <= 0 or strike <= 0:
        raise ValueError("spot and strike must be positive")


def intrinsic(kind, spot, strike):
    _check(kind, spot, strike)
    return max(spot - strike, 0.0) if kind == "call" else max(strike - spot, 0.0)


def _d1_d2(spot, strike, years, rate, vol):
    d1 = (log(spot / strike) + (rate + vol * vol / 2) * years) / (vol * sqrt(years))
    return d1, d1 - vol * sqrt(years)


def price(kind, spot, strike, years, rate, vol):
    _check(kind, spot, strike)
    if years <= 0:
        return intrinsic(kind, spot, strike)
    if vol <= 0:
        raise ValueError("vol must be positive before expiry")
    d1, d2 = _d1_d2(spot, strike, years, rate, vol)
    pv_strike = strike * exp(-rate * years)
    if kind == "call":
        return spot * _N.cdf(d1) - pv_strike * _N.cdf(d2)
    return pv_strike * _N.cdf(-d2) - spot * _N.cdf(-d1)


def greeks(kind, spot, strike, years, rate, vol):
    _check(kind, spot, strike)
    if years <= 0 or vol <= 0:
        raise ValueError("years and vol must be positive")
    d1, d2 = _d1_d2(spot, strike, years, rate, vol)
    decay = -spot * _N.pdf(d1) * vol / (2 * sqrt(years))
    carry = rate * strike * exp(-rate * years)
    if kind == "call":
        delta, theta = _N.cdf(d1), decay - carry * _N.cdf(d2)
    else:
        delta, theta = _N.cdf(d1) - 1, decay + carry * _N.cdf(-d2)
    return Greeks(
        delta=delta,
        gamma=_N.pdf(d1) / (spot * vol * sqrt(years)),
        vega=spot * _N.pdf(d1) * sqrt(years),
        theta=theta,
    )


def implied_vol(kind, market_price, spot, strike, years, rate):
    """Solve for volatility by bisection between 0.01% and 500%."""
    low, high = 1e-4, 5.0
    if not (price(kind, spot, strike, years, rate, low) <= market_price
            <= price(kind, spot, strike, years, rate, high)):
        raise ValueError("no volatility in range matches this price")
    for _ in range(100):
        mid = (low + high) / 2
        if price(kind, spot, strike, years, rate, mid) < market_price:
            low = mid
        else:
            high = mid
    return (low + high) / 2
