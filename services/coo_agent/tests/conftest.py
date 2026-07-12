"""Shared fixtures for the COO Agent test suite.

Adds the ``tests`` directory to ``sys.path`` so the ``mocks`` helper package is
importable from any test module, and exposes ready-built support-layer objects
(tool stack, evidence manager, guardrails, retriever) as fixtures.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

from app.config import get_settings
from app.evidence import EvidenceManager
from app.guardrails import Authorizer, InputPolicy, OutputPolicy
from app.tools import build_tool_stack
from rag import build_retriever, seed_default_knowledge

from mocks.backends import salmonella_backend


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def backend():
    return salmonella_backend()


@pytest.fixture
def tool_stack(backend):
    return build_tool_stack(backend=backend)


@pytest.fixture
def gateway(tool_stack):
    return tool_stack[0]


@pytest.fixture
def selector(tool_stack):
    return tool_stack[1]


@pytest.fixture
def evidence():
    return EvidenceManager(crisis_id="crisis_test")


@pytest.fixture
def authorizer():
    return Authorizer()


@pytest.fixture
def input_policy():
    return InputPolicy()


@pytest.fixture
def output_policy():
    return OutputPolicy()


@pytest.fixture
def retriever():
    r = build_retriever(top_k=3)
    seed_default_knowledge(r)
    return r
