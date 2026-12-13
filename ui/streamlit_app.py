import json
import re
import sys
import uuid
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from langgraph.types import Command

root = str(Path(__file__).resolve().parents[1])
if root not in sys.path:
    sys.path.insert(0, root)
from app.graph import build_graph
from app.llm import ModelError
from app.memory.store import saved_currency

load_dotenv()
st.set_page_config(page_title="Talent Market Scout")
st.title("Talent Market Scout")
session = st.session_state
if "graph" not in session:
    session.graph = build_graph()
    session.user_id = str(uuid.uuid4())
    session.state = {}


def advance(value):
    config = {"configurable": {"thread_id": session.thread_id}}
    try:
        with st.spinner("Running scout… Groq quota may require a short wait."):
            session.state = session.graph.invoke(value, config)
    except ModelError as exc:
        session.state = {}
        st.error(str(exc))
        st.stop()
    st.rerun()


state = session.state
if state.get("__interrupt__"):
    pause = state["__interrupt__"][0].value
    if pause["type"] == "clarification":
        st.subheader("Clarify the request")
        with st.form("questions-" + session.thread_id):
            answers = {q: st.text_input(q, key=f"{session.thread_id}-{i}") for i, q in enumerate(pause["questions"])}
            if st.form_submit_button("Submit answers"):
                advance(Command(resume=answers))
    else:
        st.subheader("Review the search plan")
        st.caption("Main title first, then alternate titles, then a wider date window. Location stays fixed.")
        if pause.get("error"):
            st.error(pause["error"])
        with st.form("approve-" + session.thread_id):
            edited = st.text_area("Edit plan JSON", value=json.dumps(pause["search_plan"], indent=2), height=360)
            if st.form_submit_button("Approve and search", type="primary"):
                try:
                    plan = json.loads(edited)
                except json.JSONDecodeError:
                    st.error("Invalid JSON. Correct the plan before approving.")
                else:
                    advance(Command(resume={"approved": True, "search_plan": plan}))
    if st.button("Cancel run"):
        session.state = {}
        st.rerun()
else:
    default = saved_currency(session.graph.store, session.user_id) or ""
    with st.form("request", clear_on_submit=True):
        request = st.text_input("Role and location", placeholder="Data Analyst, Bangalore")
        currency = st.text_input("Preferred currency (optional, no conversion)", value=default, max_chars=3)
        if st.form_submit_button("Run scout", type="primary"):
            currency = currency.strip().upper()
            if not request.strip() or (currency and not re.fullmatch("[A-Z]{3}", currency)):
                st.error("Enter a request and either a three-letter currency or leave it blank.")
            else:
                session.thread_id = str(uuid.uuid4())
                advance({"user_request": request.strip(), "user_id": session.user_id,
                         "details": {"currency": currency if currency and currency != default else None}})
    if "result" in state:
        result = state["result"]
        stem = "brief" if result.kind == "market_brief" else "run_notice"
        if stem == "run_notice":
            st.warning("Search ended without a market brief.")
        st.markdown(state["result_markdown"])
        st.download_button("Download JSON", result.model_dump_json(indent=2), stem + ".json", "application/json")
        st.download_button("Download Markdown", state["result_markdown"], stem + ".md", "text/markdown")
