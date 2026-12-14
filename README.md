# Market Brief

Market Brief is a multi-agent market-research tool for startup and product ideas. You describe an
idea, the agent decomposes it into research questions, searches the web, reads the sources it
finds, and returns an editorial research brief with numbered citations, flagged disagreements
between sources, and a dated source list. The report can be saved as a PDF.

The runtime is a LangGraph graph hosted as a Microsoft Foundry hosted agent, exposed over the
Responses protocol. A small FastAPI backend relays the run to the browser as server-sent events,
and a React frontend renders the start, running, and report screens.

## Architecture

```mermaid
flowchart TD
    UI["React UI (browser)"] -->|"POST /api/research (SSE)"| API["FastAPI backend"]
    API -->|"Responses API"| HOST["Foundry hosted agent"]
    HOST --> GRAPH["LangGraph research graph"]
    GRAPH --> FOREMAN["Foreman (deterministic routing)"]
    FOREMAN --> DECOMPOSE["Decompose"]
    FOREMAN --> DISCOVER["Discover"]
    FOREMAN --> EXTRACT["Extract"]
    FOREMAN --> SYNTHESIZE["Synthesize"]
    DECOMPOSE --> FOREMAN
    DISCOVER --> FOREMAN
    EXTRACT --> FOREMAN
    SYNTHESIZE --> FOREMAN
    DISCOVER -.->|"web search"| TOOLBOX["Foundry Toolbox"]
    EXTRACT -.->|"page text"| TAVILY["Tavily Extract"]
    GRAPH -.-> MODEL["gpt-5-mini"]
    GRAPH -.-> MEMORY[("Foundry Memory")]
    GRAPH -.-> CHECKPOINTS[("Foundry State Store")]
    API -.-> COSMOS[("Cosmos DB rate limits")]
```

The foreman is the only node with edges to the specialists, and every specialist returns to it.
`Discover` and `Extract` fan out per item with LangGraph `Send`, capped for model throughput.
If synthesis raises follow-up questions and the round limit is not reached, the foreman sends
them back through discovery and extraction.

Locally the same graph runs in-process with a deterministic stub model and stub tools, so the
whole flow works without Azure.

## Repository layout

- `agent/` - LangGraph research agent (uv project, src layout)
- `backend/` - FastAPI API and SSE relay (uv project)
- `frontend/` - React + TypeScript + Vite UI
- `azure.yaml` - hosted-agent and Foundry project configuration for `azd`
- `DECISIONS.md`, `SPIKES.md` - build decisions and open technical questions

## Running locally

Prerequisites: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 20+.

```bash
# agent CLI (stub model and tools by default)
uv run --directory agent python -m market_research_agent "AI sales agent for language schools"

# backend
uv run --directory backend uvicorn app.main:app --reload --port 8000

# frontend (proxies /api to localhost:8000)
npm install --prefix frontend
npm run dev --prefix frontend
```

To serve the built UI from the backend:

```bash
npm run build --prefix frontend
STATIC_DIR=../frontend/dist uv run --directory backend uvicorn app.main:app --port 8000
```

To use the deployed agent instead of the local stubs:

```bash
AGENT_MODE=foundry \
FOUNDRY_PROJECT_ENDPOINT=https://<account>.services.ai.azure.com/api/projects/<project> \
FOUNDRY_AGENT_NAME=market-research \
STATIC_DIR=../frontend/dist \
uv run --directory backend uvicorn app.main:app --port 8000
```

## Tests and checks

```bash
uv run --directory agent pytest -q
uv run --directory agent ruff check .

uv run --directory backend pytest -q
uv run --directory backend ruff check .

npm run build --prefix frontend
```

## Environment variables

| Variable | Where | Default | Purpose |
| --- | --- | --- | --- |
| `MARKET_RESEARCH_MODEL` | agent | `fake` | `fake` or `foundry` (gpt-5-mini via Foundry) |
| `MARKET_RESEARCH_TOOLS` | agent | stub | Set to `tavily` to use Tavily Extract |
| `MARKET_RESEARCH_WEB_SEARCH` | agent | stub | Set to `foundry` for the Foundry Toolbox |
| `MARKET_RESEARCH_MEMORY` | agent | in-process | Set to `foundry` to use Foundry Memory |
| `TAVILY_API_KEY` | agent | - | Required with `MARKET_RESEARCH_TOOLS=tavily` |
| `AZURE_AI_MODEL_DEPLOYMENT_NAME` | agent | `gpt-5-mini` | Foundry model deployment |
| `MEMORY_STORE_NAME` | agent | `market-research-memory` | Foundry Memory store |
| `MEMORY_STORE_CHAT_MODEL_DEPLOYMENT_NAME` | agent | `gpt-5-mini` | Memory extraction model |
| `MEMORY_STORE_EMBEDDING_MODEL_DEPLOYMENT_NAME` | agent | `text-embedding-3-small` | Memory embedding model |
| `KILL_SWITCH` | backend | off | Disables new runs immediately |
| `MAX_CONCURRENT_RUNS` | backend | `2` | Concurrent run cap |
| `RUN_TIMEOUT_SECONDS` | backend | `1200` | Per-run timeout |
| `PER_IP_PER_HOUR` / `PER_IP_PER_DAY` | backend | `2` / `5` | Per-IP limits |
| `TRUST_FORWARDED_HEADERS` | backend | off | Trust `X-Forwarded-For` behind a proxy |
| `IP_HASH_SALT` | backend | dev value | Salt for hashed IP storage (rotated daily) |
| `RATE_LIMIT_BACKEND` | backend | `memory` | `memory` or `cosmos` |
| `COSMOS_ENDPOINT` | backend | - | Cosmos DB endpoint for rate limits |
| `AGENT_MODE` | backend | `local` | `local` or `foundry` |
| `FOUNDRY_PROJECT_ENDPOINT` / `FOUNDRY_AGENT_NAME` | backend | - | Hosted agent target |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | backend | - | Enables Azure Monitor telemetry |
| `STATIC_DIR` | backend | - | Built UI directory to serve |

Never commit secrets. The hosted agent authenticates with managed identity; the Tavily key is
injected by the platform from the azd environment.

## Deployment

Deployment uses the Azure Developer CLI with the Foundry agents extension:

```bash
azd ext install azure.ai.agents
azd auth login
azd provision   # Foundry project, gpt-5-mini and embedding deployments
azd deploy      # build and deploy the hosted agent
```

`azure.yaml` declares the hosted agent (Responses protocol, code deploy) and the model
deployments. The agent is invoked through the project's Responses endpoint; the backend
authenticates with `DefaultAzureCredential`.
