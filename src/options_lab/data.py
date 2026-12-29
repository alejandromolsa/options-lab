"""Daily closing prices: loaded from CSV or generated for demos."""
import csv
import random
from datetime import date, timedelta
from math import exp, log, sqrt
from statistics import stdev


def load_csv(path):
    """Read `date,close` rows (ISO dates), oldest first."""
    with open(path, newline="") as f:
        bars = [(date.fromisoformat(r["date"]), float(r["close"]))
                for r in csv.DictReader(f)]
    if any(close <= 0 for _, close in bars):
        raise ValueError("closing prices must be positive")
    if any(a[0] >= b[0] for a, b in zip(bars, bars[1:])):
        raise ValueError("dates must be unique and in ascending order")
    return bars


def synthetic(days=756, start=100.0, drift=0.06, vol=0.2, seed=7):
    """Random-walk prices. For demos only: not evidence that a strategy works."""
    rng = random.Random(seed)
    day, close, bars = date(2023, 1, 2), start, []
    while len(bars) < days:
        if day.weekday() < 5:
            bars.append((day, close))
            close *= exp((drift - vol**2 / 2) / 252 + vol * sqrt(1 / 252) * rng.gauss(0, 1))
        day += timedelta(days=1)
    return bars


def realised_vol(closes, floor=0.05):
    returns = [log(b / a) for a, b in zip(closes, closes[1:])]
    return max(stdev(returns) * sqrt(252), floor)
