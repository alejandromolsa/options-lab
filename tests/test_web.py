import json
from http.client import HTTPConnection
from threading import Thread

import pytest

from options_lab.backtest import run
from options_lab.data import synthetic
from options_lab.strategies import STRATEGIES
from options_lab.web.api import Api
from options_lab.web.server import make_server


@pytest.fixture
def server():
    s = make_server(port=0)
    Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def call(server, method, path, body=None, **headers):
    c = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    c.request(method, path, body, headers)
    r = c.getresponse()
    return r.status, r.read()


def test_backtest_matches_the_command_line():
    shown = Api().backtest({"seed": "7"})
    for name, strategy in STRATEGIES.items():
        r = run(synthetic(seed=7), strategy)
        assert shown["strategies"][name]["return"] == r.total_return
        assert len(shown["strategies"][name]["equity"]) == len(shown["dates"])


def test_range_only_shortens_the_view():
    full, part = (Api().backtest({"range": r}) for r in ("all", "3m"))
    assert part["dates"] == full["dates"][-len(part["dates"]):]
    a, b = (x["strategies"]["collar"]["equity"] for x in (full, part))
    assert a[-len(b):] == b


@pytest.mark.parametrize("params", [{"cash": "nan"}, {"cash": "-1"}, {"seed": "x"}, {"range": "2w"}])
def test_bad_backtest_input(params):
    with pytest.raises(ValueError):
        Api().backtest(params)


@pytest.mark.parametrize("name", STRATEGIES)
def test_reviewed_orders_can_be_sent_once(name):
    api = Api()
    reviewed = api.plan({"strategy": name})
    assert api.paper()["orders"] == []
    result = api.submit({"id": reviewed["id"]})
    assert all(o["status"] == "filled" for o in result["sent"])
    assert len(result["sent"]) == len(reviewed["orders"]) == len(result["paper"]["positions"])
    with pytest.raises(ValueError):
        api.submit({"id": reviewed["id"]})


def test_server_pages_and_errors(server):
    for path in ("/", "/style.css", "/app.js", "/icon.svg", "/api/paper"):
        assert call(server, "GET", path)[0] == 200
    assert call(server, "GET", "/../server.py")[0] == 404
    status, body = call(server, "GET", "/api/option?vol=0")
    assert status == 400 and "vol" in json.loads(body)["error"]


def test_server_refuses_other_sites(server):
    assert call(server, "GET", "/api/paper", Host="evil.example")[0] == 403
    assert call(server, "POST", "/api/paper/reset", "{}")[0] == 415
    assert call(server, "POST", "/api/paper/reset", "{}",
                **{"Content-Type": "application/json"})[0] == 200
