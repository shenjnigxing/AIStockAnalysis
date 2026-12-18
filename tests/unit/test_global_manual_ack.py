from types import SimpleNamespace

import risk_core.risk as risk_module
from risk_core.risk import _global_manual_ack_required


def test_global_manual_ack_blocks_live_order_without_explicit_ack(monkeypatch):
    monkeypatch.setattr(risk_module, "settings", SimpleNamespace(require_manual_ack=True))
    assert _global_manual_ack_required("live", False) is True
    assert _global_manual_ack_required("live", True) is False


def test_global_manual_ack_does_not_change_paper_order_path(monkeypatch):
    monkeypatch.setattr(risk_module, "settings", SimpleNamespace(require_manual_ack=True))
    assert _global_manual_ack_required("paper", False) is False


def test_global_manual_ack_can_only_be_disabled_by_explicit_configuration(monkeypatch):
    monkeypatch.setattr(risk_module, "settings", SimpleNamespace(require_manual_ack=False))
    assert _global_manual_ack_required("live", False) is False
