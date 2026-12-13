# Talent Market Scout: design and trade-offs

## Graph and state

I used LangGraph because a hiring request can pause, change scope and return to search. `ScoutState` keeps the request, answers, approved filters, posting IDs and analysis together. Groq chooses among approved Adzuna queries. Python validates the tool call and computes the numbers. A single Pydantic object produces both JSON and Markdown, so the two reports cannot disagree on pay.

## Pause / resume

“Engineer, Texas” needs a discipline and geographic scope. “Data Analyst, Bangalore” can skip clarification. Both users can edit the plan before any jobs request. LangGraph replays the interrupted node, so the previous node saves the questions or plan first. `Command(resume=...)` uses the same thread and `MemorySaver` checkpoint without repeating the model call.

## When is there enough evidence?

I stop broadening at `min(15, approved target)` unique matches. A keyword hit can be a recruiter mentioning the role. If the model rejects enough hits to drop below that minimum, the graph checks the remaining budget and tries approved titles, then a wider date window. It never changes location or broadens more than twice.

Confidence is separate from the search target. I count distinct supporting ads **per finding**. With 1–14 ads (Low), a single ad represents more than 7% of the evidence. At 15–39 (Medium) that influence falls from 6.7% to 2.6%. At 40+ (High) it is at most 2.5%. Incomplete batches, partial retrieval or inconsistent inputs cap confidence at Medium. These thresholds describe sample depth, not statistical certainty. In the [Bangalore run](samples/clear_request/brief.md), volume was Medium (25 ads), but Business Intelligence was Low (five mentions).

## What can go wrong?

Short descriptions hide skills. Missing IDs can merge similar openings at one employer. Disclosed pay may lack a period or currency, so I report disclosure across all relevant ads but compute annual percentiles only from comparable, non-predicted values. The outlook measures competing ads, not candidate supply.

Two `Send` workers share a token budget. If extraction fails, the brief flags the affected batch and keeps listing fields. If the final model changes a verified number, it gets one repair before Python renders the verified brief. With no evidence, a separate notice distinguishes an empty search from failed retrieval.

## Next improvements

`InMemoryStore` remembers a chosen currency across threads in one session, but a restart loses it. I would add authenticated persistent storage with expiration and calibrate the confidence thresholds against repeated searches across markets.