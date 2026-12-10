# Content Radar

## **1. Project introduction**

Content Radar helps people turn timely, verifiable research into useful social content. A user creates a brand profile, researches topics relevant to that brand, reviews source-backed content opportunities, and then edits or repurposes drafts for platforms connected through Buffer.

It is for founders, creators, and small marketing teams who want a clearer path from research to a post they can review and schedule.

Reddit was planned as a research source, but its integration is paused because of Reddit's access and API restrictions. Reddit content is not currently collected by this project.

## **2. Video demonstration**

A 1-2 minute screen recording showing the product working will be added here:

[Add the demo recording link here](<PASTE-VIDEO-URL-HERE>)

## **3. Screenshots**

The gallery shows the current application, from account setup and brand context through research, evidence review, drafting, and Buffer publishing.

### Account and workspace

Sign in to return to a workspace, or create an account to start configuring a brand and researching content.

![Login screen for returning Content Radar users](<docs/screenshots/Screenshot 2026-12-04 130002.png>)

![Registration screen for creating a Content Radar account](<docs/screenshots/Screenshot 2026-12-04 130040.png>)

The workspace overview brings recent research, audience themes, opportunities, and source counts together.

![Current workspace overview with recent research, audience themes, and top opportunities](<docs/screenshots/Screenshot 2026-12-10 134708.png>)

### Brand profile and research

The brand profile captures the context used to tailor research and content, including the business, audience, and writing guidance.

![Current brand profile setup screen](<docs/screenshots/Screenshot 2026-12-10 135651.png>)

Research runs show the active stage, search queries, collected sources, opportunities, and provider limitations as results arrive.

![Current research page showing run progress and collected evidence](<docs/screenshots/Screenshot 2026-12-10 134721.png>)

Opportunities compare audience conversations with the brand content reviewed and expose their evidence and limitations.

![Current opportunity detail with coverage, supporting evidence, and actions](<docs/screenshots/Screenshot 2026-12-10 134742.png>)

### Sources, AI, and content creation

The Sources page separates private first-party audience evidence from existing brand content used as the coverage baseline.

![Current source library for audience evidence and existing brand content](<docs/screenshots/Screenshot 2026-12-10 135529.png>)

Bring your own OpenAI or Anthropic key to power the in-app research assistant.

![Current AI provider settings for connecting an OpenAI or Anthropic key](<docs/screenshots/Screenshot 2026-12-10 135746.png>)

Content Studio combines the rich-text editor, content brief, platform settings, and source evidence panel.

![Current Content Studio editor and content brief](<docs/screenshots/Screenshot 2026-12-10 135405.png>)

### Buffer, analytics, and repurposing

Connect Buffer in the integration directory to sync channels and manage the native MCP connection.

![Current integration directory with Buffer connected and native MCP tools](<docs/screenshots/Screenshot 2026-12-10 135733.png>)

Publishing shows approved drafts, connected channels, scheduled posts, and publishing history.

![Current Buffer publishing page with queue and post history](<docs/screenshots/Screenshot 2026-12-10 135553.png>)

Analytics displays the posts and metrics available from Buffer, and identifies metrics the provider does not expose.

![Current analytics overview with Buffer metric availability](<docs/screenshots/Screenshot 2026-12-10 135605.png>)

Repurpose approved drafts, Buffer posts, or manual text into platform-specific versions guided by a writing voice profile.

![Current repurposing workflow and writing voice profile](<docs/screenshots/Screenshot 2026-12-10 135710.png>)

## **4. Key capabilities**

- **Brand profiles:** define the audience, product, content pillars, voice, preferred platforms, and research window. Create one manually, paste a structured brand brief for AI-assisted field mapping, or provide a public website for AI to review and suggest profile details. Imported values remain editable and require user review before saving.
- **Evidence-based research:** search configured web sources, inspect retrieved sources, and track research progress and provider limitations.
- **Readable ideas and drafts:** review numbered writing angles, ready-to-post copy, and source links before approving or deleting an idea.
- **Platform-specific repurposing:** analyze an approved draft, Buffer post, or pasted text, then create and edit versions for connected platforms.
- **Buffer workflow:** approve, save as a Buffer draft, or queue content through Buffer. The app leaves the final scheduling action under user control.
- **Content Radar MCP + Bring Your Own AI:** connect Claude, ChatGPT, or any MCP-compatible assistant over Streamable HTTP (`/mcp`) with OAuth 2.0 + PKCE, and pair it with Buffer's official MCP (`https://mcp.buffer.com/mcp`) for end-to-end research, drafting, and publishing workflows.

## **5. How it works**

```mermaid
flowchart LR
    A[Create a brand profile] --> B[Choose a brand and start research]
    B --> C[Search sources and review evidence]
    C --> D[Create and edit an idea]
    D --> E[Approve the post]
    E --> F[Repurpose for connected platforms]
    F --> G[Save as a Buffer draft or queue it]
```

## **6. Architecture**

The Next.js frontend calls the FastAPI backend. The backend stores workspaces, profiles, research, ideas, and repurpose sessions in PostgreSQL. Brand profile extraction and other language model tasks run through Groq; search providers are optional integrations. Redis and an ARQ worker can handle research jobs in the background. Buffer is used to read connected channels and save or queue approved content.

```mermaid
flowchart TB
    Browser[Browser]
    Web[Next.js frontend<br/>Vercel]
    API[FastAPI API<br/>Render Docker service]
    DB[(PostgreSQL)]
    Redis[(Redis)]
    Worker[ARQ research worker<br/>optional Render worker]
    Search[Web search providers<br/>Google, Tavily, Exa, DDG, Firecrawl]
    Groq[Groq chat API]
    Buffer[Buffer API]

    Browser --> Web
    Web -->|JSON API and auth token| API
    API --> DB
    API -->|enqueue research| Redis
    Redis --> Worker
    Worker --> DB
    Worker --> Search
    Worker --> Groq
    API --> Search
    API --> Groq
    API --> Buffer
```

