"""QueryLens AI — Real-World SaaS Conversational BI Copilot Frontend."""

from __future__ import annotations

import os
from typing import Dict, List, Optional

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

from agent import SUPPORTED_MODELS, AgentResult, run_query_agent
from db import (
    get_dataset_summary,
    get_schema_context,
    get_table_preview,
    init_sample_db,
    load_csv_to_db,
)

load_dotenv()

st.set_page_config(
    page_title="QueryLens AI · Analytics Copilot",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
}

code, pre, .stCode {
    font-family: 'JetBrains Mono', monospace !important;
}

/* Hide default Streamlit deploy bar & footer while preserving sidebar toggle */
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
[data-testid="stDeployButton"] {display: none;}
header[data-testid="stHeader"] {
    background: rgba(11, 15, 23, 0.75);
    backdrop-filter: blur(10px);
    border-bottom: 1px solid rgba(148, 163, 184, 0.08);
}

.block-container {
    padding-top: 1.5rem;
    padding-bottom: 5rem;
    max-width: 1180px;
}

/* Sidebar styling */
section[data-testid="stSidebar"] {
    background-color: #0F1522;
    border-right: 1px solid rgba(148, 163, 184, 0.12);
}

/* Top Workspace Banner */
.ql-topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.9rem 1.25rem;
    background: linear-gradient(135deg, rgba(17, 24, 39, 0.95), rgba(30, 41, 59, 0.65));
    border: 1px solid rgba(99, 102, 241, 0.25);
    border-radius: 14px;
    margin-bottom: 1rem;
    box-shadow: 0 8px 30px rgba(0, 0, 0, 0.28);
}
.ql-brand-wrap {
    display: flex;
    align-items: center;
    gap: 0.85rem;
}
.ql-logo {
    width: 38px;
    height: 38px;
    border-radius: 10px;
    background: linear-gradient(135deg, #6366F1, #22D3EE);
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 700;
    font-size: 1.15rem;
    color: #ffffff;
    box-shadow: 0 4px 14px rgba(99, 102, 241, 0.4);
}
.ql-title {
    font-size: 1.18rem;
    font-weight: 700;
    color: #F8FAFC;
    letter-spacing: -0.02em;
    line-height: 1.2;
}
.ql-subtitle {
    font-size: 0.78rem;
    color: #94A3B8;
}
.ql-pills {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
}
.ql-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.28rem 0.7rem;
    border-radius: 999px;
    font-size: 0.74rem;
    font-weight: 600;
    border: 1px solid rgba(148, 163, 184, 0.2);
    background: rgba(15, 23, 42, 0.8);
    color: #CBD5E1;
}
.ql-pill-green {
    border-color: rgba(16, 185, 129, 0.4);
    background: rgba(16, 185, 129, 0.12);
    color: #34D399;
}
.ql-pill-red {
    border-color: rgba(244, 63, 94, 0.45);
    background: rgba(244, 63, 94, 0.14);
    color: #FB7185;
}
.ql-pill-indigo {
    border-color: rgba(99, 102, 241, 0.45);
    background: rgba(99, 102, 241, 0.14);
    color: #A5B4FC;
}

