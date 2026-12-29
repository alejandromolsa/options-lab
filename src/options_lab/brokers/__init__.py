"""Investment APIs behind one interface. Add new ones to BROKERS."""
from .alpaca import AlpacaPaperBroker
from .base import (CONTRACT_SIZE, Account, Broker, BrokerError, Option, Order,
                   OrderRequest, OrderStatus, Position, Quote, Stock)
from .simulated import SimulatedBroker

# Name used on the command line -> function that builds the broker.
BROKERS = {
    "simulated": SimulatedBroker,
    "alpaca-paper": AlpacaPaperBroker.from_env,
}


def connect(name) -> Broker:
    try:
        build = BROKERS[name]
    except KeyError:
        raise BrokerError(f"unknown broker {name!r}, choose from {', '.join(BROKERS)}") from None
    return build()
