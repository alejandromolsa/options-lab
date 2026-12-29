"""An offline broker with made-up prices. Needs no account or keys."""
from datetime import date, timedelta
from decimal import Decimal
from itertools import count

from ..pricing import price
from .base import (CONTRACT_SIZE, Account, Broker, BrokerError, Option, Order,
                   OrderStatus, Position, Quote, Stock)

CENT = Decimal("0.01")


class SimulatedBroker(Broker):
    """Fills an order at once if its limit reaches the quote. Otherwise it stays open."""

    def __init__(self, cash=100_000, prices=None, vol=0.2, rate=0.03, today=None):
        self.cash = Decimal(cash)
        self.prices = prices or {"SPY": 500.0}
        self.vol, self.rate = vol, rate
        self.today = today or date.today()
        self._held, self._orders, self._ids = {}, {}, count(1)

    def quote(self, instrument):
        symbol = instrument.symbol if isinstance(instrument, Stock) else instrument.underlying
        if symbol not in self.prices:
            raise BrokerError(f"no price for {symbol}")
        value, spread = self.prices[symbol], 0.0002
        if isinstance(instrument, Option):
            years = max((instrument.expiry - self.today).days, 0) / 365
            value = price(instrument.kind, value, float(instrument.strike), years,
                          self.rate, self.vol)
            spread = 0.02
        mid = Decimal(str(value))
        half = max(mid * Decimal(str(spread)) / 2, CENT / 2)
        return Quote(max((mid - half).quantize(CENT), Decimal(0)), (mid + half).quantize(CENT))

    def account(self):
        return Account("USD", self.cash, self.cash + sum(
            self.quote(i).mid * n * _size(i) for i, n in self._held.items()))

    def positions(self):
        return [Position(i, Decimal(n)) for i, n in self._held.items()]

    def option_chain(self, underlying, kind, expiries, strikes):
        """Every Friday, with strikes 1.00 apart."""
        chain, day = {}, expiries[0]
        while day <= expiries[1]:
            if day.weekday() == 4 and day > self.today:
                for strike in range(int(strikes[0].to_integral_value("ROUND_CEILING")),
                                    int(strikes[1]) + 1):
                    option = Option(underlying, day, kind, Decimal(strike))
                    quote = self.quote(option)
                    if quote.bid > 0:
                        chain[option] = quote
            day += timedelta(days=1)
        return chain

    def submit(self, request):
        quote = self.quote(request.instrument)
        buying = request.quantity > 0
        fill = quote.ask if buying else quote.bid
        order_id, status = str(next(self._ids)), OrderStatus.OPEN
        if fill > 0 and (request.limit >= fill if buying else request.limit <= fill):
            held = dict(self._held)
            held[request.instrument] = held.get(request.instrument, 0) + request.quantity
            cash = self.cash - fill * request.quantity * _size(request.instrument)
            if _covered(held, cash):
                self._held = {i: n for i, n in held.items() if n}
                self.cash, status = cash, OrderStatus.FILLED
            else:
                status = OrderStatus.REJECTED
        done = status is OrderStatus.FILLED
        order = Order(order_id, request, status,
                      Decimal(abs(request.quantity)) if done else Decimal(0),
                      fill if done else None)
        self._orders[order_id] = order
        return order

    def order(self, order_id):
        try:
            return self._orders[order_id]
        except KeyError:
            raise BrokerError(f"no order {order_id}") from None

    def cancel(self, order_id):
        order = self.order(order_id)
        if order.status is not OrderStatus.OPEN:
            raise BrokerError(f"order {order_id} is already {order.status.value}")
        self._orders[order_id] = Order(order_id, order.request, OrderStatus.CANCELED)


def _size(instrument):
    return CONTRACT_SIZE if isinstance(instrument, Option) else 1


def _covered(held, cash):
    """No borrowing, no short shares, and every short option fully backed."""
    needed = Decimal(0)
    shares = {i.symbol: n for i, n in held.items() if isinstance(i, Stock)}
    for i, n in held.items():
        if isinstance(i, Option) and n < 0:
            if i.kind == "put":
                needed += i.strike * CONTRACT_SIZE * -n
            else:
                shares[i.underlying] = shares.get(i.underlying, 0) + n * CONTRACT_SIZE
    return cash >= needed and all(n >= 0 for n in shares.values())
