"""Import-boundary test (plan task E-02, enforcing plan section H.2).

Nothing under ``cts/strategies`` or ``cts/portfolio`` may import the risk
engine (``cts.risk.engine``), the execution layer (``cts.execution``) or
``ccxt``: a strategy or the allocator must be unable to reach the exchange or
bypass the independent risk layer (plan H.2, import-boundary layer). The
check is an AST walk, so comments and strings do not count but every
``import`` / ``from ... import`` form does, including imports nested inside
functions and relative imports.

Until plan task E-13 creates ``cts/strategies`` the directory walk finds no
files; the detector itself is exercised on in-memory sources so the test
stays meaningful (and green) in the meantime.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STRATEGIES_DIR = ROOT / "cts" / "strategies"
PORTFOLIO_DIR = ROOT / "cts" / "portfolio"
GUARDED_DIRS = (STRATEGIES_DIR, PORTFOLIO_DIR)
FORBIDDEN_PREFIXES = ("cts.risk.engine", "cts.execution", "ccxt")


def _is_forbidden(name: str) -> bool:
    return any(name == prefix or name.startswith(prefix + ".") for prefix in FORBIDDEN_PREFIXES)


def _resolve_relative(package: str, level: int, module: str | None) -> str:
    """Resolve ``from <dots><module> import ...`` relative to ``package``."""
    if level == 0:
        return module or ""
    parts = package.split(".") if package else []
    base = parts[: len(parts) - (level - 1)]
    if module:
        base = [*base, *module.split(".")]
    return ".".join(base)


def find_violations(source: str, package: str, filename: str = "<memory>") -> list[str]:
    """Return ``"<file>:<line>: <imported name>"`` for every forbidden import.

    ``package`` is the dotted package that contains the module (for
    ``cts/strategies/foo.py`` it is ``cts.strategies``; for a package
    ``__init__.py`` it is the package itself).
    """
    tree = ast.parse(source, filename=filename)
    violations: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            candidates = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = _resolve_relative(package, node.level, node.module)
            candidates = [module, *(f"{module}.{alias.name}" for alias in node.names)]
        else:
            continue
        for name in candidates:
            if _is_forbidden(name):
                violations.append((node.lineno, name))
                break
    return [f"{filename}:{line}: {name}" for line, name in sorted(violations)]


def _package_of(path: Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    else:
        parts = parts[:-1]
    return ".".join(parts)


@pytest.mark.parametrize("directory", GUARDED_DIRS, ids=lambda d: d.name)
def test_strategies_and_portfolio_do_not_import_risk_engine_execution_or_ccxt(directory: Path) -> None:
    assert directory.is_dir(), f"{directory} must exist (E-13 / E-14)"
    files = sorted(directory.rglob("*.py"))
    assert files, f"no python files under {directory}"
    violations: list[str] = []
    for path in files:
        violations.extend(find_violations(path.read_text(encoding="utf-8"), _package_of(path), str(path)))
    assert violations == [], f"forbidden imports under {directory}:\n" + "\n".join(violations)


def test_detector_catches_every_forbidden_form() -> None:
    source = "\n".join(
        [
            "import ccxt",
            "import ccxt.pro as pro",
            "from cts.risk import engine",
            "from cts.risk.engine import RiskEngine",
            "from cts.execution.oms import OrderManager",
            "from ..execution import oms",
            "from ..risk.engine import RiskEngine as RE",
            "def late():",
            "    import ccxt",
        ]
    )
    violations = find_violations(source, "cts.strategies")
    assert [v.split(": ")[1] for v in violations] == [
        "ccxt",
        "ccxt.pro",
        "cts.risk.engine",
        "cts.risk.engine",
        "cts.execution.oms",
        "cts.execution",
        "cts.risk.engine",
        "ccxt",
    ]


def test_detector_allows_permitted_imports() -> None:
    source = "\n".join(
        [
            "import numpy as np",
            "from cts.core.types import Candle",
            "from cts.risk import limits",
            "from cts.risk.limits import MaxLeverage",
            "from . import base",
            "from .base import Strategy",
            "from ..features import structure",
        ]
    )
    assert find_violations(source, "cts.strategies") == []


def test_package_resolution_from_path() -> None:
    assert _package_of(ROOT / "cts" / "strategies" / "bos_choch.py") == "cts.strategies"
    assert _package_of(ROOT / "cts" / "strategies" / "__init__.py") == "cts.strategies"
    assert _package_of(ROOT / "cts" / "strategies" / "sub" / "__init__.py") == "cts.strategies.sub"
