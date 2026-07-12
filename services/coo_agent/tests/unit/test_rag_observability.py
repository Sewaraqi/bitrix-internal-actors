"""Unit tests for the RAG layer and Observability layer."""

from __future__ import annotations

from observability import CostTracker, MetricsRegistry, Tracer, estimate_cost
from rag import HashingEmbedder, build_retriever, cosine_similarity


# --- RAG ---------------------------------------------------------------


def test_empty_store_returns_no_documents():
    r = build_retriever()
    assert r.is_empty()
    assert r.retrieve("salmonella") == []


def test_retrieval_ranks_relevant_document_first(retriever):
    results = retriever.retrieve("positive salmonella test on a production line")
    assert results
    assert results[0].document.metadata.get("topic") == "salmonella"


def test_min_score_filter_can_return_empty(retriever):
    assert retriever.retrieve("xyzzy quux", min_score=0.99) == []


def test_hashing_embedder_is_deterministic():
    emb = HashingEmbedder(dim=64)
    assert emb.embed_one("hold the batch") == emb.embed_one("hold the batch")


def test_cosine_of_identical_vectors_is_one():
    v = HashingEmbedder(dim=32).embed_one("salmonella line a")
    assert abs(cosine_similarity(v, v) - 1.0) < 1e-9


# --- Observability -----------------------------------------------------


def test_metrics_counter_and_histogram():
    m = MetricsRegistry()
    m.increment("tool.calls", tool="qa")
    m.increment("tool.calls", tool="qa")
    m.observe("latency_ms", 10.0)
    snap = m.snapshot()
    assert snap["counters"]["tool.calls{tool=qa}"] == 2.0
    assert snap["histograms"]["latency_ms"]["count"] == 1


def test_tracer_builds_nested_tree():
    t = Tracer(clock=iter([0.0, 0.1, 0.2, 0.4]).__next__)
    with t.span("investigate", incident_id="c1"):
        with t.span("qa.get_lab_report"):
            pass
    tree = t.root().to_dict()
    assert tree["name"] == "investigate"
    assert tree["children"][0]["name"] == "qa.get_lab_report"


def test_tracer_marks_error_status():
    t = Tracer(clock=iter([0.0, 1.0]).__next__)
    try:
        with t.span("boom"):
            raise RuntimeError("x")
    except RuntimeError:
        pass
    assert t.root().status == "ERROR"


def test_cost_tracker_totals_and_tree():
    c = CostTracker()
    c.record("classifier", model="default-small", tokens_in=1000, tokens_out=200)
    c.record("planner", model="default-large", tokens_in=2000, tokens_out=500)
    assert c.total_tokens() == 3700
    assert c.total_cost() > 0
    assert set(c.by_component()) == {"classifier", "planner"}


def test_unknown_model_costs_zero():
    assert estimate_cost("mystery", 1000, 1000) == 0.0
