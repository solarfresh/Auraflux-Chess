# Auraflux-Chess

Auraflux-Chess is the Django backend for the Auraflux canvas experience. It
owns projects, canvases, nodes, and edges, and connects frontend node actions
to Auraflux-Core agents through Auraflux-Auth's orchestrator wrapper.

## How Node Actions Flow

1. The frontend posts a node action (`actionType`) to the canvas API. The
   response carries a `sessionId` so the result can be correlated back to the
   source node.
2. Chess collects the node's 1-hop ACTIVE neighbors as read-only context,
   assembles per-agent configs, and publishes an orchestrator request
   (type `graph`).
3. Auth builds the agents and runs the Core `GraphOrchestrator`, which
   dispatches by action (QueryExplore, QueryProbe, ConceptExplore,
   ConceptProbe, and legacy single-agent actions).
4. The persistence handler stores the resulting graph and broadcasts
   `node_action_persisted` over WebSocket with `session_id` on success, empty
   result, and error alike, so the frontend can clear loading state and show
   the outcome.

## Modules

| Module | Description |
| :--- | :--- |
| `api/canvases` | Canvas, node, and edge APIs; node action request/persistence tasks. |
| `api/projects` | Project management. |
| `api/repositories` | Repository integration. |
| `api/agents` | Agent configuration and calls. |
| `api/messaging` | Event publishing between services. |
| `api/realtime` | WebSocket broadcasting. |
| `api/iam` | Identity and access. |
| `api/embeddings` | Embedding configuration. |
| `api/services` | Cross-app coordination layer and infrastructure (see below). |
| `api/core` | Django project settings and ASGI/Celery entry points. |

## File Naming Conventions

Within an app module, name files by the kind of logic they hold:

- `models.py` — Django data models; no business workflows.
- `serializers.py` — field validation and serialization; no import or
  persistence workflows.
- `views.py` — API endpoints and request handling; no reusable business
  logic.
- `urls.py` — route declarations only.
- `tasks.py` — background task entry points; delegate the work to a
  service.
- `constants.py` — constant values and shared vocabularies; no logic.
- `utils.py` — a single standalone helper function; not a home for
  multi-step workflows.
- `service.py` — complex logic that warrants a class and stays within
  the app; not request handling or field validation.

- `exceptions.py` — custom errors and exceptions (as in `api/agents`
  and `api/embeddings`); no handling logic.
- `apps.py` — Django app configuration only.

Service placement: a service that other apps call, or that coordinates
several apps, lives in the top-level `api/services/` package — that
package is the cross-app coordination layer, and it also holds
infrastructure (storage, opensearch, semaphore). Moving such a service
into one app would make the calling apps import that app and couple
them together, so `agent_service`, `embedding_service`,
`project_service`, and `repository_service` stay at the top level.
An app's own `service.py` is only for logic that does not cross app
boundaries (for example the canvases graph import service).

## Setup

Requirements: Python 3.12+, Django, Celery, and the Auraflux services
(Core, Auth) reachable through the messaging layer.

```bash
pip install -r api/requirements.txt
python api/manage.py migrate
python api/manage.py runserver
```

## Docker

The backend ships with a multi-stage `Dockerfile` (Python 3.14 slim,
`auraflux-core` installed from GitHub) with two environments sharing one
dependency stage and one compilation method (`api/setup.py`):

- **Development** (`development` target, used by `docker-compose.yml`):
  uncompiled `.py` sources, with `./api` volume-mounted for live code
  changes. Development never compiles, so no build artifacts land in the
  checkout.
- **Production** (`runtime` target, the default build): the builder stage
  compiles the API packages with Cython for source protection and speed,
  removes the compiled modules' `.py` sources inside the image, and the
  runtime image ships the `.so` extensions with no volume. Modules Django
  introspects from source stay as `.py`: `__init__.py`, `apps.py`,
  `models.py`, `settings.py`, everything under `migrations/`, and
  `manage.py`.

Because development does not compile, compilation problems are caught by
the verification entry point, which builds the production `runtime` image,
checks that compiled modules load as `.so` with their `.py` absent, and
runs the test suite against that image:

```bash
docker compose --profile verify run --rm verify
```

`docker-compose.yml` runs two development services sharing one image:

| Service | Command | Notes |
| :--- | :--- | :--- |
| `chess` | `uvicorn core.asgi:application --host 0.0.0.0 --port 8000` | API server, published as `8003:8000`. |
| `worker_chess` | `celery -A core.celery_app:celery_app worker -Q celery,chess -c 2` | Celery worker for canvas/agent tasks. |

Both development services mount `./api` for live code changes, read `docker-vars.env`
plus a local `docker-vars.override.env`, and join the external
`auraflux_network` shared with the other Auraflux services.

```bash
# 1. Create the shared network once (if it does not exist yet)
docker network create auraflux_network

# 2. Fill in docker-vars.env, and put local secrets in docker-vars.override.env

# 3. Build and start API + worker
docker compose up --build
```

Environment variables in `docker-vars.env` cover Django settings, the
PostgreSQL database, Redis/Celery, and OpenSearch. Keep real secrets in
`docker-vars.override.env`, not in the committed file.
