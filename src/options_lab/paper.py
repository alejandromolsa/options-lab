"""Open a strategy through any broker, with simulated money."""
import argparse
import time
from datetime import date, timedelta
from decimal import Decimal

from .brokers import (BROKERS, CONTRACT_SIZE, BrokerError, Option, OrderRequest,
                      OrderStatus, Stock, connect)
from .strategies import STRATEGIES

CENT = Decimal("0.01")
STRIKE_WINDOW = Decimal("0.03")  # accept strikes this far from the target


def plan(broker, strategy, symbol, units=1, days=30, today=None):
    """Choose real contracts and return the orders, without sending them."""
    if units < 1:
        raise ValueError("units must be at least 1")
    today = today or date.today()
    target = today + timedelta(days=days)
    expiries = (today + timedelta(days=max(days // 2, 1)), today + timedelta(days=days * 2))
    stock = Stock(symbol)
    spot = broker.quote(stock)

    orders, needed = [], Decimal(0)
    if strategy.holds_shares:
        shares = units * CONTRACT_SIZE
        orders.append(OrderRequest(stock, shares, spot.ask.quantize(CENT)))
        needed += shares * spot.ask

    legs = []
    for kind, multiple, quantity in strategy.template:
        strike = spot.mid * Decimal(str(multiple))
        chain = broker.option_chain(symbol, kind, expiries, (
            (strike * (1 - STRIKE_WINDOW)).quantize(CENT),
            (strike * (1 + STRIKE_WINDOW)).quantize(CENT)))
        legs.append((strike, quantity * units, chain))
    shared = set.intersection(*({o.expiry for o in chain} for _, _, chain in legs))
    if not shared:
        raise BrokerError(f"no suitable {symbol} options found around {target}")
    expiry = min(shared, key=lambda d: (abs(d - target), d))

    # Buy protection before selling anything.
    for strike, quantity, chain in sorted(legs, key=lambda leg: -leg[1]):
        option = min((o for o in chain if o.expiry == expiry),
                     key=lambda o: (abs(o.strike - strike), o.strike))
        price = chain[option].ask if quantity > 0 else chain[option].bid
        orders.append(OrderRequest(option, quantity, price.quantize(CENT)))
        if quantity > 0:
            needed += price * quantity * CONTRACT_SIZE
        elif option.kind == "put":
            needed += option.strike * -quantity * CONTRACT_SIZE

    cash = broker.account().cash
    if needed > cash:
        raise BrokerError(f"needs {needed:,.2f} in cash but the account has {cash:,.2f}")
    return orders


def execute(broker, requests, wait=30, sleep=time.sleep):
    """Send orders one by one, yielding each. Stop at the first that does not fill in time.

    Later orders can depend on earlier ones: a covered call needs its shares.
    """
    for request in requests:
        order = broker.submit(request)
        for _ in range(wait):
            if order.status is not OrderStatus.OPEN:
                break
            sleep(1)
            order = broker.order(order.id)
        yield order
        if order.status is not OrderStatus.FILLED:
            return


def describe(request):
    i = request.instrument
    name = (f"{i.underlying} {i.expiry} {i.strike.normalize():f} {i.kind}"
            if isinstance(i, Option) else f"{i.symbol} shares")
    side = "buy" if request.quantity > 0 else "sell"
    return f"{side} {abs(request.quantity)} {name} at {request.limit}"


def main(argv=None):
    p = argparse.ArgumentParser(description="Open an options strategy with simulated money.")
    p.add_argument("strategy", choices=STRATEGIES)
    p.add_argument("symbol", nargs="?", default="SPY", type=str.upper)
    p.add_argument("--broker", choices=BROKERS, default="simulated")
    p.add_argument("--units", type=int, default=1, help="contracts per leg")
    p.add_argument("--days", type=int, default=30, help="days to expiry to aim for")
    p.add_argument("--submit", action="store_true", help="send the orders (default: only show them)")
    a = p.parse_args(argv)
    if a.units < 1 or a.days < 1:
        p.error("--units and --days must be at least 1")
    filled = 0
    try:
        broker = connect(a.broker)
        requests = plan(broker, STRATEGIES[a.strategy], a.symbol, a.units, a.days)
        for request in requests:
            print(describe(request))
        if not a.submit:
            print("Nothing sent. Add --submit to send these orders.")
            return
        print("Sending:")
        for order in execute(broker, requests):
            print(f"{order.status.value}: {describe(order.request)} (order {order.id})")
            filled += order.status is OrderStatus.FILLED
    except BrokerError as e:
        raise SystemExit(f"error: {e}\nIf you used --submit, check the account for orders.")
    if filled < len(requests):
        raise SystemExit(f"Stopped: {filled} of {len(requests)} orders filled. "
                         "Orders already sent stay in place, so check the account.")


if __name__ == "__main__":
    main()
