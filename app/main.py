import argparse
import json
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langgraph.types import Command

from app.graph import build_graph
from app.llm import ModelError
from app.state import ScoutState


def save_sample(state: ScoutState, folder: Path):
    result = state["result"]
    stem = "brief" if result.kind == "market_brief" else "run_notice"
    questions = [{"question": q, "answer": a} for q, a in state["clarifying_answers"].items()]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stem}.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    (folder / f"{stem}.md").write_text(state["result_markdown"], encoding="utf-8")
    (folder / "questions.json").write_text(json.dumps(questions, indent=2), encoding="utf-8")


def run_cli(request: str, thread_id: str | None = None, *, user_id="local", currency=None, output=None):
    load_dotenv()
    graph = build_graph()
    config = {"configurable": {"thread_id": thread_id or str(uuid.uuid4())}}
    state = graph.invoke({"user_request": request, "user_id": user_id,
                          "details": {"currency": currency}}, config)
    while state.get("__interrupt__"):
        pause = state["__interrupt__"][0].value
        if pause["type"] == "clarification":
            answer = {q: input(q + " ").strip() for q in pause["questions"]}
        else:
            print(json.dumps(pause, indent=2))
            raw = input('Approve with {"approved":true} or include the edited "search_plan": ')
            try:
                answer = json.loads(raw)
            except json.JSONDecodeError:
                print("Invalid JSON; search has not started.")
                continue
            if not isinstance(answer, dict):
                print("Enter a JSON object.")
                continue
        state = graph.invoke(Command(resume=answer), config)
    print(state["result_markdown"])
    print(state["result"].model_dump_json(indent=2))
    if output:
        save_sample(state, output)


def main():
    parser = argparse.ArgumentParser(description="Talent Market Scout Agent")
    parser.add_argument("request", nargs="?")
    parser.add_argument("--thread-id")
    parser.add_argument("--user-id", default="local")
    parser.add_argument("--currency", type=str.upper)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.currency and not (len(args.currency) == 3 and args.currency.isascii() and args.currency.isalpha()):
        parser.error("Use a three-letter currency, for example USD.")
    if not args.request:
        args.request = input("Talent market request: ").strip()
    try:
        run_cli(**vars(args))
    except ModelError as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
