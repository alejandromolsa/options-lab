"""What the pages ask for, as plain dicts. Uses the simulated broker only."""
import math
from datetime import timedelta
from itertools import count

from ..backtest import MULTIPLIER, Config, Result, run
from ..brokers import Option, SimulatedBroker
from ..data import synthetic
from ..paper import execute, plan
from ..pricing import greeks, intrinsic, price
from ..strategies import STRATEGIES

RANGES = {"3m": 91, "6m": 182, "1y": 365, "all": None}  # calendar days
SYMBOL = "SPY"


def number(params, name, default, low, high):
    """Read a finite number inside [low, high]."""
    try:
        value = float(params.get(name, default))
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{name} must be a number") from None
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low:,} and {high:,}")
    return value


def whole(params, name, default, low, high):
    value = number(params, name, default, low, high)
    if value != int(value):
        raise ValueError(f"{name} must be a whole number")
    return int(value)


def choice(params, name, options, default=None):
    value = params.get(name, default)
    if not isinstance(value, str) or value not in options:
        raise ValueError(f"{name} must be one of: {', '.join(options)}")
    return value


class Api:
    def __init__(self, bars=None):
        if bars is not None and not bars:
            raise ValueError("the CSV file has no prices")
        self.bars = bars  # None: made-up prices, which change with the seed
        self._plan_ids = count(1)
        self.reset()

    def backtest(self, params):
        """Run every strategy once, then measure the chosen range of that run."""
        seed = whole(params, "seed", 7, 0, 1_000_000)
        config = Config(cash=number(params, "cash", 100_000, 1_000, 100_000_000))
        days = RANGES[choice(params, "range", RANGES, "all")]
        bars = self.bars or synthetic(seed=seed)
        start = bars[-1][0] - timedelta(days=days) if days else bars[0][0]
        strategies = {}
        for name, strategy in STRATEGIES.items():
            full = run(bars, strategy, config)
            part = Result([e for e in full.equity if e[0] >= start],
                          [t for t in full.trades if t[0] >= start], full.halted)
            if len(part.equity) < 2:
                raise ValueError("not enough prices in this range")
            strategies[name] = {
                "equity": [round(v, 2) for _, v in part.equity],
                "return": part.total_return,
                "drawdown": part.max_drawdown,
                "sharpe": part.sharpe,
                "opened": sum(t[1] == "open" for t in part.trades),
                "halted": part.halted,
                "trades": [_trade(t) for t in reversed(part.trades)],
            }
        shown = [(d, c) for d, c in bars[config.vol_window:] if d >= start]
        return {"synthetic": self.bars is None, "seed": seed,
                "dates": [d.isoformat() for d, _ in shown],
                "prices": [round(c, 2) for _, c in shown],
                "strategies": strategies}

    def option(self, params):
        kind = choice(params, "kind", ("call", "put"), "call")
        spot = number(params, "spot", 100, 1, 100_000)
        strike = number(params, "strike", 105, 1, 100_000)
        days = number(params, "days", 30, 1, 1095)
        vol = number(params, "vol", 0.2, 0.01, 3)
        rate = number(params, "rate", 0.03, 0, 0.25)
        args = (kind, spot, strike, days / 365, rate, vol)
        value, g = price(*args), greeks(*args)
        spots = [spot * (0.7 + 0.6 * i / 120) for i in range(121)]
        return {"price": value, "delta": g.delta, "gamma": g.gamma,
                "vega": g.vega / 100, "theta": g.theta / 365,  # per point, per day
                "breakeven": strike + value if kind == "call" else strike - value,
                "spots": spots,
                "profit": [(intrinsic(kind, s, strike) - value) * MULTIPLIER for s in spots]}

    def paper(self, _params=None):
        account = self.broker.account()
        positions = []
        for p in self.broker.positions():
            size = _size(p.instrument)
            positions.append({**_instrument(p.instrument), "quantity": int(p.quantity),
                              "value": float(self.broker.quote(p.instrument).mid * p.quantity * size)})
        return {"symbol": SYMBOL, "spot": self.broker.prices[SYMBOL],
                "cash": float(account.cash), "equity": float(account.equity),
                "positions": positions, "orders": self.orders[::-1]}

    def plan(self, params):
        """Work out the orders and remember them. Only a remembered plan can be sent."""
        name = choice(params, "strategy", STRATEGIES)
        units = whole(params, "units", 1, 1, 1_000)
        days = whole(params, "days", 30, 7, 365)
        requests = plan(self.broker, STRATEGIES[name], SYMBOL, units, days,
                        today=self.broker.today)
        self.pending = (str(next(self._plan_ids)), requests)
        return {"id": self.pending[0], "orders": [_request(r) for r in requests]}

    def submit(self, params):
        if self.pending is None or params.get("id") != self.pending[0]:
            raise ValueError("these orders are out of date, so review them again")
        (_, requests), self.pending = self.pending, None
        done = [{**_request(o.request), "cash": _filled_cash(o), "status": o.status.value}
                for o in execute(self.broker, requests, wait=0)]
        self.orders += done
        return {"sent": done, "planned": len(requests), "paper": self.paper()}

    def reset(self, _params=None):
        self.broker, self.orders, self.pending = SimulatedBroker(), [], None
        return self.paper()


def _instrument(i):
    if isinstance(i, Option):
        return {"type": i.kind, "symbol": i.underlying, "strike": float(i.strike),
                "expiry": i.expiry.isoformat()}
    return {"type": "shares", "symbol": i.symbol}


def _size(instrument):
    return MULTIPLIER if isinstance(instrument, Option) else 1


def _filled_cash(order):
    """Cash that really moved. Zero when nothing filled."""
    if not order.filled or order.average_price is None:
        return 0.0
    sign = -1 if order.request.quantity > 0 else 1
    return float(sign * order.filled * order.average_price * _size(order.request.instrument))


def _request(r):
    """The order as reviewed, with cash estimated from its limit."""
    return {**_instrument(r.instrument), "quantity": r.quantity, "limit": float(r.limit),
            "cash": float(-r.limit * r.quantity * _size(r.instrument))}


def _trade(trade):
    day, action, leg, value = trade
    sign = -1 if action == "open" else 1
    return {"date": day.isoformat(), "action": action, "type": leg.kind,
            "strike": leg.strike, "quantity": leg.quantity,
            "cash": sign * leg.quantity * MULTIPLIER * value}
