"""Alpaca paper trading: https://docs.alpaca.markets/us/docs/paper-trading

Only the paper address is here, so this class cannot place real-money orders.
"""
import json
import os
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import quote as escape
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from .base import (Account, Broker, BrokerError, Option, Order, OrderRequest,
                   OrderStatus, Position, Quote, Stock)

TRADING = "https://paper-api.alpaca.markets/v2"
DATA = "https://data.alpaca.markets"
ENDED = {
    "filled": OrderStatus.FILLED,
    "canceled": OrderStatus.CANCELED,
    "expired": OrderStatus.CANCELED,
    "replaced": OrderStatus.CANCELED,
    "rejected": OrderStatus.REJECTED,
}


class _NoRedirect(HTTPRedirectHandler):
    """Never forward the keys to another address."""

    def redirect_request(self, *args):
        return None


def http(method, url, headers, body=None):
    """Send one request and return the decoded JSON, or None if there is none."""
    data = None if body is None else json.dumps(body).encode()
    request = Request(url, data, {**headers, "Content-Type": "application/json"}, method=method)
    try:
        with build_opener(_NoRedirect).open(request, timeout=15) as response:
            text = response.read()
    except HTTPError as e:
        detail = e.read(500).decode(errors="replace")
        raise BrokerError(f"Alpaca answered {e.code}: {detail}") from None
    except (URLError, OSError) as e:
        raise BrokerError(f"could not reach Alpaca: {e}") from None
    return json.loads(text) if text else None


class AlpacaPaperBroker(Broker):
    def __init__(self, key, secret, send=http):
        self._headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}
        self._send = send  # replaced in tests

    @classmethod
    def from_env(cls):
        try:
            return cls(os.environ["APCA_API_KEY_ID"], os.environ["APCA_API_SECRET_KEY"])
        except KeyError as e:
            raise BrokerError(f"set the {e.args[0]} environment variable "
                              "to your Alpaca paper key") from None

    def _get(self, url, **params):
        query = "?" + urlencode(params) if params else ""
        return self._send("GET", url + query, self._headers)

    def account(self):
        a = self._get(f"{TRADING}/account")
        return Account(a["currency"], Decimal(a["cash"]), Decimal(a["equity"]))

    def positions(self):
        found = []
        for p in self._get(f"{TRADING}/positions"):
            quantity = abs(Decimal(p["qty"]))
            found.append(Position(_instrument(p["symbol"]),
                                  -quantity if p["side"] == "short" else quantity))
        return found

    def quote(self, instrument):
        symbol = _symbol(instrument)
        if isinstance(instrument, Option):
            raw = self._get(f"{DATA}/v1beta1/options/quotes/latest",
                            symbols=symbol, feed="indicative")["quotes"].get(symbol)
        else:
            raw = self._get(f"{DATA}/v2/stocks/{escape(symbol, safe='')}/quotes/latest",
                            feed="iex").get("quote")
        quote = _quote(raw)
        if quote is None:
            raise BrokerError(f"no usable quote for {symbol} right now")
        return quote

    def option_chain(self, underlying, kind, expiries, strikes):
        params = {
            "feed": "indicative", "limit": 1000, "type": kind, "root_symbol": underlying,
            "expiration_date_gte": expiries[0], "expiration_date_lte": expiries[1],
            "strike_price_gte": strikes[0], "strike_price_lte": strikes[1],
        }
        url = f"{DATA}/v1beta1/options/snapshots/{escape(underlying, safe='')}"
        chain = {}
        while True:
            page = self._get(url, **params)
            for symbol, snapshot in page["snapshots"].items():
                quote = _quote(snapshot.get("latestQuote"))
                if quote:
                    chain[Option.from_occ(symbol)] = quote
            if not page.get("next_page_token"):
                return chain
            params["page_token"] = page["next_page_token"]

    def submit(self, request):
        # If the reply is lost, this id finds the order in Alpaca's dashboard.
        client_id = f"options-lab-{uuid4()}"
        body = {
            "symbol": _symbol(request.instrument),
            "qty": str(abs(request.quantity)),
            "side": "buy" if request.quantity > 0 else "sell",
            "type": "limit",
            "limit_price": str(request.limit),
            "time_in_force": "day",
            "client_order_id": client_id,
        }
        try:
            return _order(self._send("POST", f"{TRADING}/orders", self._headers, body))
        except BrokerError as e:
            raise BrokerError(f"{e} (order {client_id})") from None

    def order(self, order_id):
        return _order(self._get(f"{TRADING}/orders/{escape(order_id, safe='')}"))

    def cancel(self, order_id):
        self._send("DELETE", f"{TRADING}/orders/{escape(order_id, safe='')}", self._headers)


def _symbol(instrument):
    return instrument.occ if isinstance(instrument, Option) else instrument.symbol


def _instrument(symbol):
    try:
        return Option.from_occ(symbol)
    except ValueError:
        return Stock(symbol)


def _quote(raw):
    """Alpaca sends 0 when a side of the market is empty."""
    try:
        bid, ask = Decimal(str(raw["bp"])), Decimal(str(raw["ap"]))
    except (TypeError, KeyError, InvalidOperation):
        return None
    return Quote(bid, ask) if 0 < bid <= ask else None


def _order(raw):
    quantity = int(Decimal(raw["qty"])) * (1 if raw["side"] == "buy" else -1)
    price = raw.get("filled_avg_price")
    return Order(
        raw["id"],
        OrderRequest(_instrument(raw["symbol"]), quantity, Decimal(raw["limit_price"])),
        ENDED.get(raw["status"], OrderStatus.OPEN),
        Decimal(raw.get("filled_qty") or 0),
        Decimal(price) if price else None,
    )
