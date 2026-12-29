import argparse

from .backtest import Config, run
from .data import load_csv, synthetic
from .strategies import STRATEGIES


def main(argv=None):
    p = argparse.ArgumentParser(description="Backtest options strategies with simulated money.")
    p.add_argument("--strategy", choices=[*STRATEGIES, "all"], default="all")
    p.add_argument("--csv", help="file with date,close columns (default: synthetic prices)")
    p.add_argument("--cash", type=float, default=100_000)
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args(argv)
    bars = load_csv(a.csv) if a.csv else synthetic(seed=a.seed)
    names = STRATEGIES if a.strategy == "all" else [a.strategy]
    print(f"{'strategy':<18}{'return':>9}{'drawdown':>10}{'sharpe':>8}{'trades':>8}")
    for name in names:
        r = run(bars, STRATEGIES[name], Config(cash=a.cash))
        opened = sum(t[1] == "open" for t in r.trades)
        print(f"{name:<18}{r.total_return:>9.1%}{r.max_drawdown:>10.1%}"
              f"{r.sharpe:>8.2f}{opened:>8}{'  halted' if r.halted else ''}")


if __name__ == "__main__":
    main()
