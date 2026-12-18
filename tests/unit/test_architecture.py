"""Architecture invariants.

These tests are the guard rails for the layering rules. They fail the build
when someone reintroduces a dependency cycle, a wildcard import, raw SQL in a
route handler or a deprecated clock call.

The checks are AST based so that prose in a docstring never triggers them.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SKIP_DIRS = {".venv", ".venv311", "node_modules", ".next", ".git", "__pycache__", ".pytest_cache"}

#: Packages that sit below the domain services.
KERNEL_PACKAGES = {
    "app",
    "services",
    "data_ingest",
    "screener_core",
    "strategy_core",
    "recommendation_core",
    "backtest_core",
    "paper_trading_core",
    "broker_adapter_core",
    "risk_core",
    "notification_core",
    "research_core",
}

#: ORM calls that must never appear in a route handler.
ORM_CALLS = {"select", "scalars", "scalar", "execute", "query", "delete", "insert"}


def python_files(relative_root: str) -> list[Path]:
    base = ROOT / relative_root
    return [
        path
        for path in base.rglob("*.py")
        if not any(part in SKIP_DIRS for part in path.parts)
    ]


def source_of(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def tree_of(path: Path) -> ast.Module:
    return ast.parse(source_of(path), filename=str(path))


def called_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def dotted(node: ast.AST) -> str:
    parts: list[str] = []
    current = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
    return ".".join(reversed(parts))


def imported_modules(tree: ast.Module) -> list[str]:
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules


# ----------------------------------------------------------------------
# layering
# ----------------------------------------------------------------------
def test_services_never_import_the_http_application() -> None:
    """The domain layer must not depend on the composition root."""
    offenders: list[str] = []
    for path in python_files("services"):
        for node in ast.walk(tree_of(path)):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                if module == "app" or module.startswith("app."):
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: {module}")
    assert not offenders, "services/ must not import app.*:\n" + "\n".join(offenders)


def test_shared_packages_never_import_higher_layers() -> None:
    """packages/ is the shared kernel and must stay at the bottom."""
    offenders: list[str] = []
    for path in python_files("packages"):
        for module in imported_modules(tree_of(path)):
            head = module.split(".")[0]
            if head in KERNEL_PACKAGES:
                offenders.append(f"{path.relative_to(ROOT)}: {module}")
    assert not offenders, "packages/ must not import higher layers:\n" + "\n".join(offenders)


def test_every_service_package_is_importable() -> None:
    """Each domain package must expose an importable module root."""
    packages = {
        "services/data-ingest": "data_ingest",
        "services/screener": "screener_core",
        "services/strategy-engine": "strategy_core",
        "services/recommendation-engine": "recommendation_core",
        "services/backtest-engine": "backtest_core",
        "services/paper-trading": "paper_trading_core",
        "services/broker-adapter": "broker_adapter_core",
        "services/risk-engine": "risk_core",
        "services/notification-service": "notification_core",
        "services/research-pipeline": "research_core",
    }
    for relative, package in packages.items():
        assert (ROOT / relative / package / "__init__.py").is_file(), f"missing {relative}/{package}"


# ----------------------------------------------------------------------
# code style rules
# ----------------------------------------------------------------------
def test_no_wildcard_imports() -> None:
    """Wildcard imports hide the real API and break static analysis."""
    offenders: list[str] = []
    for relative in ("apps", "packages", "services", "tests"):
        for path in python_files(relative):
            for node in ast.walk(tree_of(path)):
                if isinstance(node, ast.ImportFrom) and any(
                    alias.name == "*" for alias in node.names
                ):
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert not offenders, "wildcard imports are not allowed:\n" + "\n".join(offenders)


def test_routes_do_not_build_sql() -> None:
    """Route handlers must not contain SQL or ORM queries."""
    offenders: list[str] = []
    for path in python_files("apps/api/app/api/routes"):
        tree = tree_of(path)
        for module in imported_modules(tree):
            if module.split(".")[0] == "sqlalchemy":
                offenders.append(f"{path.relative_to(ROOT)}: imports {module}")
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = called_name(node)
                if name in ORM_CALLS and name not in {"update"}:
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: {name}()")
    assert not offenders, "SQL leaked into the route layer:\n" + "\n".join(offenders)


def test_routes_do_not_accept_raw_dict_payloads() -> None:
    """Every write endpoint must validate its input with a pydantic model."""
    offenders: list[str] = []
    pattern = re.compile(r"^payload:\s*dict\b")
    for path in python_files("apps/api/app/api/routes"):
        for number, line in enumerate(source_of(path).splitlines(), start=1):
            if pattern.match(line.strip()):
                offenders.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert not offenders, "unvalidated dict payloads found:\n" + "\n".join(offenders)


def test_no_deprecated_clock_calls_in_application_code() -> None:
    """datetime.utcnow() is deprecated; date.today() ignores the market day."""
    offenders: list[str] = []
    for relative in ("apps/api/app", "packages", "services"):
        for path in python_files(relative):
            for node in ast.walk(tree_of(path)):
                if not isinstance(node, ast.Call):
                    continue
                name = dotted(node.func)
                if name in {"datetime.utcnow", "date.today"}:
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: {name}()")
    assert not offenders, "use stock_common.clock instead:\n" + "\n".join(offenders)
