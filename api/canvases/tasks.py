import json
import logging
from uuid import UUID

from canvases.models import Node
from canvases.serializers import (CanvasGraphImportSerializer, EdgeSerializer,
                                  NodeSerializer)
from canvases.service import CanvasGraphImportService
from core.celery_app import celery_app
from core.constants import EntityStatus, ProcessStatus
from messaging.constants import (NodeActionPersistence, NodeActionRequest,
                                 OrchestratorRequest)
from messaging.tasks import publish_event
from realtime.constants import RealtimeEventType
from realtime.utils import send_ws_notification
from services.agent_service import AgentConfigService

logger = logging.getLogger(__name__)


def _notify_node_action_persisted(user_id, payload: dict):
    """Send a node action result only to the user who triggered it.

    There is deliberately no fallback to a global broadcast: without a
    usable user_id the result is not sent at all, and the error is logged.
    """
    try:
        recipient_id = UUID(str(user_id))
    except (TypeError, ValueError, AttributeError):
        logger.error(
            "Missing or invalid user_id in NodeActionPersistence payload; "
            "node action result not sent"
        )
        return
    send_ws_notification(
        recipient_id,
        RealtimeEventType.NODE_ACTION_PERSISTED,
        payload,
    )


@celery_app.task(name=NodeActionRequest.name, ignore_result=True)
def handle_node_action_request(event_type: str, payload: dict):
    node_id = payload.get('node_id')
    canvas_id = payload.get('canvas_id')
    action_type = payload.get('action_type')
    session_id = payload.get('session_id')
    user_id = payload.get('user_id')

    if action_type is None:
        logger.error("Missing action_type in NodeActionRequest payload")
        return

    task_id = handle_node_action_request.request.id
    logger.info("Task %s: Handling node action request for node %s on canvas %s with action type %s.", task_id, node_id, canvas_id, action_type)

    try:
        node = Node.objects.get(id=node_id, canvas_id=canvas_id)
    except Node.DoesNotExist:
        logger.error(f"Node {node_id} not found on canvas {canvas_id}")
        return

    # Collect 1-hop neighbor nodes with ACTIVE status as nearby_context
    incoming_nodes = [edge.source for edge in node.incoming_edges.filter(source__status=EntityStatus.ACTIVE)]  # type: ignore
    outgoing_nodes = [edge.target for edge in node.outgoing_edges.filter(target__status=EntityStatus.ACTIVE)]  # type: ignore
    neighbor_nodes = list(set(incoming_nodes + outgoing_nodes))

    if not neighbor_nodes:
        nearby_context = "None (no 1-hop neighbors)"
    else:
        nearby_context_lines = []
        for neighbor in neighbor_nodes:
            nearby_context_lines.append(f"- [{neighbor.node_type}] {neighbor.label}: {neighbor.content}")
        nearby_context = "\n".join(nearby_context_lines)

    # TODO: manage action->agents mapping in DB instead of hardcoding here.
    # configs: one group per agent; Chess owns AgentConfig info
    action_agents = {
        "QueryExplore": ["QueryExploreAgent", "GraphAgent"],
        "QueryProbe": ["QueryProbeAgent", "GraphAgent"],
        "ConceptProbe": ["ConceptProbeAgent", "GraphAgent"],
        "ConceptExplore": ["ConceptExploreAgent", "GraphAgent"],
    }
    agent_names = action_agents.get(action_type, [action_type])
    configs = {}
    for agent_name in agent_names:
        agent_config = AgentConfigService.get_agent_config(agent_name)
        configs[agent_name] = {
            "model": agent_config.model,
            "provider": agent_config.provider,
            "lang": agent_config.lang
        }

    payload = {
        "type": "graph",
        "configs": configs,
        "payload": {
            "action_type": action_type,
            "source_node": {
                "id": str(node.id),
                "label": node.label,
                "type": node.node_type,
                "content": node.content
            },
            "nearby_context": nearby_context
        },
        "next_event_type": NodeActionPersistence.name,
        "next_event_payload": {
            "canvas_id": canvas_id,
            "session_id": session_id,
            "user_id": user_id
        },
        "next_event_queue": NodeActionPersistence.queue
    }

    publish_event.delay(
        event_type=OrchestratorRequest.name,
        payload=payload,
        queue=OrchestratorRequest.queue
    )


