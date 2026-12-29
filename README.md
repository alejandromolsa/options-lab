# options-lab

A rule-based options strategy backtester and paper trader. It uses simulated
money only.

## What it does

- Black-Scholes prices, Greeks and implied volatility
- Four strategies: covered call, cash-secured put, protective put and collar
- Commissions, slippage, position sizing and a drawdown stop
- One interface for investment APIs, with Alpaca paper trading as the first

## Run it

    pip install -e ".[dev]"
    options-lab
    options-lab --strategy collar --csv prices.csv
    pytest

The CSV needs `date,close` columns, with ISO dates, oldest first. Without a CSV,
the program generates random prices, which say nothing about real performance.

## Visual interface

    options-web
    options-web --csv prices.csv

This opens a page in your browser, served only on your computer. It works on
wide and narrow screens, in light and dark mode, and has three parts:

- **Backtest**: balance over time, results and trades for each strategy
- **Trade**: review and send orders to the offline simulated broker
- **Pricer**: option price, Greeks and profit at expiry

The simulated account is cleared when you stop the program. The interface never
connects to Alpaca. Its design, icons and code are original, with no third-party
assets.

## Paper trading

Try it offline, with made-up prices:

    options-paper collar --submit

To use Alpaca, set `APCA_API_KEY_ID` and `APCA_API_SECRET_KEY` to your **paper**
keys. Never commit them. Then:

    options-paper covered-call AAPL --broker alpaca-paper
    options-paper covered-call AAPL --broker alpaca-paper --submit

The first command only shows the orders. The second sends them to your paper
account. If an order does not fill in 30 seconds, the program stops and leaves
it open for the day.

## Add another API

1. Create a class in `src/options_lab/brokers/` that extends `Broker` from
   `base.py` and implements its seven methods.
2. Add it to `BROKERS` in `src/options_lab/brokers/__init__.py`.

Strategies and `options-paper` then work with it unchanged.

## Limitations

- Option prices come from a model using recent realised volatility, not from
  historical option quotes. Real premiums differ.
- Options are European and cash-settled. Dividends, early assignment, taxes,
  share trading costs and interest on cash are not modelled.
- `options-paper` opens positions but does not close or roll them, and does not
  apply the backtester's position sizing or drawdown stop.
- Alpaca's free option quotes are indicative, not official.
- The drawdown stop blocks new positions. Open ones run until expiry.

## Ideas for later

- Import historical option chains
- Vertical spreads and iron condors
- Delta-based strike selection
- Portfolio-level Greeks and an HTML report

For learning and research. Not investment advice.

## License

[MIT](LICENSE)