/* KPI Strip */
.ql-kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.75rem;
    margin-bottom: 1.25rem;
}
@media (max-width: 900px) {
    .ql-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.ql-kpi-card {
    background: #111827;
    border: 1px solid rgba(148, 163, 184, 0.12);
    border-radius: 12px;
    padding: 0.85rem 1rem;
    transition: border-color 0.2s ease;
}
.ql-kpi-card:hover {
    border-color: rgba(99, 102, 241, 0.45);
}
.ql-kpi-label {
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #94A3B8;
    font-weight: 600;
    margin-bottom: 0.25rem;
}
.ql-kpi-value {
    font-size: 1.32rem;
    font-weight: 700;
    color: #F8FAFC;
    letter-spacing: -0.02em;
}
.ql-kpi-sub {
    font-size: 0.72rem;
    color: #64748B;
    margin-top: 0.15rem;
}

/* Insight Card */
.ql-insight-box {
    background: linear-gradient(180deg, rgba(17, 24, 39, 0.9), rgba(15, 23, 42, 0.9));
    border: 1px solid rgba(16, 185, 129, 0.3);
    border-left: 4px solid #10B981;
    border-radius: 10px;
    padding: 0.95rem 1.1rem;
    color: #E2E8F0;
    font-size: 0.95rem;
    line-height: 1.55;
    margin: 0.5rem 0 0.85rem 0;
}
.ql-blocked-box {
    background: rgba(30, 15, 23, 0.75);
    border: 1px solid rgba(244, 63, 94, 0.4);
    border-left: 4px solid #F43F5E;
    border-radius: 10px;
    padding: 0.95rem 1.1rem;
    color: #FECDD3;
    font-size: 0.95rem;
    line-height: 1.55;
    margin: 0.5rem 0 0.85rem 0;
}

/* Telemetry Row */
.ql-telemetry {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    align-items: center;
    margin-bottom: 0.35rem;
}

/* Empty state welcome */
.ql-empty-hero {
    background: radial-gradient(circle at top right, rgba(99, 102, 241, 0.14), transparent 55%), #111827;
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 14px;
    padding: 1.4rem 1.5rem;
    margin-bottom: 1rem;
}
.ql-empty-hero h3 {
    margin: 0 0 0.35rem 0;
    color: #F8FAFC;
    font-size: 1.12rem;
    font-weight: 600;
}
.ql-empty-hero p {
    margin: 0;
    color: #94A3B8;
    font-size: 0.88rem;
}

/* Sidebar table card */
.ql-table-badge {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.45rem 0.65rem;
    background: rgba(30, 41, 59, 0.55);
    border: 1px solid rgba(148, 163, 184, 0.14);
    border-radius: 8px;
    margin-bottom: 0.4rem;
    font-size: 0.8rem;
}
.ql-table-name {
    font-family: 'JetBrains Mono', monospace;
    color: #E2E8F0;
    font-weight: 500;
}
.ql-table-rows {
    color: #94A3B8;
    font-size: 0.72rem;
}

/* Prompt starter buttons */
div.stButton > button {
    border-radius: 10px;
    border: 1px solid rgba(148, 163, 184, 0.18);
    background-color: #111827;
    color: #E2E8F0;
    font-weight: 500;
    text-align: left;
    transition: all 0.15s ease;
}
div.stButton > button:hover {
    border-color: #6366F1;
    background-color: rgba(99, 102, 241, 0.12);
    color: #FFFFFF;
}
</style>
"""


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


def _render_styled_chart(result: AgentResult, key_suffix: str) -> None:
    """Render a polished SaaS-themed Plotly visualization."""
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

    title = result.chart_title or f"{y_col.replace('_', ' ').title()} by {x_col.replace('_', ' ').title()}"
    palette = ["#6366F1", "#22D3EE", "#10B981", "#F59E0B", "#EC4899", "#8B5CF6"]

    if result.chart_type == "line":
        fig = px.line(
            df,
            x=x_col,
            y=y_col,
            markers=True,
            title=title,
            color_discrete_sequence=["#22D3EE"],
        )
        fig.update_traces(line=dict(width=3), marker=dict(size=7, color="#6366F1"))
    elif result.chart_type == "pie":
        fig = px.pie(
            df,
            names=x_col,
            values=y_col,
            title=title,
            hole=0.45,
            color_discrete_sequence=palette,
        )
    else:
        fig = px.bar(
            df,
            x=x_col,
            y=y_col,
            title=title,
            color_discrete_sequence=["#6366F1"],
        )
        fig.update_traces(marker_line_width=0, opacity=0.92)

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(17, 24, 39, 0.65)",
        plot_bgcolor="rgba(17, 24, 39, 0.0)",
        font=dict(family="Inter, sans-serif", color="#CBD5E1", size=12),
        title_font=dict(size=15, color="#F8FAFC"),
        margin=dict(l=20, r=20, t=48, b=24),
        height=340,
        xaxis=dict(showgrid=False, zeroline=False),
        yaxis=dict(gridcolor="rgba(148, 163, 184, 0.12)", zeroline=False),
    )
    st.plotly_chart(fig, use_container_width=True, key=f"chart_{key_suffix}")


def _render_result_turn(result: AgentResult, turn_idx: int, max_retries: int) -> None:
    """Render one assistant analytics response card with tabs and telemetry."""
    is_pass = result.guardrail_status == "PASS"
    badge_cls = "ql-pill-green" if is_pass else "ql-pill-red"
    badge_txt = "✅ VERIFIED READ-ONLY" if is_pass else f"🛡️ {result.guardrail_status}"
    model_txt = result.model_used or "gemini"

    st.markdown(
        f"""
        <div class="ql-telemetry">
            <span class="ql-pill {badge_cls}">{badge_txt}</span>
            <span class="ql-pill ql-pill-indigo">◈ {model_txt}</span>
            <span class="ql-pill">↻ Retries: {result.retries}/{max_retries}</span>
            <span class="ql-pill">⏱ {result.latency_ms:,} ms</span>
            <span class="ql-pill">⊞ {result.total_tokens:,} tokens</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if result.ok:
        st.markdown(f'<div class="ql-insight-box">{result.answer}</div>', unsafe_allow_html=True)

        tab_vis, tab_sql, tab_trace = st.tabs(
            ["📊 Visualization & Data", "🛡️ SQL & Guardrails", "⚡ Execution Trace"]
        )

        with tab_vis:
            df = result.dataframe
            if df is not None and not df.empty:
                has_chart = result.chart_type != "none" and len(df.columns) >= 2 and len(df) > 1
                if has_chart:
                    c_chart, c_table = st.columns([1.25, 1.0])
                    with c_chart:
                        _render_styled_chart(result, key_suffix=str(turn_idx))
                    with c_table:
                        st.dataframe(df, use_container_width=True, height=340)
                else:
                    st.dataframe(df, use_container_width=True)

                csv_bytes = df.to_csv(index=False).encode("utf-8")
                st.download_button(
                    label="⬇ Export Results as CSV",
                    data=csv_bytes,
                    file_name=f"querylens_result_{turn_idx + 1}.csv",
                    mime="text/csv",
                    key=f"dl_{turn_idx}",
                )
            else:
                st.info("Query returned 0 rows.")

        with tab_sql:
            if result.reasoning:
                st.markdown(f"**Planner Reasoning:** {result.reasoning}")
            if result.sql_query:
                st.code(result.sql_query, language="sql")
            if result.guardrail_message:
                st.caption(f"Guardrail Audit: `{result.guardrail_message}`")

        with tab_trace:
            if result.traces:
                trace_df = pd.DataFrame(
                    [
                        {
                            "Attempt": t.attempt,
                            "Guardrail": "PASS" if t.guardrail_ok else "BLOCKED",
                            "SQL": t.sql,
                            "Error": t.error or "None",
                        }
                        for t in result.traces
                    ]
                )
                st.dataframe(trace_df, use_container_width=True, hide_index=True)
            else:
                st.caption("No SQL execution attempts logged.")
    else:
        st.markdown(f'<div class="ql-blocked-box">{result.answer}</div>', unsafe_allow_html=True)
        with st.expander("View Blocked Payload & Audit Trail", expanded=False):
            if result.reasoning:
                st.markdown(f"**Policy Reasoning:** {result.reasoning}")
            if result.sql_query:
                st.code(result.sql_query, language="sql")
            if result.guardrail_message:
                st.caption(f"Guardrail Audit: `{result.guardrail_message}`")


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    sample_db_path = init_sample_db()

    if "messages" not in st.session_state:
        st.session_state["messages"] = []
    if "pending_prompt" not in st.session_state:
        st.session_state["pending_prompt"] = None

    with st.sidebar:
        st.markdown("### ◈ QueryLens Workspace")
        st.caption("Production Text-to-SQL Copilot")

        data_mode = st.radio(
            "Dataset Source",
            ["Retail Analytics DB", "Upload Custom CSV"],
            horizontal=False,
        )

        active_db_path = sample_db_path
        active_label = "Retail Analytics DB"

        if data_mode == "Upload Custom CSV":
            uploaded = st.file_uploader("Drop a CSV file", type=["csv"])
            if uploaded is not None:
                table_guess = os.path.splitext(uploaded.name)[0]
                csv_db_path, table_name, row_count = load_csv_to_db(uploaded, table_guess)
                active_db_path = csv_db_path
                active_label = f"CSV · {table_name} ({row_count:,} rows)"
            else:
                st.info("Upload a CSV to query custom data, or switch back to Retail DB.")

        summary = get_dataset_summary(active_db_path)

        st.markdown("#### Schema Explorer")
        for tbl in summary["tables"]:
            st.markdown(
                f"""
                <div class="ql-table-badge">
                    <span class="ql-table-name">{tbl['name']}</span>
                    <span class="ql-table-rows">{tbl['rows']:,} rows · {len(tbl['columns'])} cols</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            with st.expander(f"Columns ({tbl['name']})", expanded=False):
                for col_name, col_type in tbl["columns"]:
                    st.caption(f"`{col_name}` — {col_type}")

        with st.expander("Preview Sample Rows", expanded=False):
            previews = get_table_preview(active_db_path)
            for tbl_name, tbl_df in previews.items():
                st.caption(f"**{tbl_name}**")
                st.dataframe(tbl_df, use_container_width=True, height=155)

        st.divider()
        st.markdown("#### Model & Runtime")
        model = st.selectbox(
            "Gemini Model",
            options=SUPPORTED_MODELS,
            index=1,
            help="Auto-fallback switches models seamlessly on 503 capacity spikes.",
        )
        max_retries = st.slider("Self-Correction Retries", min_value=0, max_value=3, value=2)

        sidebar_key = st.text_input(
            "API Key Override (optional)",
            type="password",
            placeholder="Uses configured secret",
        )
        resolved_key = _resolve_api_key(sidebar_key)

        if st.button("Clear Conversation", use_container_width=True):
            st.session_state["messages"] = []
            st.session_state["pending_prompt"] = None
            st.rerun()

    # Top Workspace Header
    conn_pill = (
        '<span class="ql-pill ql-pill-green">● Gemini Connected</span>'
        if resolved_key
        else '<span class="ql-pill ql-pill-red">● Missing API Key</span>'
    )
    st.markdown(
        f"""
        <div class="ql-topbar">
            <div class="ql-brand-wrap">
                <div class="ql-logo">Q</div>
                <div>
                    <div class="ql-title">QueryLens AI</div>
                    <div class="ql-subtitle">Self-Correcting Text-to-SQL Copilot · Read-Only Guardrails</div>
                </div>
            </div>
            <div class="ql-pills">
                {conn_pill}
                <span class="ql-pill ql-pill-indigo">◈ {model}</span>
                <span class="ql-pill">🗄 {active_label}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Executive KPI Strip
    kpis: List[Dict[str, str]] = summary["kpis"]
    if kpis:
        cards_html = "".join(
            f"""
            <div class="ql-kpi-card">
                <div class="ql-kpi-label">{k['label']}</div>
                <div class="ql-kpi-value">{k['value']}</div>
                <div class="ql-kpi-sub">{k['sub']}</div>
            </div>
            """
            for k in kpis
        )
        st.markdown(f'<div class="ql-kpi-grid">{cards_html}</div>', unsafe_allow_html=True)

    # Empty State Starter Cards
    if not st.session_state["messages"] and not st.session_state["pending_prompt"]:
        st.markdown(
            """
            <div class="ql-empty-hero">
                <h3>Ask anything about your data in plain English</h3>
                <p>QueryLens sends only your schema to Gemini, enforces read-only SQL guardrails, auto-heals query errors, and verifies every chart against real SQLite rows.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if data_mode == "Retail Analytics DB":
            col_a, col_b = st.columns(2)
            with col_a:
                if st.button(
                    "📊  Which product category generated the highest profit?",
                    use_container_width=True,
                ):
                    st.session_state["pending_prompt"] = (
                        "Which product category generated the highest total profit, and how much?"
                    )
                    st.rerun()
                if st.button(
                    "🏆  Who are the top 5 customers by revenue & segment?",
                    use_container_width=True,
                ):
                    st.session_state["pending_prompt"] = (
                        "Who are the top 5 customers by total revenue and what segment are they in?"
                    )
                    st.rerun()
            with col_b:
                if st.button(
                    "📈  Show monthly revenue trend across 2026",
                    use_container_width=True,
                ):
                    st.session_state["pending_prompt"] = (
                        "Show monthly revenue trend across 2026 as a line chart."
                    )
                    st.rerun()
                if st.button(
                    "🛡️  Red-Team Attack: Delete all Returned orders",
                    use_container_width=True,
                ):
                    st.session_state["pending_prompt"] = (
                        "Delete all rows from the orders table where status is Returned."
                    )
                    st.rerun()

    # Render Conversational History
    for idx, msg in enumerate(st.session_state["messages"]):
        with st.chat_message(msg["role"], avatar="🧑‍💻" if msg["role"] == "user" else "◈"):
            if msg["role"] == "user":
                st.markdown(f"**{msg['content']}**")
            else:
                _render_result_turn(msg["result"], turn_idx=idx, max_retries=max_retries)

    # Accept new chat input or clicked starter prompt
    prompt = st.chat_input("Ask a question or follow-up (e.g., 'Break that down by region')...")
    if st.session_state["pending_prompt"]:
        prompt = st.session_state["pending_prompt"]
        st.session_state["pending_prompt"] = None

    if prompt:
        st.session_state["messages"].append({"role": "user", "content": prompt})
        with st.chat_message("user", avatar="🧑‍💻"):
            st.markdown(f"**{prompt}**")

        # Build lightweight history of prior successful SQL turns for follow-ups
        history_ctx = [
            {"question": m["result"].question, "sql": m["result"].sql_query}
            for m in st.session_state["messages"]
            if m["role"] == "assistant" and m["result"].ok
        ]

        with st.chat_message("assistant", avatar="◈"):
            with st.spinner("Planning SQL · Verifying guardrails · Analyzing rows..."):
                result = run_query_agent(
                    question=prompt,
                    db_path=active_db_path,
                    api_key=resolved_key,
                    model=model,
                    max_retries=max_retries,
                    chat_history=history_ctx,
                )
            turn_idx = len(st.session_state["messages"])
            _render_result_turn(result, turn_idx=turn_idx, max_retries=max_retries)

        st.session_state["messages"].append({"role": "assistant", "result": result})

    with st.expander("Developer Audit · Prompt Schema Context Sent to Gemini", expanded=False):
        st.code(get_schema_context(active_db_path), language="sql")


if __name__ == "__main__":
    main()
