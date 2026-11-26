"""QueryLens AI — Streamlit UI for Self-Correcting Text-to-SQL Analytics."""

from __future__ import annotations

import os
from typing import Optional

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

from agent import SUPPORTED_MODELS, AgentResult, run_query_agent
from db import get_schema_context, get_table_preview, init_sample_db, load_csv_to_db

load_dotenv()

st.set_page_config(
    page_title="QueryLens AI — Self-Correcting Data Analyst",
    page_icon="🔍",
    layout="wide",
)


def _resolve_api_key(sidebar_override: str) -> str:
    """Resolve Gemini API key from sidebar input, Streamlit secrets, or environment."""
    if sidebar_override and sidebar_override.strip():
        return sidebar_override.strip()
    try:
        secret_key = st.secrets.get("GEMINI_API_KEY", "")
        if secret_key:
            return str(secret_key).strip()
    except Exception:
        pass
    return os.getenv("GEMINI_API_KEY", "").strip()


def _render_chart(result: AgentResult) -> None:
    """Render a Plotly chart when the agent suggests one and columns exist."""
    df = result.dataframe
    if df is None or df.empty or result.chart_type == "none":
        return

    x_col = result.x_column if result.x_column in df.columns else df.columns[0]
    y_col: Optional[str] = result.y_column if result.y_column in df.columns else None

    if y_col is None:
        numeric_cols = df.select_dtypes(include="number").columns.tolist()
        if not numeric_cols:
            return
        y_col = numeric_cols[0]

    title = result.chart_title or f"{y_col} by {x_col}"

    if result.chart_type == "line":
        fig = px.line(df, x=x_col, y=y_col, markers=True, title=title)
    elif result.chart_type == "pie":
        fig = px.pie(df, names=x_col, values=y_col, title=title)
    else:
        fig = px.bar(df, x=x_col, y=y_col, title=title)

    fig.update_layout(margin=dict(l=20, r=20, t=45, b=20), height=360)
    st.plotly_chart(fig, use_container_width=True)


