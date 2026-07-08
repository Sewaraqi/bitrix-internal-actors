"""Pytest bootstrap and shared path configuration.

The repository has no installed package metadata, and modules import shared
libraries by their top-level name (``from mcp_core import ...``,
``from schemas import ...``) rather than through the ``packages.`` prefix. This
conftest puts the required source roots on ``sys.path`` so both the application
code and the test suite resolve imports consistently:

- repo root ......... ``packages.*`` / ``services.*`` (namespace access)
- ``packages/`` ..... ``mcp_core``, ``schemas``, ``agent_runtime``, ...
- ``services/coo_agent/`` ... ``app.*`` (the COO service package)

Keeping this in one place means individual tests never manipulate ``sys.path``.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
_SOURCE_ROOTS = (
    _ROOT,
    _ROOT / "packages",
    _ROOT / "services" / "coo_agent",
)

for _path in _SOURCE_ROOTS:
    _entry = str(_path)
    if _path.is_dir() and _entry not in sys.path:
        sys.path.insert(0, _entry)
