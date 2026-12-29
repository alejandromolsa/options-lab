"""Day-by-day simulation. Signals use only prices up to the current day."""
from dataclasses import dataclass, field
from datetime import timedelta
from math import sqrt
from statistics import mean, stdev

from .data import realised_vol
from .pricing import intrinsic, price

MULTIPLIER = 100  # shares per contract


@dataclass(frozen=True)
class Config:
    cash: float = 100_000.0
    rate: float = 0.03
    expiry_days: int = 30
    vol_window: int = 21
    commission: float = 0.65        # per contract
    slippage: float = 0.02          # fraction of option price
    max_allocation: float = 0.9     # share of equity a position may commit
    max_drawdown: float = 0.25      # stop opening positions beyond this loss


@dataclass
class Result:
    equity: list = field(default_factory=list)  # (date, value)
    trades: list = field(default_factory=list)
    halted: bool = False

    @property
    def total_return(self):
        return self.equity[-1][1] / self.equity[0][1] - 1

    @property
    def max_drawdown(self):
        peak, worst = 0.0, 0.0
        for _, value in self.equity:
            peak = max(peak, value)
            worst = max(worst, 1 - value / peak)
        return worst

    @property
    def sharpe(self):
        """Annualised, with no risk-free rate subtracted."""
        v = [x for _, x in self.equity]
        r = [b / a - 1 for a, b in zip(v, v[1:])]
        return mean(r) / stdev(r) * sqrt(252) if len(r) > 1 and stdev(r) else 0.0


def run(bars, strategy, config=Config()):
    if len(bars) <= config.vol_window:
        raise ValueError("not enough prices for the volatility window")
    result, cash, shares, legs, expiry = Result(), config.cash, 0, [], None
    peak = config.cash
    closes = [c for _, c in bars]

    for i in range(config.vol_window, len(bars)):
        day, spot = bars[i]
        vol = realised_vol(closes[i - config.vol_window:i + 1])

        # Cash-settle at the first available close on or after expiry.
        if legs and day >= expiry:
            for leg in legs:
                payoff = intrinsic(leg.kind, spot, leg.strike)
                cash += leg.quantity * MULTIPLIER * payoff
                result.trades.append((day, "settle", leg, payoff))
            legs = []

        def value():
            years = max((expiry - day).days, 0) / 365 if legs else 0
            return cash + shares * spot + sum(
                leg.quantity * MULTIPLIER
                * price(leg.kind, spot, leg.strike, years, config.rate, vol)
                for leg in legs)

        equity = value()
        peak = max(peak, equity)
        if 1 - equity / peak >= config.max_drawdown:
            result.halted = True

        if not legs and result.halted:
            cash += shares * spot
            shares = 0
        elif not legs:
            units = max(int(equity * config.max_allocation / (spot * MULTIPLIER)), 0)
            target = units * MULTIPLIER if strategy.holds_shares else 0
            cash -= (target - shares) * spot
            shares = target
            if units:
                legs = strategy.legs(spot, units)
                expiry = day + timedelta(days=config.expiry_days)
                for leg in legs:
                    mid = price(leg.kind, spot, leg.strike,
                                config.expiry_days / 365, config.rate, vol)
                    side = 1 if leg.quantity > 0 else -1
                    fill = mid * (1 + side * config.slippage)
                    cash -= leg.quantity * MULTIPLIER * fill
                    cash -= abs(leg.quantity) * config.commission
                    result.trades.append((day, "open", leg, fill))
        result.equity.append((day, value()))
    return result