## **7. Technology stack**

- **Frontend:** Next.js 15, React 19, TypeScript, Tailwind CSS 4.
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic, official Python MCP SDK (`mcp`).
- **Storage and jobs:** PostgreSQL, Redis, ARQ.
- **AI and research:** Groq, LangChain integrations, and optional search-provider APIs.
- **Publishing workflow:** Buffer API + official Buffer MCP pairing (`https://mcp.buffer.com/mcp`).
- **Deployment:** Vercel for the frontend; Docker on Render for the backend.

## **8. Getting started**

### Requirements

- Python 3.11 or newer.
- Node.js 20 or newer and npm.
- PostgreSQL. Redis is optional for local development; inline research can be enabled instead.
- API credentials for Groq, search providers, or Buffer integrations you want to use.

### Configure the backend

Copy `.env.example` to `.env` in the repository root. Generate a random `SECRET_KEY` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Generate a valid `TOKEN_ENCRYPTION_KEY` with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Set at least:

```dotenv
APP_ENV=development
SECRET_KEY=replace-with-a-long-random-secret
TOKEN_ENCRYPTION_KEY=replace-with-a-valid-encryption-key
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/buffer_features
REDIS_URL=redis://localhost:6379/0
RESEARCH_INLINE=true
CORS_ORIGINS=http://localhost:3000
PUBLIC_APP_URL=http://localhost:3000
```

Keep `.env` out of source control. Add provider keys in the same file as needed. Groq reads its API key from `HF_TOKEN` and uses `GROQ_CHAT_MODEL`; put your Groq key in `HF_TOKEN`. Extractive heuristics are used if the API fails or returns an invalid result. Research results may be more limited without search-provider credentials.

Start local PostgreSQL and Redis with Docker Compose:

```bash
docker compose up -d postgres redis
```

Install and start the API:

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

In a second terminal, configure and start the frontend:

```bash
cd frontend
npm install
```

Create `frontend/.env.local` with:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Then run:

```bash
npm run dev
```

Open `http://localhost:3000` and create an account.

### Render backend deployment

Use the repository root as the Docker build context and the root `Dockerfile`. The image applies Alembic migrations at startup and launches Uvicorn on `0.0.0.0:$PORT` (Render supplies `PORT`; the image falls back to `10000`). Set `DATABASE_URL`, `SECRET_KEY`, and `TOKEN_ENCRYPTION_KEY` in the Render service environment. Set `CORS_ORIGINS` to the deployed Vercel origin and `PUBLIC_APP_URL` to the frontend URL. For Buffer OAuth, set `BUFFER_REDIRECT_URI` to `https://<render-service>/api/v1/buffer/oauth/callback` and register that same callback with Buffer.

For background research, provide a Redis URL and run a Render worker from the same Docker image with start command `arq app.worker.WorkerSettings` and working directory `/app`. Without an active ARQ worker, the API falls back to inline research execution.

### Vercel frontend deployment

Import the repository in Vercel and set the project root directory to `frontend`. Set `NEXT_PUBLIC_API_URL` to the public Render backend URL. Ensure the Render `CORS_ORIGINS` value includes the Vercel production origin and any preview origin you intend to use.

## **9. Testing**

Run the backend tests from the `backend` directory:

```bash
pip install -r requirements.txt
pytest
```

The API tests cover account registration and login, research and idea creation, Buffer actions, token expiration, and research recovery. Repurpose tests cover the workflow, retry behavior, workspace isolation, and expired credentials. The tests use the test fixtures in `backend/tests` and do not require live provider credentials.

Check the frontend production build from the `frontend` directory:

```bash
npm install
npm run build
```

Check the backend container from the repository root:

```bash
docker build -t content-radar-backend .
```

## Deeper dive

### Research and evidence

Research runs use a brand's profile to form search queries and filter results by relevance and time window. Retrieved sources are stored with the run and shown separately from each idea's ready-to-post draft. The report does not treat an unsupported inference as a sourced fact. When sources cannot support an opportunity, the app can report that no opportunity qualified instead of filling the report with invented claims.

Search providers are optional and may have different API limits, date coverage, and quality. Configure one or more providers and review the limitations shown on each run. Google search grounding uses the configured Google/Gemini integration; Custom Search Engine credentials are a separate optional configuration.

### Ideas and approvals

Ideas are linked to research opportunities and their sources. Users can edit the post copy, approve or reject ideas, and remove ideas from the app. Approval records the user decision; Buffer submission is a separate action.

### Repurposing

Repurposing separates analysis from writing. The analysis summarizes a chosen source post; generating platform versions creates the editable drafts. Users select platforms available from their Buffer-connected channels, review character limits, edit versions, and approve them individually. Saving or queueing to Buffer is an explicit final step.

### Background work

Research can be queued through ARQ and Redis when a worker is available. Local and simpler deployments can use inline execution. Inline execution reduces setup but shares compute resources with API requests, so a worker is preferable for longer or concurrent research runs.

## Design decisions and trade-offs

- **Evidence before volume:** opportunities must meet relevance and evidence checks. This can produce fewer ideas, but helps avoid unsupported claims.
- **Provider flexibility:** search integrations can be configured independently from the local language model. This supports different environments while requiring users to manage search-provider credentials and tolerate provider-specific failures.
- **Approval before Buffer actions:** generation and approval do not publish content. Users explicitly save or queue posts through Buffer, adding a review step and reducing accidental publishing.
- **Buffer-connected platforms:** destination options follow the user's connected Buffer channels instead of a fixed global list. This keeps choices actionable but requires Buffer setup before platform repurposing.
- **Reddit remains paused:** Reddit was part of the source plan, but access restrictions made it unsuitable to ship as an active integration. Current research does not query Reddit.
- **Optional background worker:** inline mode is easier to run locally; a dedicated ARQ worker is more suitable for longer and concurrent research jobs.

