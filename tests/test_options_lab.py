from datetime import date, timedelta
from math import exp

import pytest

from options_lab.backtest import Config, run
from options_lab.data import load_csv, synthetic
from options_lab.pricing import greeks, implied_vol, price
from options_lab.strategies import STRATEGIES

ARGS = (100, 100, 1, 0.05, 0.2)


def test_known_prices():
    assert price("call", *ARGS) == pytest.approx(10.4506, abs=1e-4)
    assert price("put", *ARGS) == pytest.approx(5.5735, abs=1e-4)


def test_put_call_parity():
    c, p = (price(k, 105, 95, 0.4, 0.03, 0.3) for k in ("call", "put"))
    assert c - p == pytest.approx(105 - 95 * exp(-0.03 * 0.4))


@pytest.mark.parametrize("kind", ["call", "put"])
def test_greeks_match_finite_differences(kind):
    s, k, t, r, v = ARGS
    g, h = greeks(kind, *ARGS), 1e-3
    up, mid, down = (price(kind, s + d, k, t, r, v) for d in (h, 0, -h))
    assert g.delta == pytest.approx((up - down) / (2 * h), abs=1e-5)
    assert g.gamma == pytest.approx((up - 2 * mid + down) / h**2, abs=1e-4)
    assert g.vega == pytest.approx(
        (price(kind, s, k, t, r, v + h) - price(kind, s, k, t, r, v - h)) / (2 * h), abs=1e-3)
    assert g.theta == pytest.approx(
        (price(kind, s, k, t - h, r, v) - price(kind, s, k, t + h, r, v)) / (2 * h), abs=1e-3)


def test_implied_vol_round_trip():
    assert implied_vol("put", price("put", *ARGS), *ARGS[:4]) == pytest.approx(0.2)


@pytest.mark.parametrize("name", STRATEGIES)
def test_no_lookahead(name):
    bars = synthetic(days=200)
    full, short = run(bars, STRATEGIES[name]), run(bars[:120], STRATEGIES[name])
    assert full.equity[:len(short.equity)] == short.equity


def test_flat_market_short_put_keeps_premium():
    bars = [(date(2024, 1, 1) + timedelta(days=i), 100.0) for i in range(52)]
    r = run(bars, STRATEGIES["cash-secured-put"],
            Config(slippage=0, commission=0))
    opened, settled = r.trades[0], r.trades[1]
    assert settled[1] == "settle" and settled[3] == 0
    expected = 100_000 - opened[2].quantity * 100 * opened[3]
    assert r.equity[30][1] == pytest.approx(expected)


def test_drawdown_stops_new_trades():
    bars = [(date(2024, 1, 1) + timedelta(days=i), 100 * 0.98**i) for i in range(150)]
    r = run(bars, STRATEGIES["covered-call"])
    assert r.halted
    assert r.equity[-1][1] == r.equity[-20][1]


def test_csv_rejects_unsorted_dates(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("date,close\n2024-01-02,10\n2024-01-01,11\n")
    with pytest.raises(ValueError):
        load_csv(f)