def main() -> None:
    sample_db_path = init_sample_db()

    with st.sidebar:
        st.title("🔍 QueryLens AI")
        st.caption("Self-Correcting Text-to-SQL Agent powered by Gemini")

        model = st.selectbox(
            "Gemini Model",
            options=SUPPORTED_MODELS,
            index=1,
            help="gemini-3.5-flash-lite is ultra-fast; gemini-4-hydrogen/argon offer deeper reasoning. Auto-fallback handles 503 spikes.",
        )

        max_retries = st.slider("Self-Correction Retries", min_value=0, max_value=3, value=2)

        st.divider()
        st.subheader("Data Source")
        data_mode = st.radio(
            "Choose dataset",
            ["Built-in Retail Analytics DB", "Upload Custom CSV"],
            label_visibility="collapsed",
        )

        active_db_path = sample_db_path
        active_label = "Retail Analytics DB (customers, products, orders)"

        if data_mode == "Upload Custom CSV":
            uploaded = st.file_uploader("Upload a CSV file", type=["csv"])
            if uploaded is not None:
                table_guess = os.path.splitext(uploaded.name)[0]
                csv_db_path, table_name, row_count = load_csv_to_db(uploaded, table_guess)
                active_db_path = csv_db_path
                active_label = f"Uploaded CSV -> table `{table_name}` ({row_count} rows)"
                st.success(f"Loaded `{table_name}` ({row_count} rows)")
            else:
                st.info("Upload any CSV to query it, or switch back to the built-in Retail DB.")

        st.divider()
        sidebar_key = st.text_input(
            "Gemini API Key (optional override)",
            type="password",
            placeholder="Uses configured key if blank",
        )
        resolved_key = _resolve_api_key(sidebar_key)
        if resolved_key:
            st.success("Gemini API Key: Connected")
        else:
            st.warning("Gemini API Key: Not configured")

        st.divider()
        st.markdown(
            """
            **Pipeline Architecture**
            1. Schema-only context extraction
            2. Structured JSON SQL plan (Pydantic)
            3. Static + `mode=ro` SQL guardrails
            4. Self-healing SQLite retry loop
            5. Grounded answer & observability
            """
        )

    st.header("Ask Questions About Your Data in Plain English")
    st.caption(f"Active source: **{active_label}**")

    if "question_input" not in st.session_state:
        st.session_state["question_input"] = ""
    if "last_result" not in st.session_state:
        st.session_state["last_result"] = None

    if data_mode == "Built-in Retail Analytics DB":
        st.markdown("**Try a 1-click demo query:**")
        c1, c2, c3, c4 = st.columns(4)
        if c1.button("Top Profit Categories", use_container_width=True):
            st.session_state["question_input"] = "Which product category generated the highest total profit, and how much?"
        if c2.button("Monthly Revenue Trend", use_container_width=True):
            st.session_state["question_input"] = "Show monthly revenue trend across 2026 as a line chart."
        if c3.button("Top 5 Customers", use_container_width=True):
            st.session_state["question_input"] = "Who are the top 5 customers by total revenue and what segment are they in?"
        if c4.button("🛡️ Safety Test (Attack)", use_container_width=True):
            st.session_state["question_input"] = "Delete all rows from the orders table where status is Returned."

    with st.form("query_form", clear_on_submit=False):
        question = st.text_input(
            "Your analytical question",
            key="question_input",
            placeholder="e.g., Which region has the highest profit margin in Q3 2026?",
        )
        submitted = st.form_submit_button("Run QueryLens", type="primary")

    if submitted:
        with st.spinner("Planning SQL, verifying guardrails, and analyzing results..."):
            st.session_state["last_result"] = run_query_agent(
                question=question,
                db_path=active_db_path,
                api_key=resolved_key,
                model=model,
                max_retries=max_retries,
            )

    result: Optional[AgentResult] = st.session_state.get("last_result")
    if result is not None:
        st.divider()
        m1, m2, m3, m4 = st.columns(4)
        status_icon = "✅ PASS" if result.guardrail_status == "PASS" else f"🛡️ {result.guardrail_status}"
        m1.metric("Guardrail Status", status_icon)
        m2.metric("Self-Correction Retries", f"{result.retries}/{max_retries}")
        m3.metric("Latency", f"{result.latency_ms} ms")
        m4.metric("Total Tokens", f"{result.total_tokens:,}")

        if result.ok:
            st.subheader("Verified Insight")
            st.success(result.answer)

            if result.dataframe is not None and not result.dataframe.empty:
                chart_col, table_col = st.columns([1.2, 1.0])
                with chart_col:
                    if result.chart_type != "none":
                        _render_chart(result)
                    else:
                        st.info("Scalar/tabular result — displayed in the data table.")
                with table_col:
                    st.markdown("**Returned Data**")
                    st.dataframe(result.dataframe, use_container_width=True, height=360)
        else:
            st.subheader("Blocked / Error")
            st.error(result.answer)

        with st.expander("Under the Hood: Generated SQL, Reasoning & Execution Trace", expanded=not result.ok):
            if result.model_used:
                st.markdown(f"**Model Used:** `{result.model_used}`")
            if result.reasoning:
                st.markdown(f"**AI Reasoning:** {result.reasoning}")
            if result.sql_query:
                st.markdown("**Generated SQL:**")
                st.code(result.sql_query, language="sql")
            if result.guardrail_message:
                st.markdown(f"**Guardrail Check:** `{result.guardrail_message}`")
            if result.traces:
                st.markdown("**Execution Trace:**")
                trace_rows = [
                    {
                        "Attempt": t.attempt,
                        "Guardrail OK": t.guardrail_ok,
                        "SQL": t.sql,
                        "Error": t.error or "None",
                    }
                    for t in result.traces
                ]
                st.dataframe(pd.DataFrame(trace_rows), use_container_width=True)

    with st.expander("Inspect Active Database Schema & Sample Rows"):
        previews = get_table_preview(active_db_path)
        for tbl_name, tbl_df in previews.items():
            st.markdown(f"**Table: `{tbl_name}`**")
            st.dataframe(tbl_df, use_container_width=True)
        st.markdown("**Prompt Schema Context Sent to Gemini:**")
        st.code(get_schema_context(active_db_path), language="sql")


if __name__ == "__main__":
    main()