## Current limitations

- Search results depend on the providers and credentials configured for the deployment.
- Platform availability and scheduling behavior depend on the connected Buffer account and Buffer API support.
- Reddit search is not implemented or enabled while access restrictions remain unresolved.
- The short product video will be linked after it is recorded.

## Product workflow in detail

### Workspaces, brands, and context

An account starts with a workspace. Workspace membership scopes the user’s brands, research runs, ideas, connected Buffer channels, and repurpose sessions. A brand profile captures the business and product, audience needs and questions, content pillars, voice, goals, topics to pursue or avoid, preferred platforms, and research time window. This context guides query planning and relevance checks throughout the pipeline.

### Research pipeline and evidence

A research run plans a small set of queries from the brand’s topics, industry, audience, and pillars. It can collect results from configured web search providers, Hacker News, RSS feeds, and YouTube when enabled. Results are normalized, deduplicated, checked against the brand’s time window, and scored for relevance. The staged pipeline stores progress and intermediate records in PostgreSQL so the UI can show status and the system can recover work after a restart. Providers are optional: an unavailable provider is recorded as a limitation, and the product can return fewer results or no qualified opportunity rather than fabricate evidence.

Opportunities summarize angles that passed the research checks. Ideas retain their source references, so a reviewer can inspect where a claim came from before using it. Generated wording still needs editorial judgment: sources provide evidence and context, not a guarantee that every drafted interpretation is correct or suitable for a brand.

### Human review and approval gates

Human review is part of the publishing workflow. A user can inspect sources, edit an idea, send it back for review, approve it, or archive it. The decision is stored with the user and timestamp/note where supported. Approval marks an idea as eligible for the Buffer action; it does not publish or queue the post by itself.

Repurposing has a separate approval gate for each generated platform variant. Users can edit versions, approve one at a time or approve all, then explicitly choose to save as a Buffer draft or queue the approved version. The API rejects Buffer submission for unapproved variants. Users must also confirm queueing, and can select the destination channel and scheduling details. The product therefore keeps research, drafting, approval, and Buffer submission as distinct steps. Buffer handles any later publishing according to the connected account’s settings.

### Redis and worker behavior

Redis is used as the ARQ queue for longer background research, with a separate worker process running `arq app.worker.WorkerSettings`. PostgreSQL remains the durable store for runs, stages, sources, opportunities, and job records; Redis is transport for queued work rather than the source of truth.

If `RESEARCH_INLINE=true`, new runs execute as FastAPI background tasks in the API process and do not require Redis. Otherwise, the API checks Redis for a live ARQ worker before enqueuing. If Redis cannot be reached, enqueueing fails, or no active worker is detected, the run falls back to inline execution and the event is logged. Inline execution keeps research available during a Redis outage, but uses API instance resources and is less suited to long or concurrent workloads. For production workloads, restore Redis and the worker to regain queue isolation and throughput.

When the API starts, it also checks PostgreSQL for queued, running, interrupted, and connection-related failed research runs. Eligible runs are reset to queued and resumed inline in background threads, which covers work interrupted by a restart or a transient database connection failure. Ordinary failed runs are not blindly retried. Check API logs for `research_enqueue_failed`, `no_active_arq_worker_falling_back_inline`, and recovery messages when diagnosing queue availability. The health endpoint reports API process health; it does not certify that Redis or an ARQ worker is reachable.

### Repurposing and Buffer

The repurpose workflow accepts an approved Content Radar idea, a post fetched from Buffer, or manually pasted text. It analyzes the source separately from generating new platform-specific drafts. Destination platforms come from the workspace’s connected Buffer channels. Users can edit generated text, see platform length constraints, and approve variants individually. Submission status and Buffer response identifiers are stored, and already-submitted variants are treated idempotently to avoid creating duplicate Buffer posts on a repeat request.

Buffer credentials are kept server-side and encrypted at rest when `TOKEN_ENCRYPTION_KEY` is configured. The integration supports connecting/syncing channels, loading Buffer posts for repurposing, saving approved versions as drafts, and adding approved versions to the queue. Provider and credential errors are surfaced as actionable failures; a Buffer connection is required for these actions, but not for brand setup or research.

### Data, security, and operational boundaries

PostgreSQL stores account/workspace data and the product’s durable workflow state. API routes scope records to the authenticated user’s workspace. The frontend calls the backend with an access token; secrets for the database, search providers, model downloads, and Buffer belong in environment configuration and must not be committed. Use separate credentials for development and deployment, and rotate credentials if they are exposed.

The API health route is `/api/v1/health`. Deployment uses the root Dockerfile for the backend and a separate Next.js frontend deployment. Alembic migrations are run by the container startup flow; for local work, run `alembic upgrade head` from `backend` after configuring `DATABASE_URL`. For background processing, deploy an ARQ worker against the same backend image and Redis instance. Keep API and worker environment settings aligned so they use the same database, Redis, and provider configuration.

### Configuration guide

- `DATABASE_URL`: PostgreSQL connection string used by SQLAlchemy and Alembic.
- `SECRET_KEY`: signs authentication tokens; use a long random value unique to each environment.
- `TOKEN_ENCRYPTION_KEY`: Fernet key used to encrypt stored integration tokens.
- `REDIS_URL`: ARQ queue connection. Redis is optional when using inline research.
- `RESEARCH_INLINE`: runs new research in the API background task path when true.
- `CORS_ORIGINS`, `PUBLIC_APP_URL`, and `PUBLIC_API_URL`: deployed frontend/backend origins and OAuth issuer URLs.
- `MCP_ALLOWED_HOSTS`, `MCP_ACCESS_TOKEN_EXPIRE_SECONDS`, and `MCP_REFRESH_TOKEN_EXPIRE_DAYS`: remote MCP host allowlist and OAuth 2.0 token lifetimes.
- `GROQ_API_KEY` (or `HF_TOKEN` as fallback) and optional search-provider keys: enable Groq model analysis and source collection; configure only the integrations you intend to use.
- `BUFFER_CLIENT_ID`, `BUFFER_CLIENT_SECRET`, and `BUFFER_REDIRECT_URI`: enable OAuth connection; users can alternatively provide a personal Buffer API key in the app.

