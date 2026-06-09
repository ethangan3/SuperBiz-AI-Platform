from __future__ import annotations

from types import SimpleNamespace

from backend.app.services.agent_evaluator import (
    keyword_hit_rate,
    score_agent_eval_case,
    simple_answer_from_sources,
    source_hit,
)
from backend.app.services.agent_governance import build_agent_run_analytics, estimate_token_count


def test_estimate_token_count_handles_ascii_and_cjk() -> None:
    assert estimate_token_count("hello world") >= 1
    assert estimate_token_count("CPU 使用率过高排查") >= 1
    assert estimate_token_count("") == 0


def test_build_agent_run_analytics_aggregates_core_metrics() -> None:
    runs = [
        SimpleNamespace(
            status="success",
            duration_ms=100,
            model="qwen-plus",
            input_tokens=100,
            output_tokens=40,
            total_tokens=140,
            estimated_cost=0.01,
            tool_call_count=1,
        ),
        SimpleNamespace(
            status="failed",
            duration_ms=300,
            model="qwen-plus",
            input_tokens=50,
            output_tokens=10,
            total_tokens=60,
            estimated_cost=0.004,
            tool_call_count=0,
        ),
    ]

    analytics = build_agent_run_analytics(runs)  # type: ignore[arg-type]

    assert analytics["total_runs"] == 2
    assert analytics["success_rate"] == 0.5
    assert analytics["avg_duration_ms"] == 200
    assert analytics["total_tokens"] == 200
    assert analytics["tool_call_count"] == 1
    assert analytics["model_distribution"] == {"qwen-plus": 2}


def test_agent_eval_keyword_and_source_rules() -> None:
    sources = [
        {
            "file_name": "cpu-runbook.md",
            "document_id": "doc-1",
            "chunk_id": "chunk-1",
            "content": "Check CPU saturation and inspect recent deployments.",
            "score": 0.92,
            "metadata": {"source_key": "cpu-runbook.md"},
        }
    ]

    assert keyword_hit_rate("CPU,deployments", sources[0]["content"]) == 1
    assert source_hit(["cpu-runbook"], sources) is True


def test_agent_eval_case_scoring_respects_tool_expectation() -> None:
    eval_case = SimpleNamespace(
        expected_output="CPU,deployments",
        expected_sources=["cpu-runbook"],
        should_call_tools=True,
    )
    sources = [
        {
            "file_name": "cpu-runbook.md",
            "document_id": "doc-1",
            "chunk_id": "chunk-1",
            "content": "Check CPU saturation and inspect recent deployments.",
            "score": 0.92,
            "metadata": {},
        }
    ]
    tool_calls = [{"name": "knowledge_retrieve", "status": "success"}]

    passed, score, reason, metrics = score_agent_eval_case(
        eval_case=eval_case,  # type: ignore[arg-type]
        answer=simple_answer_from_sources(sources),
        sources=sources,
        tool_calls=tool_calls,
    )

    assert passed is True
    assert score >= 0.7
    assert metrics["tool_expectation_met"] is True
    assert "source_hit=True" in reason


def test_simple_answer_from_sources_does_not_return_unbounded_context() -> None:
    sources = [{"content": "x" * 3000, "score": 1}]

    answer = simple_answer_from_sources(sources)

    assert len(answer) <= 2000
