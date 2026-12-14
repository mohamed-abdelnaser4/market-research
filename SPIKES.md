# Spikes (M0)

Status: in progress. `azd` is installed and authenticated; the hosted agent is deployed
and invoked in UAE North. Remaining items stay open until confirmed.

| # | Item | Status |
| --- | --- | --- |
| 1 | `gpt-5-mini` availability and quota in the chosen region | confirmed for UAE North (Global Standard, capacity 10, deployed) |
| 2 | Hosted-agent compute rates, Foundry Memory and State Store pricing | open |
| 3 | Running and deploying the Microsoft LangGraph Toolbox sample | confirmed in adapted form: `AzureAIProjectToolbox` web search works from the hosted agent |
| 4 | `FoundryCheckpointSaver` behavior | wired and exercised in hosted runs; State Store writes succeed |
| 5 | Using Foundry Memory from a hosted LangGraph agent | write/recall verified via SDK; hosted identity permissions fixed; end-to-end recall in a hosted run still to confirm |
| 6 | Fields the Web Search result carries over MCP | confirmed: tool `web`, arg `search_query`; returns content blocks with a synthesized answer and inline markdown citations |
| 7 | Outbound web access from the hosted container | confirmed: toolbox MCP and Tavily both reachable |
| 8 | Deploying a `uv` project as a hosted agent | confirmed: remote build detects `uv.lock`, installs uv, uses runtime python_3_13 |
| 9 | Creating, stopping, and idling hosted-agent sessions | partial: `azd ai agent invoke` creates and assigns a session; explicit stop/idle policy open |
| 10 | Hosted agent using a GHCR image (fallback: Azure Container Registry) | open |
| 11 | Local Docker build reaching GHCR and referenced from `azure.yaml` | open |
| 12 | Invoking the hosted agent from the backend with a managed identity | backend client works with user credentials; Container App managed identity untested |
| 13 | Cosmos DB free tier: atomic increments and TTL for per-IP counters | open |
| 14 | Outbound access from the hosted container to Tavily | confirmed |
| 15 | How secrets reach the hosted agent | confirmed for Tavily: `azd env set TAVILY_API_KEY` + `${TAVILY_API_KEY}` in azure.yaml |
| 16 | Tavily Extract on PDF URLs (tables, limits, timeout, credits, quota errors) | open |
| 17 | Whether node-level progress can be streamed through the Responses stream | partial: status `AIMessage`s surface as streamed output text; native node events open |

Local findings already established by the scaffold:

- The LangGraph hub-and-spoke topology with `Send` fan-out, reducers, loop
  limits, and a checkpointer runs locally (agent tests cover routing,
  ceilings, PDF capping, contradiction heuristics, and loop termination).
- Tavily Extract request/response handling is implemented against the public
  API shape but has not been exercised with a real key.
- The backend streams SSE events from the graph and enforces the kill switch,
  per-IP limits, concurrency cap, and per-run timeout (backend tests).
