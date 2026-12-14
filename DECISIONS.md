# Decisions

Running log for the market research build. Latest first.

## 2026-12-13 - Memory, checkpointing, structured output, quota

- The hosted Responses stream now carries machine-readable progress: the graph
  appends `[[STATUS]]{json}` and `[[REPORT_DATA]]{json}` marker lines to
  assistant messages. The backend parses and strips them, forwarding structured
  `status` events (node, round, sub-questions) and the final `report_data` to
  the browser. This is the plan's "have the foreman emit short status messages"
  fallback, since Responses only streams text.
- `build_hosted_graph()` compiles the graph with `FoundryCheckpointSaver`
  (Foundry State Store); `langgraph.json` points at it. Local runs persist
  checkpoints under the agentserver state root.
- `FoundryMemoryStore` implements the MemoryStore interface with Foundry
  Memory (search via `AzureAIMemoryRetriever`, writes via
  `memory_stores.begin_update_memories`). Memory extraction only produced
  operations for conversation-shaped input (user + assistant turn), so writes
  send a user request plus an assistant acknowledgement for each fact.
- The project needed an `aoai` AzureOpenAI connection (auth changed to AAD with
  the account managed identity) and the memory store had to be recreated after
  that connection existed; before that, memory updates failed with a 401 from
  the chat deployment.
- Identities granted Cognitive Services OpenAI User + Foundry User on the
  account: the project identity, the account identity, the agent identity and
  the hosted runtime identity (`7a9a69de...`).
- The gpt-5-mini deployment was actually at capacity 10 (10K TPM / 10 RPM);
  `azd provision` did NOT apply capacity edits from `azure.yaml` to the
  existing deployment. Capacity was raised to 500 through ARM directly.
  Rate-limit errors surface as a wrapped `ValueError` (`ResponseError`), so
  OpenAI SDK retries do not apply.
- Extraction caps: 20k chars for web pages (50k for PDFs), fan-out concurrency
  1, model `max_retries=6`.
- A default-size hosted run (2 rounds, 4 sub-questions, 3 sources) now
  completes in ~503 s with 8 sections, 21 sources, 2 rounds and 20 follow-ups.
  The backend timeout default was raised from 600 s to 1200 s.
- Memory scope is per user: the backend passes `user/<hashed IP>` (the daily
  salted hash) in the request payload and the agent uses it for recall and
  writes. The scope charset only allows letters, digits, `_ - . % + @ /` - a
  colon is rejected by the service.
- Memory-sourced claims are now recalled during synthesis and injected as
  claims/sources flagged `from_memory`, so the report marks them with `†` and
  the re-verify footnote.

## 2026-12-12 - Hosted agent deployed

- azd 1.40.2 installed locally with the `azure.ai.agents` extension; authenticated
  as the owner. Azure CLI is not needed for this workflow.
- Foundry project: `market-research-project` in account `market-research`
  (resource group `rg-market-research`, UAE North). UAE North is in the hosted
  agents region list, and `gpt-5-mini` is available there, so no relocation.
- The project ARM ID is required for deploy/model reuse; the account ID plus
  `/projects/market-research-project` is the project ID. With it set
  (`AZURE_AI_PROJECT_ID`), `azd provision --preview` reports "Using existing
  Foundry project; nothing to provision".
- Hosted agent uses **code deploy** (`dependencyResolution: remote_build`) rather
  than a locally built Docker image: the platform detected `uv.lock`, installed
  uv, and used runtime `python_3_13`. The owner's "local Docker build" decision
  still applies to the backend/UI image, not this code-deploy path.
- Removed `agent/.python-version` (pinned 3.12) because the hosted runtime is
  3.13 and cannot download interpreters; `requires-python = ">=3.12"` stays.
- Entry point is `-m langchain_azure_ai.agents.hosting.run --protocol responses`
  with `agent/langgraph.json` exposing `build_graph`. The graph normalizes
  Responses input (idea/config JSON in `messages`) in the foreman.
- The `market_research_agent` package `__init__` uses lazy exports to avoid a
  circular import when the hosted runner imports `graph.py` directly.
- Model deployment `gpt-5-mini` (2025-08-07, GlobalStandard, capacity 10,
  UAE North) is declared in `azure.yaml` and provisioned.
- Remote run with the real model completed in ~286 s (4 sub-questions, 2 rounds
  of stubs); web search/page reading are still local stubs in the hosted agent.
- FoundryModel uses `AzureAIOpenAIApiChatModel` with `project_endpoint` from
  `FOUNDRY_PROJECT_ENDPOINT` and `DefaultAzureCredential`, and flattens
  Responses content blocks before JSON parsing.

## 2026-12-12 - Local scaffold

- Monorepo layout: `agent/`, `backend/`, `frontend/` in the working directory.
- Hub-and-spoke graph implemented exactly as planned: `foreman` is the only
  node with edges to `decompose`, `discover`, `extract`, `synthesize`; every
  specialist returns to `foreman`. No verifier agent.
- `discover` and `extract` fan out per item with LangGraph `Send`. The fan-out
  concurrency is capped with LangGraph's `max_concurrency` (3).
- `synthesize` runs as a single node over all sub-questions rather than a
  `Send` fan-out, because the plan only names `discover` and `extract` as
  fan-out nodes.
- The foreman is deterministic Python routing; the model is used only to rank
  follow-up questions. Round promotion, status derivation, PDF capping, and
  report assembly all live in the foreman.
- Per-run PDF cap (2) is enforced when the foreman selects the extraction
  batch; extra PDFs are marked extracted with a visible skip note.
- Local defaults use a deterministic fake model and stub web search/page
  reader so the graph runs without Azure. `MARKET_RESEARCH_MODEL=foundry`,
  `MARKET_RESEARCH_TOOLS=tavily`, and `MARKET_RESEARCH_WEB_SEARCH=foundry`
  switch to the real adapters.
- Tavily Extract is called directly over HTTP (up to 20 URLs per call,
  markdown output, basic depth with an advanced retry). Quota (432/433) and
  auth (401) errors abort the run; 429 honors `Retry-After` with bounded
  retries; `failed_results` are surfaced per URL.
- Cross-run memory is an in-process `InMemoryMemoryStore` locally. Claims
  older than 30 days are flagged stale on recall. `FoundryMemoryStore` is a
  placeholder until M3.
- Backend runs the graph in-process for `AGENT_MODE=local`. `foundry` mode
  posts to the hosted Responses endpoint with a `DefaultAzureCredential`
  token and parses streamed Responses events.
- Rate-limit counters are in-memory (sliding hour/day windows) locally.
  Cosmos DB implementation is deferred to M5.
- Concurrency cap is an in-process gate; per-run timeout uses
  `asyncio.timeout`; kill switch is an environment flag.
- Client IP is read from `X-Forwarded-For` only when
  `TRUST_FORWARDED_HEADERS` is enabled. IPs are SHA-256 hashed with a daily
  salt before storage or logging.
- The Responses request in foundry mode sends `store: true` (never `false`),
  because a graph with a checkpointer returns HTTP 400 for `store: false`.
- Deployment artifacts (`azure.yaml`, Dockerfiles, infra) are intentionally
  out of scope for the local scaffold; they belong to M4/M7.
