from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.memory.store import get_store
from app.nodes.analyse import analyse_batch, dispatch_batches, merge_analysis, review_relevance
from app.nodes.brief import write_brief
from app.nodes.clarify import assess_clarity, clarify_interrupt
from app.nodes.fetch import broaden_search, fetch_postings
from app.nodes.intake import intake_request
from app.nodes.notice import build_run_notice, route_after_dedupe_label
from app.nodes.persist import persist_prefs
from app.nodes.plan import plan_interrupt, plan_search
from app.state import ScoutState


def route_after_intake(state: ScoutState) -> str:
    return "plan_search" if state["is_clear"] else "clarify_interrupt"


def build_graph():
    graph = StateGraph(ScoutState)
    for node in (intake_request, assess_clarity, clarify_interrupt, plan_search,
                 plan_interrupt, fetch_postings, broaden_search, build_run_notice,
                 analyse_batch, review_relevance, merge_analysis, write_brief, persist_prefs):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "intake_request")
    graph.add_edge("intake_request", "assess_clarity")
    graph.add_conditional_edges("assess_clarity", route_after_intake, ["plan_search", "clarify_interrupt"])
    graph.add_edge("clarify_interrupt", "plan_search")
    graph.add_edge("plan_search", "plan_interrupt")
    graph.add_edge("plan_interrupt", "fetch_postings")
    graph.add_conditional_edges("fetch_postings", route_after_dedupe_label, {
        "broaden": "broaden_search", "analyse": "start_analyse",
        "fetch_failed": "build_run_notice", "insufficient": "build_run_notice",
    })
    graph.add_edge("broaden_search", "fetch_postings")
    graph.add_node("start_analyse", lambda state: {})
    graph.add_conditional_edges("start_analyse", dispatch_batches, ["analyse_batch", "merge_analysis"])
    graph.add_edge("analyse_batch", "review_relevance")
    graph.add_conditional_edges("review_relevance", route_after_dedupe_label, {
        "broaden": "broaden_search", "analyse": "merge_analysis",
        "fetch_failed": "build_run_notice", "insufficient": "build_run_notice",
    })
    graph.add_edge("merge_analysis", "write_brief")
    graph.add_edge("build_run_notice", END)
    graph.add_edge("write_brief", "persist_prefs")
    graph.add_edge("persist_prefs", END)
    return graph.compile(checkpointer=MemorySaver(), store=get_store()).with_config(max_concurrency=2)