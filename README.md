# Content Radar

## **1. Project introduction**

Content Radar helps people turn timely, verifiable research into useful social content. A user creates a brand profile, researches topics relevant to that brand, reviews source-backed content opportunities, and then edits or repurposes drafts for platforms connected through Buffer.

It is for founders, creators, and small marketing teams who want a clearer path from research to a post they can review and schedule.

Reddit was planned as a research source, but its integration is paused because of Reddit's access and API restrictions. Reddit content is not currently collected by this project.

## **2. Video demonstration**

A 1-2 minute screen recording showing the product working will be added here:

[Add the demo recording link here](<PASTE-VIDEO-URL-HERE>)

## **3. Screenshots**

These are screenshots of the running product. The screenshots that contained account details or Buffer credentials are intentionally not included.

### Brand profile setup

![The brand profile form, where a user describes their business, audience, pillars, platforms, and research preferences](docs/screenshots/brand-profile.png)

### Ideas and drafts

![The ideas page, where researched opportunities become reviewable post drafts](docs/screenshots/ideas-page.png)

### Repurpose workflow

![The repurpose page, where a user chooses source content and connected destination platforms](docs/screenshots/repurpose-workflow.png)

## **4. Key capabilities**

- **Brand profiles:** define the audience, product, content pillars, voice, preferred platforms, and research window.
- **Evidence-based research:** search configured web sources, inspect retrieved sources, and track research progress and provider limitations.
- **Readable ideas and drafts:** review numbered writing angles, ready-to-post copy, and source links before approving or deleting an idea.
- **Platform-specific repurposing:** analyze an approved draft, Buffer post, or pasted text, then create and edit versions for connected platforms.
- **Buffer workflow:** approve, save as a Buffer draft, or queue content through Buffer. The app leaves the final scheduling action under user control.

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

The Next.js frontend calls the FastAPI backend. The backend stores workspaces, profiles, research, ideas, and repurpose sessions in PostgreSQL. Search providers and Hugging Face inference are optional integrations; provider failures are reported so users can see when a run had limited data. Redis and an ARQ worker can handle research jobs in the background. Buffer is used to read connected channels and save or queue approved content.

```mermaid
flowchart TB
    Browser[Browser]
    Web[Next.js frontend<br/>Vercel]
    API[FastAPI API<br/>Render Docker service]
    DB[(PostgreSQL)]
    Redis[(Redis)]
    Worker[ARQ research worker<br/>optional Render worker]
    Search[Web search providers<br/>Google, Tavily, Exa, DDG, Firecrawl]
    HF[Hugging Face Inference]
    Buffer[Buffer API]

    Browser --> Web
    Web -->|JSON API and auth token| API
    API --> DB
    API -->|enqueue research| Redis
    Redis --> Worker
    Worker --> DB
    Worker --> Search
    Worker --> HF
    API --> Search
    API --> HF
    API --> Buffer
```

## **7. Technology stack**

- **Frontend:** Next.js 15, React 19, TypeScript, Tailwind CSS 4.
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic.
- **Storage and jobs:** PostgreSQL, Redis, ARQ.
- **AI and research:** Hugging Face Inference, LangChain integrations, and optional search-provider APIs.
- **Publishing workflow:** Buffer API.
- **Deployment:** Vercel for the frontend; Docker on Render for the backend.

## **8. Getting started**

### Requirements

- Python 3.11 or newer.
- Node.js 20 or newer and npm.
- PostgreSQL. Redis is optional for local development; inline research can be enabled instead.
- API credentials for any search providers, Hugging Face inference, or Buffer integrations you want to use.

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

Keep `.env` out of source control. Add provider keys in the same file as needed. The app can use extractive heuristics when Hugging Face credentials are not configured; research results may be more limited without search-provider credentials.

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
- **Provider flexibility:** search and inference integrations can be configured independently. This supports different budgets and environments, while requiring users to manage provider credentials and tolerate provider-specific failures.
- **Approval before Buffer actions:** generation and approval do not publish content. Users explicitly save or queue posts through Buffer, adding a review step and reducing accidental publishing.
- **Buffer-connected platforms:** destination options follow the user's connected Buffer channels instead of a fixed global list. This keeps choices actionable but requires Buffer setup before platform repurposing.
- **Reddit remains paused:** Reddit was part of the source plan, but access restrictions made it unsuitable to ship as an active integration. Current research does not query Reddit.
- **Optional background worker:** inline mode is easier to run locally; a dedicated ARQ worker is more suitable for longer and concurrent research jobs.

## Current limitations

- Search results depend on the providers and credentials configured for the deployment.
- Platform availability and scheduling behavior depend on the connected Buffer account and Buffer API support.
- Reddit search is not implemented or enabled while access restrictions remain unresolved.
- The short product video will be linked after it is recorded.
