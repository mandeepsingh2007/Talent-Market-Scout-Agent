from typing import Callable, TypeVar

from langchain_core.exceptions import OutputParserException
from pydantic import BaseModel, ValidationError

from app.llm import ModelError, estimate_tokens, get_llm, invoke_groq
from app.prompts import load_prompt
from app.schemas.brief import MarketBrief

T = TypeVar("T", bound=BaseModel)


def schema_cost(schema: type[BaseModel]) -> int:
    return 80 + estimate_tokens(str(schema.model_json_schema()))


def invoke_structured(
    schema: type[T], system: str, human: str, *,
    output: int = 600, check: Callable[[T], None] | None = None,
) -> T:
    # include_raw wraps the model; binding max_tokens on that wrapper loses the limit.
    model = get_llm().model_copy(update={"max_tokens": output})
    for attempt in range(2):
        # Groq may reject nested function arguments; repair directly against the JSON schema.
        method = "function_calling" if schema is MarketBrief and not attempt else "json_schema"
        runner = model.with_structured_output(schema, method=method, include_raw=True)
        try:
            response = invoke_groq(runner, system, human, schema_cost(schema), output)
            if response.get("parsing_error"):
                raise response["parsing_error"]
            parsed = schema.model_validate(response.get("parsed"))
            if check:
                check(parsed)
            return parsed
        except (ValueError, OutputParserException, TypeError, KeyError) as exc:
            if attempt:
                raise ModelError(f"{schema.__name__} validation failed after one repair.") from None
            if isinstance(exc, ValidationError):
                issue = exc.errors()[0]
                reason = f"{issue['loc']}: {issue['msg']}"
            elif type(exc) is ValueError:
                reason = str(exc)[:140]
            else:
                reason = "Malformed or missing JSON fields"
            system += "\n" + load_prompt("repair.txt") + " " + reason