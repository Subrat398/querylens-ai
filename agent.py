"""Gemini-powered self-correcting Text-to-SQL agent with structured outputs and guardrails."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

import pandas as pd
from google import genai
from pydantic import BaseModel, Field

from db import execute_read_only_sql, get_schema_context
from guardrails import validate_read_only_sql

SUPPORTED_MODELS = [
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-4-argon",
]

FALLBACK_ORDER = [
    "gemini-3.5-flash-lite",
    "gemini-4-argon",
    "gemini-4-hydrogen",
]


class SQLPlan(BaseModel):
    """Structured SQL generation plan returned by Gemini."""

    can_answer: bool = Field(
        description="True if the question can be safely answered using the provided SQLite schema."
    )
    sql_query: str = Field(
        default="",
        description="A single valid SQLite SELECT or WITH query. Empty if can_answer is False.",
    )
    reasoning: str = Field(
        description="Brief 1-2 sentence explanation of which tables, joins, and filters were chosen."
    )
    chart_type: Literal["none", "bar", "line", "pie"] = Field(
        default="none",
        description="Best chart type for visualizing the query output, or 'none' for scalar/text results.",
    )
    x_column: Optional[str] = Field(
        default=None,
        description="Exact result column name to use for x-axis or labels.",
    )
    y_column: Optional[str] = Field(
        default=None,
        description="Exact numeric result column name to use for y-axis or values.",
    )
    chart_title: Optional[str] = Field(
        default=None,
        description="Concise human-readable chart title.",
    )


@dataclass
class AttemptTrace:
    attempt: int
    sql: str
    guardrail_ok: bool
    guardrail_message: str
    error: Optional[str] = None


@dataclass
class AgentResult:
    ok: bool
    question: str
    answer: str
    sql_query: str = ""
    reasoning: str = ""
    guardrail_status: str = "PASS"
    guardrail_message: str = ""
    chart_type: str = "none"
    x_column: Optional[str] = None
    y_column: Optional[str] = None
    chart_title: Optional[str] = None
    dataframe: Optional[pd.DataFrame] = None
    retries: int = 0
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    model_used: str = ""
    traces: List[AttemptTrace] = field(default_factory=list)
    error_message: Optional[str] = None


def _extract_usage(interaction: Any) -> Dict[str, int]:
    """Safely extract token counts from a Gemini Interaction response."""
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return {"input": 0, "output": 0, "total": 0}
    return {
        "input": int(getattr(usage, "total_input_tokens", 0) or 0),
        "output": int(getattr(usage, "total_output_tokens", 0) or 0),
        "total": int(getattr(usage, "total_tokens", 0) or 0),
    }


def _is_transient_capacity_error(exc: Exception) -> bool:
    """Return True for temporary 503/429 high-demand or rate-limit errors."""
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("503", "429", "service_unavailable", "high demand", "overloaded", "resource_exhausted")
    )


def _create_interaction_with_fallback(
    client: genai.Client,
    primary_model: str,
    **kwargs: Any,
) -> tuple[Any, str]:
    """Call client.interactions.create with automatic model fallback on 503/429 spikes."""
    candidates = [primary_model] + [m for m in FALLBACK_ORDER if m != primary_model]
    last_exc: Optional[Exception] = None
    for candidate in candidates:
        try:
            interaction = client.interactions.create(model=candidate, **kwargs)
            return interaction, candidate
        except Exception as exc:
            last_exc = exc
            if not _is_transient_capacity_error(exc):
                raise
    assert last_exc is not None
    raise last_exc


def _generate_sql_plan(
    client: genai.Client,
    model: str,
    schema_context: str,
    question: str,
    retry_context: Optional[str] = None,
    chat_history: Optional[List[Dict[str, str]]] = None,
) -> tuple[SQLPlan, Dict[str, int], str]:
    """Call Gemini Interactions API with strict JSON Schema output to produce a SQLPlan."""
    system_instruction = (
        "You are QueryLens, a senior SQLite data analyst.\n"
        "Rules:\n"
        "1. Only write valid SQLite syntax using ONLY tables and columns from the provided schema.\n"
        "2. Generate strictly read-only SELECT or WITH queries. Never write INSERT, UPDATE, DELETE, DROP, ALTER, or PRAGMA.\n"
        "3. If the user asks to modify/delete data or asks something unrelated to the schema, set can_answer=False and explain why.\n"
        "4. Use clean column aliases (e.g., total_revenue, order_count) and match x_column/y_column exactly to your SELECT aliases.\n"
        "5. Limit large unaggregated lists to at most 50 rows."
    )

    prompt_parts = [f"Database Schema:\n{schema_context}"]
    if chat_history:
        recent = chat_history[-3:]
        history_lines = [
            f"- Previous Q: {item['question']} | SQL: {item.get('sql', '')}"
            for item in recent
            if item.get("question")
        ]
        if history_lines:
            prompt_parts.append("\nRecent Conversation Context (use only if the user asks a follow-up):\n" + "\n".join(history_lines))

    prompt_parts.append(f"\nUser Question: {question}")
    if retry_context:
        prompt_parts.append(
            f"\nPrevious SQL attempt failed with a SQLite error. Fix the SQL query:\n{retry_context}"
        )

    interaction, model_used = _create_interaction_with_fallback(
        client,
        primary_model=model,
        input="\n".join(prompt_parts),
        system_instruction=system_instruction,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": SQLPlan.model_json_schema(),
        },
        generation_config={"temperature": 0.1},
    )

    plan = SQLPlan.model_validate_json(interaction.output_text)
    return plan, _extract_usage(interaction), model_used


def _summarize_results(
    client: genai.Client,
    model: str,
    question: str,
    sql_query: str,
    df: pd.DataFrame,
) -> tuple[str, Dict[str, int], str]:
    """Generate a grounded natural-language summary strictly from executed query rows."""
    if df.empty:
        return (
            "The query ran successfully, but no matching rows were found for your criteria.",
            {"input": 0, "output": 0, "total": 0},
            model,
        )

    preview_csv = df.head(30).to_csv(index=False)
    prompt = (
        f"User Question: {question}\n"
        f"Executed SQL: {sql_query}\n"
        f"Returned Rows ({len(df)} total, showing up to 30):\n{preview_csv}\n\n"
        "Write a clear, concise 2-3 sentence answer grounded ONLY in the returned numbers above. "
        "Format currency cleanly when appropriate and do not invent any values not shown."
    )

    interaction, model_used = _create_interaction_with_fallback(
        client,
        primary_model=model,
        input=prompt,
        system_instruction="You summarize SQL query results accurately and concisely without hallucinating.",
        generation_config={"temperature": 0.2},
    )
    return (interaction.output_text or "").strip(), _extract_usage(interaction), model_used


def run_query_agent(
    question: str,
    db_path: str,
    api_key: str,
    model: str = "gemini-4-hydrogen",
    max_retries: int = 2,
    chat_history: Optional[List[Dict[str, str]]] = None,
) -> AgentResult:
    """Run the full Text-to-SQL pipeline: schema grounding -> guardrails -> self-correction -> summary."""
    started = time.perf_counter()

    if not api_key or not api_key.strip():
        return AgentResult(
            ok=False,
            question=question,
            answer="Missing Gemini API key. Add GEMINI_API_KEY in .env, Streamlit Secrets, or the sidebar.",
            guardrail_status="ERROR",
            error_message="Missing API key",
        )

    if not question or not question.strip():
        return AgentResult(
            ok=False,
            question=question,
            answer="Please enter a question to analyze.",
            guardrail_status="ERROR",
            error_message="Empty question",
        )

    client = genai.Client(api_key=api_key.strip())
    schema_context = get_schema_context(db_path)

    total_in = 0
    total_out = 0
    total_tok = 0
    traces: List[AttemptTrace] = []
    retry_context: Optional[str] = None
    last_plan: Optional[SQLPlan] = None
    active_model = model

    for attempt in range(max_retries + 1):
        try:
            plan, usage, active_model = _generate_sql_plan(
                client=client,
                model=active_model,
                schema_context=schema_context,
                question=question.strip(),
                retry_context=retry_context,
                chat_history=chat_history,
            )
            total_in += usage["input"]
            total_out += usage["output"]
            total_tok += usage["total"]
            last_plan = plan
        except Exception as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            return AgentResult(
                ok=False,
                question=question,
                answer=f"Gemini API error while planning query: {exc}",
                guardrail_status="ERROR",
                latency_ms=latency_ms,
                input_tokens=total_in,
                output_tokens=total_out,
                total_tokens=total_tok,
                model_used=active_model,
                traces=traces,
                error_message=str(exc),
            )

        if not plan.can_answer:
            # Check if the user asked for a destructive operation so we surface BLOCKED badge clearly
            lowered = question.lower()
            is_write_intent = any(
                w in lowered for w in ("delete ", "drop ", "update ", "insert ", "truncate ", "alter ")
            )
            latency_ms = int((time.perf_counter() - started) * 1000)
            return AgentResult(
                ok=False,
                question=question,
                answer=plan.reasoning or "This question cannot be answered safely from the current schema.",
                sql_query=plan.sql_query,
                reasoning=plan.reasoning,
                guardrail_status="BLOCKED" if is_write_intent else "REJECTED",
                guardrail_message="Blocked before execution by safety policy.",
                retries=attempt,
                latency_ms=latency_ms,
                input_tokens=total_in,
                output_tokens=total_out,
                total_tokens=total_tok,
                model_used=active_model,
                traces=traces,
            )

        is_safe, guardrail_msg = validate_read_only_sql(plan.sql_query)
        if not is_safe:
            traces.append(
                AttemptTrace(
                    attempt=attempt + 1,
                    sql=plan.sql_query,
                    guardrail_ok=False,
                    guardrail_message=guardrail_msg,
                    error=guardrail_msg,
                )
            )
            latency_ms = int((time.perf_counter() - started) * 1000)
            return AgentResult(
                ok=False,
                question=question,
                answer=f"Query execution stopped by SQL safety guardrail: {guardrail_msg}",
                sql_query=plan.sql_query,
                reasoning=plan.reasoning,
                guardrail_status="BLOCKED",
                guardrail_message=guardrail_msg,
                retries=attempt,
                latency_ms=latency_ms,
                input_tokens=total_in,
                output_tokens=total_out,
                total_tokens=total_tok,
                model_used=active_model,
                traces=traces,
                error_message=guardrail_msg,
            )

        try:
            df = execute_read_only_sql(db_path, plan.sql_query)
            traces.append(
                AttemptTrace(
                    attempt=attempt + 1,
                    sql=plan.sql_query,
                    guardrail_ok=True,
                    guardrail_message=guardrail_msg,
                    error=None,
                )
            )
            summary, sum_usage, active_model = _summarize_results(
                client=client,
                model=active_model,
                question=question.strip(),
                sql_query=plan.sql_query,
                df=df,
            )
            total_in += sum_usage["input"]
            total_out += sum_usage["output"]
            total_tok += sum_usage["total"]

            latency_ms = int((time.perf_counter() - started) * 1000)
            return AgentResult(
                ok=True,
                question=question,
                answer=summary,
                sql_query=plan.sql_query,
                reasoning=plan.reasoning,
                guardrail_status="PASS",
                guardrail_message=guardrail_msg,
                chart_type=plan.chart_type,
                x_column=plan.x_column,
                y_column=plan.y_column,
                chart_title=plan.chart_title,
                dataframe=df,
                retries=attempt,
                latency_ms=latency_ms,
                input_tokens=total_in,
                output_tokens=total_out,
                total_tokens=total_tok,
                model_used=active_model,
                traces=traces,
            )
        except Exception as sql_exc:
            traces.append(
                AttemptTrace(
                    attempt=attempt + 1,
                    sql=plan.sql_query,
                    guardrail_ok=True,
                    guardrail_message=guardrail_msg,
                    error=str(sql_exc),
                )
            )
            retry_context = f"Failed SQL:\n{plan.sql_query}\n\nSQLite Error:\n{sql_exc}"

    latency_ms = int((time.perf_counter() - started) * 1000)
    return AgentResult(
        ok=False,
        question=question,
        answer="I could not generate a valid SQL query after automatic retries. Try rephrasing your question.",
        sql_query=last_plan.sql_query if last_plan else "",
        reasoning=last_plan.reasoning if last_plan else "",
        guardrail_status="FAILED",
        guardrail_message=traces[-1].error if traces else "Execution failed",
        retries=max_retries,
        latency_ms=latency_ms,
        input_tokens=total_in,
        output_tokens=total_out,
        total_tokens=total_tok,
        model_used=active_model,
        traces=traces,
        error_message=traces[-1].error if traces else "Execution failed",
    )
