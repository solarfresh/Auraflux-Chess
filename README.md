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

## Setup

Requirements: Python 3.12+, Django, Celery, and the Auraflux services
(Core, Auth) reachable through the messaging layer.

```bash
pip install -r api/requirements.txt
python api/manage.py migrate
python api/manage.py runserver
```