Configuration names in `.env.example` are the canonical starting point. Provider availability, quotas, result coverage, Buffer account permissions, and supported scheduling modes can vary by account and provider, so verify those settings in the target deployment.

## **10. Content Radar MCP + Bring Your Own AI**

Content Radar exposes a remote **Model Context Protocol (MCP)** server at `/mcp` using Streamable HTTP transport and OAuth 2.0 + PKCE authorization, allowing you to connect external AI assistants such as **Claude** and **ChatGPT** directly to your workspace.

### Dual-MCP Architecture (Content Radar MCP + Official Buffer MCP)

Content Radar does **not** duplicate Buffer's official MCP server. Instead, your AI assistant connects to two independent remote MCP servers in the same conversation:

1. **Content Radar MCP** (`<PUBLIC_API_URL>/mcp`): brand profile, audience insights, industry research, content opportunities, ideas/drafts, and voice-matched repurposing.
2. **Buffer Official MCP** (`https://mcp.buffer.com/mcp`): your Buffer workspace, channels, publishing queues, drafts, and analytics.

> Connecting Buffer inside the Content Radar web app does **not** automatically authorize your AI client for Buffer MCP — authorize Buffer directly inside Claude or ChatGPT.

Official Buffer MCP guides:
- [Buffer MCP Guide](https://developers.buffer.com/guides/integrations/mcp.html)
- [Buffer + Claude Guide](https://developers.buffer.com/guides/integrations/claude.html)
- [Buffer + ChatGPT Guide](https://developers.buffer.com/guides/integrations/chatgpt)

### OAuth 2.0 + PKCE & Connection Management

- **Discovery:** `/.well-known/oauth-authorization-server` and `/.well-known/oauth-protected-resource/mcp`.
- **Dynamic Client Registration:** `/register`, `/authorize`, `/token`, `/revoke`.
- **Consent UI:** `/mcp/authorize` prompts the signed-in user to review the requesting AI client, workspace, and scopes before approving.
- **Connection Management:** `/integrations` (and the **Connect AI** modal in the header) lists active AI connections, authorized users/workspaces, scopes, last activity timestamps, and provides one-click **Revoke access** (immediately invalidating access and refresh tokens).
- **Security:** Every MCP tool enforces workspace-level isolation from the verified OAuth token. Buffer API keys, OAuth tokens, and internal secrets are never exposed to the AI assistant.

### Available MCP Tools

| Category | Tool | Access | Description |
| :--- | :--- | :--- | :--- |
| Brand Intelligence | `get_brand_profile` | Read-only | Returns business/product descriptions, audiences, problems, questions, pillars, voice, and platforms. |
| Brand Intelligence | `update_brand_context` | Write (confirm) | Updates permitted brand fields; returns a preview diff when `confirm=false` and writes only when `confirm=true`. |
| Research | `search_industry_research` | Read-only | Searches opportunities & sources by keyword, topic, time window, source type, relevance, and pagination. |
| Research | `get_trending_topics` | Read-only | Returns emerging high-scoring topics for the authenticated brand. |
| Research | `get_research_sources` | Read-only | Returns verified source titles, URLs, publication dates, excerpts, and pagination. |
| Research | `research_topic` | Write / Job | Reuses recent matching research or triggers a new run via the existing research pipeline. |
| Audience & Performance | `get_audience_insights` | Read-only | Returns audience profile problems, questions, characteristics, and research insights. |
| Audience & Performance | `get_content_opportunities` | Read-only | Returns ranked content opportunities aligned with pillars and recent developments. |
| Audience & Performance | `analyze_content_performance` | Read-only | Analyzes actual Buffer post/engagement data when Buffer API is connected in Content Radar (never invents metrics). |
| Content Generation | `generate_content_ideas` | Write | Generates source-backed ideas via the existing content generation pipeline. |
| Content Generation | `create_content_draft` | Write (draft) | Creates a structured draft in Content Radar (`status="draft"`) without auto-publishing to Buffer. |
| Content Generation | `repurpose_content` | Write / Transform | Adapts content into platform-specific variants in the user's writing voice. |

### Native In-App MCP & Buffer Integration (No External AI Required)

Content Radar owns and runs its MCP server natively as part of its backend architecture:
- **Internal Tool Execution (`backend/app/mcp/executor.py`):** Discovers and executes Content Radar's 40+ MCP tools (`GET /api/v1/mcp/tools`, `POST /api/v1/mcp/tools/{tool_name}/execute`) with workspace isolation and PostgreSQL audit logging (`mcp_tool_executions`).
- **Native Buffer Integration (`backend/app/integrations/buffer_mcp.py`):** Users connect Buffer directly inside `/integrations` using their Buffer API key (`Authorization: Bearer <key>`), encrypted at rest with Fernet (`TOKEN_ENCRYPTION_KEY`). The backend validates credentials against `https://mcp.buffer.com/mcp`, records discovered Buffer MCP tools, syncs organizations/channels, and manages idempotent, approval-gated scheduling in `/publishing` and `/analytics` (`publishing_jobs`).
- **Adding Future Providers:** Implement `PublishingAdapter` in `backend/app/integrations/base.py` and register endpoints in `backend/app/api/integrations.py`.

### Connecting Claude

1. Click **Connect AI** in the Content Radar header (or visit `/integrations`).
2. Copy your Content Radar MCP endpoint (`<PUBLIC_API_URL>/mcp`).
3. In Claude, go to **Customize → Connectors → Add custom connector** and paste the endpoint.
4. Complete the OAuth 2.0 sign-in and consent flow in Content Radar.
5. Add Buffer's official MCP (`https://mcp.buffer.com/mcp`) in **Customize → Connectors** to enable Buffer draft/channel tools in the same conversation.

### Connecting ChatGPT

1. In ChatGPT, go to **Settings → Apps and Connectors** and enable **Developer Mode** (where supported on your plan).
2. Create a new custom app with your Content Radar MCP endpoint (`<PUBLIC_API_URL>/mcp`) and select **OAuth** authentication.
3. Complete the OAuth 2.0 consent flow in Content Radar.
4. Optionally add `https://mcp.buffer.com/mcp` as a second connector to authorize Buffer directly inside ChatGPT.

## Additional in-app capabilities

This section documents application workflows added beyond the original research, drafting, repurposing, and external MCP walkthrough above. It is appended as a feature reference; the existing README sections remain unchanged.

### Source library and evidence management

The **Sources & Evidence** page (`/sources`) gives each brand a place to keep the material used by research and coverage checks. It separates three kinds of information so users can tell what came from public research, what came from their audience, and what the brand has already published:

| Source group | What it contains | How Content Radar uses it |
| --- | --- | --- |
| Public research sources | Web results collected during research, with title, URL, domain, publication date when available, and excerpt | Supports research findings, opportunities, AI answers, and draft citations |
| First-party audience evidence | Customer feedback, reviews, questions, support conversations, survey responses, or transcripts supplied by the workspace | Adds direct audience language and signals to research and opportunity analysis; it remains workspace-private |
| Existing brand content | Published posts or pages with title, platform, optional URL, and supplied text or summary | Acts as the coverage baseline when identifying topics the brand has not covered or has only partly covered |

First-party evidence can be entered as text or uploaded from CSV, TXT, or Markdown files. Brand content can be added manually or synced from Buffer where available. Entries can be removed from their respective sections. Source records retain links and excerpts so users can inspect the original context rather than relying only on a generated summary.

The authenticated source API is rooted at `/api/v1/sources`. It supports listing a brand's public sources, first-party records, and brand content; uploading or entering first-party material; adding or syncing brand content; and deleting individual private or brand-content records. Access is scoped to the user's active workspace.

### Audience signals and missing conversations

The **Opportunities** page (`/opportunities`, also called Missing Conversations) turns research into a reviewable content decision. It ranks topics using audience relevance and available evidence, then compares those topics with the brand's existing content. The strongest recommendation is shown first, followed by other candidates.

Each opportunity can include:

- The audience conversation or recurring question behind the topic.
- Why the topic matters to the audience and brand.
- A coverage assessment based on reviewed brand content: already covered, partly covered, no matching content found, or not enough evidence yet.
- Supporting public sources, confidence, research limitations, and related brand content that was considered.
- Suggested post angles and an explanation of the ranking when the user opens the reasoning panel.

Users can inspect the opportunity detail, ask the AI assistant about it, save it for later, dismiss it, or create a structured brief and draft in Content Studio. Saving and dismissing are workspace decisions; they do not publish anything. The page's coverage result is based on brand content supplied or synced into the product, so an unimported post cannot be counted as existing coverage.

The signal analysis keeps evidence and interpretation visible. A recommendation may include limitations when source coverage is thin or providers fail. “No matching content found” describes the content reviewed by the system; it is not a claim that the brand has never discussed the topic anywhere.

### Research run visibility and controls

The **Research** page (`/research`) presents research as a sequence users can inspect while a run is underway. The run list shows status, current stage, progress, and provider limitations. Selecting a run reveals the queries and their rationales, retrieved sources, opportunities, and the report as results become available. The full run view is available at `/research/{run_id}`.

Run records retain stage-level information such as input and output counts, rejected items, retries, timestamps, and stage errors. Users can pause active work, restart paused or interrupted work, stop a run, retry an eligible failed stage, and delete a finished run. An active run must be stopped before it can be deleted.

Research results remain connected to their source records. Search results are collected from configured providers, filtered against the brand's research settings, and evaluated before becoming opportunities. If no search provider is available, or a provider fails, the run reports a limitation rather than treating invented results as evidence. First-party sources add customer-provided material to the broader evidence workflow.

### AI provider settings and in-app assistant

The product includes an in-app assistant at `/assistant` and provider configuration at `/settings/ai`. The assistant can answer questions about a brand's context, audience, research, opportunities, and evidence; explain why an opportunity was recommended; and help turn a finding into a source-grounded draft. Suggested prompts make the evidence and drafting workflows discoverable. Responses can include supporting source references, and the conversation view supports streaming output, copying responses, and stopping an active response.

Users connect their own **OpenAI** or **Anthropic** API key in AI Provider Settings. The form validates the key, can discover available models, and stores a selected model and optional connection label. Multiple connections can be kept, one can be selected as the default, and a conversation can use a chosen connection. Users can test, change, or revoke a connection. API usage is billed by the chosen provider to the account associated with that API key; it is separate from Content Radar hosting configuration.

Provider secrets are encrypted server-side and are not returned to the browser. Chat conversations and messages are stored so users can return to prior work. The assistant receives context assembled from the active brand, available research, opportunities, and relevant source records. Its available actions operate through the authenticated backend; workspace checks apply to tool execution. AI output should still be reviewed against linked evidence before it is used externally.

### Content Studio and draft editing

**Content Studio** (`/content`) is the main workspace for turning an opportunity into finished copy. It brings together the post editor, content brief, and source evidence panel. A user selects a brand and draft, edits the title and copy, chooses a platform and format, and can update the brief's main message, angle, and call to action. Talking points and research sources remain available alongside the draft.

The rich-text editor supports common post formatting and hyperlinks. The source panel links to original material and can insert a source hyperlink into the draft without replacing the user's current edits. Platform character counts help users see when copy exceeds the configured limit. Draft edits are saved to the Content Radar record, and drafts can be duplicated.

Optional AI editing actions propose clarity, shortening, expansion, or tone revisions. A proposed revision is shown for review before it is applied to the editor; it does not silently overwrite the current text. Users can save a draft, approve it, copy its plain text, or send an approved draft to a connected Buffer channel. Approval only changes the draft's workflow status. It does not itself create a Buffer post or publish content.

The **Post Ideas & Drafts** page (`/ideas`) remains available for reviewing draft status, editing the post body, approving it for the Buffer workflow, marking it as needing review, archiving it, or deleting it from Content Radar. Its research sources are listed with the draft. The full editing and brief workflow is in Content Studio.

### Buffer integration, publishing, and queue management

Buffer can be connected from `/integrations` using a personal Buffer API key. Content Radar validates the credential with Buffer, syncs organizations and channels, and stores credentials encrypted server-side. The integration directory shows connection state, permissions, available MCP tools, and sync information. Users can update or disconnect the integration; disconnecting removes the stored credential.

The **Publishing** page (`/publishing`) lists approved drafts, connected channels, recent Buffer posts, and Content Radar publishing jobs. A user chooses a draft and destination channel, then either saves it as a Buffer draft or schedules it. Scheduling can use Buffer's next queue slot or a supplied time and requires explicit confirmation in the interface. The backend rejects scheduling without that confirmation and rejects drafts that have not been approved. Editing and approval happen in Content Radar, while the user explicitly initiates the Buffer action.

Publishing requests are recorded with their provider, action, status, scheduling details, Buffer post ID, and any returned error. Idempotency keys prevent an accidental repeat request from creating a duplicate Buffer post for the same workspace, draft, channel, action, and scheduled time. Scheduled posts can be cancelled through the publishing view when supported by Buffer. Provider failures are surfaced to the user and recorded with the job rather than reported as successful sends.

The **Buffer** page (`/buffer`) also supports connecting through the existing Buffer credential or OAuth flow, syncing channels, assigning channels to brands, sending approved ideas, and reviewing open cadence days. Queue suggestions use brand cadence settings and connected channels; they are planning guidance and do not themselves create scheduled posts.

### Analytics and reporting boundaries

The **Analytics** page (`/analytics`) retrieves Buffer posts and displays the number of posts returned, a platform breakdown, and recent published post text and dates. It also reports whether engagement metrics are available from the connected Buffer API. When they are unavailable, the page says so instead of displaying a misleading zero. Content Radar does not synthesize engagement figures from post text or treat missing metrics as no engagement.

The analytics view depends on a working Buffer connection and the data exposed to the connected account. Its post list is a provider-backed overview, not a guarantee of lifetime account history or a substitute for Buffer's own analytics when Buffer does not expose a metric.

### Workspace and data scope

Brands, source records, AI provider connections, conversations, integration credentials, research runs, drafts, and publishing jobs are associated with an authenticated workspace. Users can switch workspaces from the shared navigation. API operations check workspace ownership before reading or changing records, so IDs from another workspace do not grant access. The optional demo Buffer workspace provides sample channels and posts for exploring publishing-related screens without treating sample records as real Buffer activity.

The shared application shell keeps the main working area within a bounded page width. Long source collections and source references wrap long URLs and excerpts and can be scrolled within their sections, keeping a large evidence set from forcing the page horizontally wider.

### New workflow map

```mermaid
flowchart TD
    A[Configure brand and workspace] --> B[Add audience evidence and existing content]
    B --> C[Run research and inspect stages, sources, and limitations]
    C --> D[Review ranked opportunities and coverage]
    D --> E[Ask the in-app assistant or create a draft]
    E --> F[Edit copy and brief in Content Studio]
    F --> G{Approve draft?}
    G -->|No| F
    G -->|Yes| H[Choose Buffer channel and action]
    H --> I[Save as Buffer draft or confirm scheduling]
    I --> J[Review publishing status and available analytics]
```

## Content Radar MCP server: architecture and Buffer relationship

Content Radar's MCP server is the machine interface to Content Radar's own product capabilities. It gives an MCP-compatible assistant a structured, permissioned way to read brand and research context and to ask Content Radar to perform content workflow actions. It is not a generic proxy to the database, and it is not a replacement for Buffer's publishing platform or Buffer's MCP server.

The distinction matters because the two products own different context:

| Server | Owns | Typical question or action |
| --- | --- | --- |
| Content Radar MCP (`<PUBLIC_API_URL>/mcp`) | Brand profile, audience signals, research runs, sources, coverage gaps, opportunities, drafts, writing voice, and repurposing | “What is a well-supported topic this brand has not covered, and can you draft it in the brand's voice?” |
| Official Buffer MCP (`https://mcp.buffer.com/mcp`) | Buffer organizations and channels, posts, queue, scheduling, and Buffer-side analytics exposed by Buffer | “Which channel should receive this approved post, and save it as a Buffer draft or put it in the queue.” |

Connecting Buffer inside Content Radar authorizes the Content Radar backend to use Buffer for the application's own publishing screens. It does not grant an external AI client access to Buffer MCP. When using an external assistant for both research and Buffer operations, connect both MCP servers to that assistant and grant each one access through its own authorization flow. This keeps Content Radar's research permissions separate from Buffer's account permissions.

### System layout

```mermaid
flowchart LR
    Client[Claude, ChatGPT, or another MCP client]
    Discovery[OAuth metadata and dynamic client registration]
    Consent[Content Radar sign-in and consent UI]
    OAuth[(PostgreSQL OAuth clients, connections, hashed tokens)]
    Http[MCP Streamable HTTP endpoint /mcp]
    Auth[Token validation, scopes, user and workspace binding]
    Registry[Registered Content Radar MCP tools]
    Services[Existing brand, research, content, and repurpose services]
    Data[(PostgreSQL workspace data)]
    BufferMCP[Official Buffer MCP / Buffer API]
    App[Content Radar web application]
    Internal[Internal MCP tool executor and audit log]

    Client --> Discovery
    Client --> Consent
    Consent --> OAuth
    Client -->|OAuth Bearer token + MCP requests| Http
    Http --> Auth
    Auth --> OAuth
    Auth --> Registry
    Registry --> Services
    Services --> Data
    Registry -->|Buffer-owned operations when requested| BufferMCP
    App --> Internal
    Internal --> Registry
    Internal --> Data
```

The MCP server is created in `backend/app/mcp/server.py`, attached to the FastAPI application in `backend/app/main.py`, and served at `/mcp` over the MCP SDK's Streamable HTTP transport. The FastAPI process starts and manages the MCP session manager as part of its application lifespan. The API and MCP tools share the same SQLAlchemy models and PostgreSQL database, so tools work with the same workspace state as the browser UI instead of maintaining a separate AI-only copy of brand and research data.

The server registers the core tools in `backend/app/mcp/tools.py` and broader research, content, publishing, analytics, and integration tools in `backend/app/mcp/tools_extended.py`. There are more than 40 registered tools. The tool list and JSON input schemas are discoverable by MCP clients at connection time; clients do not need to know Content Radar's SQL schema or internal service functions.

### What the tool surface lets an assistant do

The tool set is organized around a real content workflow rather than raw CRUD access:

| Area | Examples of MCP capabilities | Why it matters to an assistant |
| --- | --- | --- |
| Brand context | Read brand profile and audience details; preview or update permitted brand context | Grounds recommendations in the selected brand instead of generic marketing advice |
| Research and sources | Discover topics, search stored opportunities, find audience conversations, retrieve source links, inspect trends, or start research | Lets the assistant find supporting evidence and explain where a claim came from |
| Audience and opportunity analysis | Analyze recurring questions and problems, retrieve ranked opportunities, and identify coverage gaps | Connects audience needs to topics the brand should consider covering |
| Draft management | Generate ideas, create/list/read/update/duplicate drafts, approve or mark drafts for review | Keeps generated work in the user's Content Radar workspace for editing and review |
| Voice and repurposing | Read or build the writing voice profile, analyze a source post, and generate platform-specific variations | Reuses the existing repurposing pipeline and the available brand voice context |
| Publishing and integrations | Inspect integration status, channels, Buffer posts, queue, jobs, and available actions | Makes connected Buffer state available without asking the model to guess channel IDs or post status |
| Analytics | Retrieve Buffer post records and channel breakdowns, compare available post volumes, inspect themes | Reports provider-backed information and can distinguish unavailable metrics from zero-valued metrics |
| Planning | Produce a proposed calendar from recent opportunities and brand platform preferences | Turns research into a draft plan; a proposed plan is not itself a scheduled post |

The tools reuse the existing application services where possible. For example, research tools use the existing research pipeline; draft generation uses the content generation service; voice-aware platform variants use the repurposing service; Buffer operations go through the Buffer adapter. This keeps the web UI and MCP interface aligned on validation, data models, and business rules.

Tool results are structured data, not just prose. A response can include IDs for follow-up calls, status values, source URLs, confidence or coverage details, and explicit notes about missing provider data. This lets an assistant chain work safely: inspect an opportunity, fetch its evidence, draft content, then show the saved draft ID for review.

### OAuth 2.0, PKCE, and user consent

The external MCP server uses OAuth 2.0 with Authorization Code and PKCE. It supports OAuth protected-resource and authorization-server discovery, dynamic client registration, authorization, token exchange, refresh, and revocation. Public clients can register without a client secret, while confidential-client credentials are verified when a client uses them. The authorization code is short-lived, is stored by its hash, and is marked used when exchanged. The token endpoint validates the PKCE verifier against the saved S256 challenge before issuing tokens.

The connection lifecycle is:

1. **Discover and register.** The MCP client reads OAuth metadata and registers its client name and redirect URIs. Content Radar stores the client record and supported scopes.
2. **Request access.** The client sends the user to Content Radar's authorization endpoint with the requested scopes and PKCE challenge.
3. **Review consent.** The user signs into Content Radar if needed, sees the requesting client, the active workspace, and requested permissions on `/mcp/authorize`, and approves or denies access.
4. **Issue tokens.** Content Radar creates a one-time authorization code bound to that user, workspace, client, redirect URI, scopes, and PKCE challenge. The MCP client exchanges it for a short-lived bearer access token and refresh token.
5. **Call tools.** The client includes the access token in MCP HTTP requests. The server validates token expiry, revocation, connection status, and the stored workspace and scope context before tools run.
6. **Refresh or revoke.** Refresh token use rotates the refresh token. Revoking a connection invalidates its active tokens, and the user can revoke a client connection from the integrations UI.

The OAuth and connection records live in PostgreSQL (`mcp_oauth_clients`, `mcp_auth_requests`, `mcp_authorization_codes`, `mcp_connections`, and `mcp_tokens`). Raw access and refresh token values are returned to the client only when issued; the server stores token hashes for subsequent lookup. Connection records make it possible to display client name, scopes, status, creation time, and recent use in the UI.

Available scopes are `brand:read`, `brand:write`, `research:read`, `research:write`, `ideas:read`, `ideas:write`, `repurpose:write`, and `analytics:read`. Tools check the scope associated with their action and bind database queries to the authorized workspace. The workspace membership is checked as well, so revoking a user's membership prevents continued tool access even if a token has not reached its expiry time.

Write operations have purpose-specific safeguards. Brand updates can return a preview before applying changes. Draft creation and edits affect Content Radar drafts only; approving a draft marks it eligible for a later publishing action. Destructive tools such as draft deletion, scheduled-post cancellation, or disconnecting an integration require a `confirm=true` argument. The server instructions also tell MCP clients to ask the user before overwriting brand configuration or publishing content. Buffer credentials are entered through Content Radar's secure UI/API path rather than passed in an AI prompt or tool argument.

### Request execution and workspace isolation

For an external request, the MCP SDK receives the HTTP message, resolves the bearer token through `ContentRadarOAuthProvider`, and establishes the authenticated MCP context for the tool call. Each tool reads that context, validates its required scope, obtains the user and workspace IDs, and opens a database session. Brand-dependent tools resolve the requested brand only if it belongs to the authorized workspace. Draft, opportunity, source, integration, and publishing lookups similarly verify workspace ownership before returning or changing records.

After execution, the tool returns structured output to the MCP client. Database sessions are closed in `finally` paths, and provider failures are reported as errors or availability notes instead of silently substituting invented results. The MCP transport security configuration enables DNS-rebinding protection and restricts accepted hosts/origins to configured application URLs, local development origins, and explicitly allowed hosts. Production deployments should expose the MCP endpoint over HTTPS and set the public API URL and host configuration to the real deployment.

Content Radar also exposes the registered tool catalog inside its own application. `/api/v1/mcp/tools` lists the registered tool names and schemas, and `/api/v1/mcp/tools/{tool_name}/execute` runs a selected tool for the authenticated workspace. The internal executor in `backend/app/mcp/executor.py` creates a temporary authenticated context from the already-authenticated application user, invokes the same MCP tool registry, and applies a timeout. It writes an audit record to `mcp_tool_executions` with the tool name, arguments, success/failure state, duration, and a bounded result summary. This internal path is useful for in-app integrations and administration; it does not bypass the external OAuth consent flow for third-party clients.

### How Content Radar makes Buffer more useful

Buffer is excellent at managing connected social channels, drafts, scheduling, and publishing. Content Radar adds the upstream editorial context that Buffer does not own: a brand profile, audience language, current research, source evidence, and a comparison against the brand's prior content. The combination lets an assistant move from “what can I post?” to a more useful sequence:

1. Read the brand and audience context from Content Radar.
2. Find a timely, research-backed opportunity and inspect its cited sources.
3. Check whether the brand's existing content already addresses the topic.
4. Create or refine a draft in the brand's voice and adapt it to a destination platform.
5. Present the draft and its evidence to the user for approval.
6. Use Buffer's MCP to inspect channels or queue state and carry out the user's requested Buffer action.

This separation avoids asking Buffer to act as the source of truth for audience research, and avoids asking Content Radar to duplicate Buffer's account authorization or social publishing backend. Buffer retains ownership of its channels and publishing actions; Content Radar contributes research-to-content intelligence and its own reviewable draft workflow.

There are two ways the systems work together:

- **External assistant, two MCP connections.** Connect Content Radar MCP for research and draft context, and Buffer MCP for Buffer-owned channel and publishing tasks. The assistant can coordinate both, but each server authorizes its own account and exposes only its own data.
- **Content Radar application, native Buffer integration.** Connect Buffer in `/integrations`. `backend/app/integrations/buffer_mcp.py` validates the Buffer credential against Buffer's official MCP endpoint, discovers Buffer MCP tools, syncs organization/channel information, and uses the Buffer client/adapter for operations supported by the application. The credential is encrypted at rest. The `/publishing` and `/analytics` pages then provide a native in-app route without requiring an external AI client.

The native integration records Content Radar publishing jobs in `publishing_jobs`. Before sending, the backend checks that the idea belongs to the workspace and has been approved, verifies the destination channel, and requires explicit confirmation for scheduling. A stable idempotency key makes retries for the same workspace, draft, channel, action, and schedule resolve to the same job rather than creating duplicate posts. Provider status and errors are retained so the UI and tools can report what Buffer actually returned.

### Operational and configuration notes

- Set `PUBLIC_API_URL` to the externally reachable backend origin. OAuth issuer metadata and the MCP endpoint are derived from this value; use the API origin without `/mcp`.
- Set `PUBLIC_APP_URL` to the frontend origin so the OAuth consent redirect can reach `/mcp/authorize`.
- Use `MCP_ALLOWED_HOSTS` for additional hostnames accepted by the MCP transport security checks. Keep this list limited to deployment hostnames you control.
- Set `MCP_ACCESS_TOKEN_EXPIRE_SECONDS` and `MCP_REFRESH_TOKEN_EXPIRE_DAYS` to control issued token lifetimes. The implementation enforces a minimum access-token lifetime and a minimum one-day refresh lifetime.
- Keep `SECRET_KEY` and database credentials private. Buffer and AI provider credentials are stored server-side and encrypted with `TOKEN_ENCRYPTION_KEY`; do not send them to external models or commit them to the repository.
- A healthy `/api/v1/health` response indicates the FastAPI application is responding; it does not prove OAuth discovery, MCP transport, PostgreSQL, the Buffer account, or external provider access are all configured correctly. Verify an MCP connection from the intended client after deployment.

### MCP architecture files

| File | Responsibility |
| --- | --- |
| `backend/app/mcp/server.py` | Constructs the MCP server, instructions, OAuth settings, Streamable HTTP app, and transport security policy |
| `backend/app/mcp/oauth.py` | OAuth provider, client registration persistence, authorization codes, access/refresh token validation, rotation, and revocation |
| `backend/app/mcp/tools.py` | Core brand, research, and content-generation tool registrations |
| `backend/app/mcp/tools_extended.py` | Extended research, audience, draft management, Buffer, analytics, and integration tools |
| `backend/app/mcp/executor.py` | In-app execution of the same registered tools with an authenticated workspace context and audit logging |
| `backend/app/api/mcp_oauth.py` | Consent request details, approve/deny handling, and connection management APIs |
| `backend/app/integrations/buffer_mcp.py` | Native Buffer connection, MCP tool discovery, channel/post operations, and publishing adapter behavior |
| `backend/app/main.py` | FastAPI route registration, OAuth protocol endpoints, MCP mount, and application lifespan |
