from types import SimpleNamespace

from paper_trading_core.paper_trading import PaperTradingService


def _service_without_database():
    service = PaperTradingService.__new__(PaperTradingService)
    service.ensure_account = lambda: SimpleNamespace(id=1)
    service._market_price = lambda symbol: (_ for _ in ()).throw(
        AssertionError("invalid buy quantity must be rejected before market lookup")
    )
    return service


def test_paper_buy_rejects_non_board_lot_quantity_before_market_lookup():
    service = _service_without_database()

    for quantity in (1, 99, 101, 150, 250):
        order = SimpleNamespace(side="buy", quantity=quantity, symbol="000001")
        assert service._match(order) is False


def test_paper_buy_accepts_board_lot_quantity_for_market_evaluation():
    service = _service_without_database()
    called = []
    service._market_price = lambda symbol: called.append(symbol) or None

    order = SimpleNamespace(side="buy", quantity=100, symbol="000001")
    assert service._match(order) is False
    assert called == ["000001"]


def test_paper_odd_lot_sell_is_not_blocked_by_buy_lot_rule():
    service = _service_without_database()
    called = []
    service._market_price = lambda symbol: called.append(symbol) or None

    order = SimpleNamespace(side="sell", quantity=50, symbol="000001")
    assert service._match(order) is False
    assert called == ["000001"]
