"""The common interface that every investment API plugs into.

Strategies and the paper-trading code only use the types in this file. Each
broker translates them to and from its own API, so adding one never changes
the rest of the program.
"""
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

CONTRACT_SIZE = 100  # shares per standard US option contract


class BrokerError(Exception):
    """The broker refused a request or could not be reached."""


class OrderStatus(Enum):
    OPEN = "open"
    FILLED = "filled"
    CANCELED = "canceled"  # also expired
    REJECTED = "rejected"


@dataclass(frozen=True)
class Stock:
    symbol: str


@dataclass(frozen=True)
class Option:
    underlying: str
    expiry: date
    kind: str  # "call" or "put"
    strike: Decimal

    @property
    def occ(self):
        """Standard US option symbol, for example AAPL240119C00100000."""
        return (f"{self.underlying}{self.expiry:%y%m%d}{self.kind[0].upper()}"
                f"{int(self.strike * 1000):08d}")

    @classmethod
    def from_occ(cls, symbol):
        m = re.fullmatch(r"([A-Z.]+\d?)(\d\d)(\d\d)(\d\d)([CP])(\d{8})", symbol)
        if not m:
            raise ValueError(f"not an option symbol: {symbol!r}")
        root, yy, mm, dd, kind, strike = m.groups()
        return cls(root, date(2000 + int(yy), int(mm), int(dd)),
                   "call" if kind == "C" else "put", Decimal(strike) / 1000)


@dataclass(frozen=True)
class Quote:
    bid: Decimal
    ask: Decimal

    @property
    def mid(self):
        return (self.bid + self.ask) / 2


@dataclass(frozen=True)
class Account:
    currency: str
    cash: Decimal
    equity: Decimal


@dataclass(frozen=True)
class Position:
    instrument: Stock | Option
    quantity: Decimal  # shares or contracts, negative when short


@dataclass(frozen=True)
class OrderRequest:
    """A limit order, valid for the day."""
    instrument: Stock | Option
    quantity: int  # shares or contracts: positive buys, negative sells
    limit: Decimal

    def __post_init__(self):
        if self.quantity == 0 or self.limit <= 0:
            raise ValueError("quantity must not be zero and limit must be positive")


@dataclass(frozen=True)
class Order:
    id: str
    request: OrderRequest
    status: OrderStatus
    filled: Decimal = Decimal(0)  # shares or contracts, always positive
    average_price: Decimal | None = None


class Broker(ABC):
    """Implement these methods to connect a new API. Raise BrokerError on failure."""

    @abstractmethod
    def account(self) -> Account: ...

    @abstractmethod
    def positions(self) -> list[Position]: ...

    @abstractmethod
    def quote(self, instrument: Stock | Option) -> Quote: ...

    @abstractmethod
    def option_chain(self, underlying: str, kind: str, expiries: tuple[date, date],
                     strikes: tuple[Decimal, Decimal]) -> dict[Option, Quote]:
        """Options with a usable quote inside both ranges, ends included."""

    @abstractmethod
    def submit(self, request: OrderRequest) -> Order: ...

    @abstractmethod
    def order(self, order_id: str) -> Order: ...

    @abstractmethod
    def cancel(self, order_id: str) -> None: ...
