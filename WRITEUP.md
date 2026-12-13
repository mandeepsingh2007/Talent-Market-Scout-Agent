# Talent Market Scout Agent

## Architecture

I used a LangGraph `StateGraph` because the agent needs to pause for a hiring manager and sometimes return to search. The typed `ScoutState` carries the request, answers, approved plan, postings, reviewed IDs, retry count and batch results. Keeping these together lets the graph widen a search without losing the approved scope or reviewing the same ad twice.

The model selects an approved Adzuna query through a LangChain tool. The graph checks the match count after deduplication and again after the model rejects unrelated roles. Below `min(15, approved target)`, it can try another title and then a wider date range, subject to the request budget.

The model reads ads in parallel batches. Python merges the evidence and computes confidence per finding: 1–14 supporting ads is Low, 15–39 Medium, and 40+ High only with consistent evidence. I chose 15 and 40 because one ad accounts for 6.7% and 2.5% of the evidence respectively. One validated Pydantic brief supplies both JSON and Markdown.

## Human-in-the-loop

For “Engineer, Texas,” the agent paused to ask about discipline and location. The [demo answers](samples/ambiguous_request/questions.json) narrowed the search to software engineering in Austin. “Data Analyst, Bangalore” skipped clarification. Both paths paused for the user to edit or approve the plan before any Adzuna call.

`MemorySaver` checkpoints the run. The UI sends `Command(resume=...)` on the same thread. Since LangGraph restarts the interrupted node, I generate and save the questions or plan in the preceding node so resuming doesn't repeat the model call.

## Failure modes

The [Austin brief](samples/ambiguous_request/brief.md) ranked “Search Ai Platform” as a top skill. All four mentions came from Elastic. Counting distinct ads still lets one employer's product language look like a market-wide requirement.

In [Bangalore](samples/clear_request/brief.md), two of 25 ads disclosed pay, but neither supported an annual comparison. The brief reports 8% disclosure and leaves the salary band unavailable. The hiring outlook can also overstate difficulty because ads measure employer demand, not candidate supply.

## What’s next

I'd show how many employers mention each skill and flag terms that appear at only one company. I'd also compare outlook predictions with actual time-to-hire data and add persistent checkpoints so a server restart doesn't lose a paused review.