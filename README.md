# AI Kubernetes Agent

An on demand Kubernetes troubleshooting dashboard that collects cluster evidence and uses an LLM to suggest a root cause and remediation. The application runs locally with a FastAPI backend and a Next.js dashboard.

Select a kubeconfig context, enter a namespace and start an investigation. The dashboard shows progress as the backend reads Kubernetes resources, requests a diagnosis from OpenRouter and saves a summary to Supabase.

## Features

- Discover clusters and contexts from the backend's kubeconfig and select one per investigation.
- Inspect pod states, recent container logs, warning events, deployment health, service selectors and ready endpoints.
- Generate a structured diagnosis with a root cause, explanation, suggested fixes, kubectl commands, prevention advice and an estimated confidence score.
- Stream investigation stages to the dashboard using server sent events.
- Sign in with Supabase Auth and store investigation summaries in PostgreSQL with row level security.
- Exercise four failure scenarios on a local kind cluster with the included integration script.

Suggested commands are displayed for human review. The application does not execute the model's recommendations. Model confidence is an estimate and can be unreliable.

## Architecture

```mermaid
flowchart TD
    UI[Next.js dashboard] -->|Sign in| Auth[Supabase Auth]
    UI -->|Bearer token and investigation request| API[FastAPI]
    API -->|Verify session| Auth
    API --> K[kubectl evidence collection]
    K --> Cluster[Selected Kubernetes context]
    API -->|Bounded evidence| LLM[OpenRouter]
    API -->|Diagnosis summary with user token| DB[Supabase PostgreSQL]
    API -->|Progress and result stream| UI
```

FastAPI orchestrates the workflow. The backend runs kubectl with the selected context for each request and leaves the machine's current context unchanged. Supabase policies restrict history to the signed in user. The model receives a bounded evidence summary with best effort filtering of common secret patterns.

## Project layout

```text
backend/
  app/api/             Authenticated API routes and progress streaming
  app/kubernetes/      Context discovery, kubectl execution and inspectors
  app/ai/              Prompt, OpenRouter client and diagnosis schema
  app/services/        Investigation orchestration and Supabase history
  scripts/             Local kind failure scenarios
  tests/               Backend unit and API tests
frontend/
  app/                 Next.js routes and layout
  components/          Dashboard and sign in UI
  services/            Supabase client and API requests
  types/               Shared frontend response types
supabase/
  001_investigations.sql
docker-compose.yml
```

## Local setup

### 1. Prerequisites

Install Python 3.12 or newer, Node.js 22 or newer, kubectl and access to a Kubernetes cluster. For a local kind cluster, install Docker Desktop and kind and start Docker Desktop.

You also need a Supabase project and an OpenRouter API key. OpenRouter's free model router can be used for development subject to its availability and rate limits.

### 2. Prepare Kubernetes

Check your configured contexts and cluster access.

```bash
kubectl config get-contexts
kubectl get nodes
```

If you need a new local cluster and Docker is running, create one.

```bash
kind create cluster --name ai-k8s
kubectl --context kind-ai-k8s get nodes
```

The backend reads the default kubeconfig. To use a different file, set `KUBECONFIG_PATH` in `backend/.env`. You can set `KUBE_CONTEXT` as the default context for requests that do not specify one.

### 3. Set up Supabase

1. Create a Supabase project and open its SQL Editor.
2. Run the contents of `supabase/001_investigations.sql` once. It creates the history table and its access policies.
3. Enable email and password authentication. Set the site URL to `http://localhost:3000`. If email confirmation is enabled, confirm the account before signing in.
4. Copy the project URL and publishable key from the project API settings. A legacy public anon key also works. Keep secret and service role keys private.

### 4. Configure environment files

From the repository root, copy the examples if you do not already have local files.

```bash
cp -n backend/.env.example backend/.env
cp -n frontend/.env.example frontend/.env.local
```

Set the following values in `backend/.env`. Replace the placeholders with your own values.

```env
OPENROUTER_API_KEY=YOUR_OPENROUTER_KEY
OPENROUTER_MODEL=openrouter/free
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
SUPABASE_ANON_KEY=YOUR_PUBLISHABLE_KEY
KUBECONFIG_PATH=
KUBE_CONTEXT=
```

Set the following in `frontend/.env.local`.

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=YOUR_PUBLISHABLE_KEY
```

The environment files are ignored by Git. Keep the OpenRouter key and kubeconfig outside source control. The frontend uses the public Supabase key for sign in and relies on the database policies for access control.

### 5. Start the backend

From the repository root, open a terminal and run

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API listens on `http://localhost:8000`. Visit `http://localhost:8000/health` for the health check or `http://localhost:8000/docs` for the API documentation.

### 6. Start the dashboard

In a second terminal, from the repository root, run

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000`. Create an account or sign in, select a cluster, enter a namespace and click **Investigate Cluster**. Clear the namespace field to inspect all namespaces accessible to the selected context.

If the development server has file watcher errors, build and start the production frontend instead.

```bash
npm run build
npm run start
```

Restart the relevant server after changing environment settings.

## API overview

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /health | Check backend availability |
| GET | /clusters | List kubeconfig contexts and clusters |
| POST | /investigate | Run an investigation and return JSON |
| POST | /investigate/stream | Stream progress and the final result |
| GET | /history | Retrieve the signed in user's recent investigations |

Cluster, investigation and history routes require a Supabase access token in the Authorization header. The dashboard supplies it after sign in. An investigation accepts an optional context and namespace, for example

```json
{
  "context": "kind-ai-k8s",
  "namespace": "default"
}
```

A result includes collected evidence, a diagnosis when available and a status of `success` or `partial`. A partial result can indicate a failed evidence check, an unavailable model or a history save failure.

## Docker Compose

For a local container build, configure both environment files and run

```bash
docker compose up --build
```

Stop the containers with `docker compose down`. Compose starts both services on local ports 3000 and 8000. The backend image includes kubectl. To investigate a cluster from the container, mount a suitable kubeconfig and ensure its API address and TLS credentials work from inside the container. A kind kubeconfig that points to host loopback usually needs additional networking configuration. The local development setup above uses the host kubeconfig directly.

## Testing

Run the backend tests from `backend` with the virtual environment active

```bash
python -m unittest discover -s tests
```

The tests cover evidence parsing, context validation, authentication requirements, streaming and model response handling with mocked external calls.

For a live kind exercise, run from `backend`

```bash
python -m scripts.test_cluster_failures --context kind-ai-k8s
```

The script creates uniquely named temporary namespaces for CrashLoopBackOff, image pull failure, OOM and service selector mismatch scenarios. It requests deletion of those namespaces during cleanup. It needs permission to create and delete test resources and may pull container images. Use `--scenario image` to run one scenario, and `--ai` to send the synthetic evidence to a configured free OpenRouter model. Check for the named namespaces if the script is forcibly stopped.

## Security and limitations

- Run this application locally with trusted users. A signed in user can request investigations using the backend's available Kubernetes contexts. Public hosting needs per user cluster authorization and narrowly scoped Kubernetes RBAC.
- Cluster logs and event messages can contain sensitive information. Evidence is sent to OpenRouter for diagnosis, and filtering is best effort. Review the data and provider settings before using sensitive clusters.
- Network checks inspect selectors and endpoints. They do not perform active DNS probes.
- Free models can vary in availability, response time and diagnosis quality. Review suggested commands before running them.