@celery_app.task(name=NodeActionPersistence.name, ignore_result=True)
def handle_node_action_persistence(event_type: str, payload: dict):
    canvas_id = payload.get('canvas_id')
    session_id = payload.get('session_id')
    user_id = payload.get('user_id')
    orchestrator_output = payload.get('orchestrator_output')

    if not canvas_id:
        logger.error("Missing canvas_id in NodeActionPersistence payload")
        return

    task_id = handle_node_action_persistence.request.id
    logger.info("Task %s: Handling node action persistence for canvas %s with session %s.", task_id, canvas_id, session_id)

    if not orchestrator_output:
        logger.info("No orchestrator output to persist for canvas %s", canvas_id)
        _notify_node_action_persisted(user_id, {
            "status": ProcessStatus.SUCCESS.value.lower(),
            "payload": {
                "canvas_id": str(canvas_id),
                "sessionId": session_id,
                "persisted_nodes": [],
                "persisted_edges": []
            }
        })
        return

    if isinstance(orchestrator_output, str):
        try:
            orchestrator_output = json.loads(orchestrator_output)
        except ValueError:
            logger.error("Failed to parse orchestrator_output for canvas %s", canvas_id)
            orchestrator_output = {}

    nodes_data = orchestrator_output.get('nodes', {})
    edges_data = orchestrator_output.get('edges', [])

    if isinstance(nodes_data, dict):
        nodes_data = list(nodes_data.values())

    formatted_nodes = []
    for n_data in nodes_data:
        temp_id = n_data.get('id')
        formatted_nodes.append({
            "temp_id": str(temp_id) if temp_id else None,
            "label": n_data.get('label', 'Untitled'),
            "type": n_data.get('type', 'CONCEPT'),
            "position": n_data.get("position") or {"x": 0.0, "y": 0.0},
            "content": n_data.get('content', ''),
            "status": 'REVIEW',
            "rationale": n_data.get('rationale', '')
        })

    formatted_edges = []
    for e_data in edges_data:
        formatted_edges.append({
            "source": str(e_data.get('source')),
            "target": str(e_data.get('target')),
            "type": e_data.get('type', 'LINK'),
            "weight": e_data.get('weight', 1.0),
            "label": e_data.get('label', ''),
            "status": 'REVIEW',
            "evidence": e_data.get('evidence', ''),
            "rationale": e_data.get('rationale', ''),
            "metadata": e_data.get('metadata', {}),
            "sourceHandle": e_data.get('source_handle'),
            "targetHandle": e_data.get('target_handle')
        })

    import_payload = {
        "canvas_id": str(canvas_id),
        "nodes": formatted_nodes,
        "edges": formatted_edges
    }

    try:
        serializer = CanvasGraphImportSerializer(data=import_payload)
        if not serializer.is_valid():
            raise ValueError(f"Invalid import payload: {serializer.errors}")

        result = CanvasGraphImportService().import_graph(serializer.validated_data)
        persisted_nodes = NodeSerializer(result["persisted_nodes"], many=True).data
        persisted_edges = EdgeSerializer(result["persisted_edges"], many=True).data

        logger.info(f"Successfully persisted {len(persisted_nodes)} nodes and {len(persisted_edges)} edges for canvas {canvas_id}")

        _notify_node_action_persisted(user_id, {
            "status": ProcessStatus.SUCCESS.value.lower(),
            "payload": {
                "canvas_id": str(canvas_id),
                "sessionId": session_id,
                "persisted_nodes": persisted_nodes,
                "persisted_edges": persisted_edges
            }
        })

    except Exception as e:
        logger.error(f"Failed to persist node action output for canvas {canvas_id}: {str(e)}")

        _notify_node_action_persisted(user_id, {
            "status": ProcessStatus.ERROR.value.lower(),
            "payload": {
                "error": str(e),
                "canvas_id": str(canvas_id),
                "sessionId": session_id
            }
        })
        raise
