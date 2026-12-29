from datetime import date
from decimal import Decimal as D
from urllib.parse import parse_qs, urlsplit

import pytest

from options_lab.brokers import (AlpacaPaperBroker, BrokerError, Option, OrderRequest,
                                 OrderStatus, SimulatedBroker, Stock, connect)
from options_lab.paper import execute, main, plan
from options_lab.strategies import STRATEGIES

TODAY = date(2027, 1, 4)
CALL = Option("AAPL", date(2027, 2, 5), "call", D("210"))


def simulated(**kw):
    return SimulatedBroker(prices={"AAPL": 200.0}, today=TODAY, **kw)


class FakeAlpaca:
    """Answers like Alpaca and records each request."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, method, url, headers, body=None):
        self.calls.append((method, urlsplit(url), headers, body))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def alpaca(*replies):
    fake = FakeAlpaca(*replies)
    return AlpacaPaperBroker("key", "secret", send=fake), fake


def raw_order(**kw):
    return {"id": "o1", "symbol": CALL.occ, "qty": "2", "side": "sell", "status": "new",
            "limit_price": "1.25", "filled_qty": "0", "filled_avg_price": None, **kw}


def test_option_symbol_round_trip():
    assert CALL.occ == "AAPL270205C00210000"
    assert Option.from_occ(CALL.occ) == CALL
    assert Option("F", CALL.expiry, "put", D("12.5")).occ == "F270205P00012500"
    with pytest.raises(ValueError):
        Option.from_occ("AAPL")


@pytest.mark.parametrize("name", STRATEGIES)
def test_every_strategy_opens_through_the_interface(name):
    broker, strategy = simulated(), STRATEGIES[name]
    done = list(execute(broker, plan(broker, strategy, "AAPL", units=2, today=TODAY)))
    assert all(o.status is OrderStatus.FILLED for o in done)
    held = {p.instrument: p.quantity for p in broker.positions()}
    assert held.pop(Stock("AAPL"), 0) == (200 if strategy.holds_shares else 0)
    assert sorted((o.kind, n) for o, n in held.items()) == sorted(
        (kind, quantity * 2) for kind, _, quantity in strategy.template)
    assert len({o.expiry for o in held}) == 1
    for kind, multiple, _ in strategy.template:
        assert any(o.kind == kind and abs(o.strike - D(200 * multiple)) <= 1 for o in held)


def test_plan_checks_cash():
    with pytest.raises(BrokerError, match="needs"):
        plan(simulated(cash=1_000), STRATEGIES["cash-secured-put"], "AAPL", today=TODAY)


def test_simulated_rejects_uncovered_call():
    order = simulated().submit(OrderRequest(CALL, -1, D("0.01")))
    assert order.status is OrderStatus.REJECTED


def test_execute_stops_when_an_order_does_not_fill():
    broker = simulated()
    requests = [OrderRequest(Stock("AAPL"), 100, D(1)), OrderRequest(CALL, -1, D("0.01"))]
    done = list(execute(broker, requests, wait=2, sleep=lambda _: None))
    assert [o.status for o in done] == [OrderStatus.OPEN]
    broker.cancel(done[0].id)
    assert broker.order(done[0].id).status is OrderStatus.CANCELED


def test_alpaca_submits_to_paper_only():
    broker, fake = alpaca(raw_order())
    order = broker.submit(OrderRequest(CALL, -2, D("1.25")))
    method, url, headers, body = fake.calls[0]
    assert (method, url.hostname, url.path) == ("POST", "paper-api.alpaca.markets", "/v2/orders")
    assert headers == {"APCA-API-KEY-ID": "key", "APCA-API-SECRET-KEY": "secret"}
    assert body.pop("client_order_id").startswith("options-lab-")
    assert body == {"symbol": CALL.occ, "qty": "2", "side": "sell", "type": "limit",
                    "limit_price": "1.25", "time_in_force": "day"}
    assert order.status is OrderStatus.OPEN and order.request.quantity == -2


def test_alpaca_reads_account_positions_and_fills():
    broker, _ = alpaca(
        {"currency": "USD", "cash": "99000.5", "equity": "100000"},
        [{"symbol": "AAPL", "qty": "100", "side": "long"},
         {"symbol": CALL.occ, "qty": "-1", "side": "short"}],
        raw_order(status="filled", filled_qty="2", filled_avg_price="1.30"))
    assert broker.account().cash == D("99000.5")
    assert [(p.instrument, p.quantity) for p in broker.positions()] == [
        (Stock("AAPL"), 100), (CALL, -1)]
    order = broker.order("o1")
    assert (order.status, order.average_price) == (OrderStatus.FILLED, D("1.30"))


def test_alpaca_chain_follows_pages_and_skips_empty_quotes():
    other = Option("AAPL", CALL.expiry, "call", D("212.5"))
    broker, fake = alpaca(
        {"snapshots": {CALL.occ: {"latestQuote": {"bp": 1.2, "ap": 1.3}}}, "next_page_token": "p2"},
        {"snapshots": {other.occ: {"latestQuote": {"bp": 0, "ap": 1}}}, "next_page_token": None})
    chain = broker.option_chain("AAPL", "call", (TODAY, CALL.expiry), (D(200), D(220)))
    assert {o: q.mid for o, q in chain.items()} == {CALL: D("1.25")}
    first, second = (parse_qs(c[1].query) for c in fake.calls)
    assert first["expiration_date_lte"] == ["2027-02-05"] and "page_token" not in first
    assert second["page_token"] == ["p2"]


def test_alpaca_missing_quote_is_an_error():
    broker, _ = alpaca({"quote": {"bp": 0, "ap": 0}})
    with pytest.raises(BrokerError, match="no usable quote"):
        broker.quote(Stock("AAPL"))


def test_alpaca_lost_reply_names_the_order():
    broker, _ = alpaca(BrokerError("could not reach Alpaca"))
    with pytest.raises(BrokerError, match="options-lab-"):
        broker.submit(OrderRequest(CALL, 1, D(1)))


def test_connect(monkeypatch):
    monkeypatch.delenv("APCA_API_KEY_ID", raising=False)
    with pytest.raises(BrokerError, match="APCA_API_KEY_ID"):
        connect("alpaca-paper")
    with pytest.raises(BrokerError, match="unknown broker"):
        connect("nope")


def test_command_only_sends_when_asked(capsys):
    main(["collar"])
    assert "Nothing sent" in capsys.readouterr().out
    main(["collar", "--submit"])
    assert capsys.readouterr().out.count("filled:") == 3
