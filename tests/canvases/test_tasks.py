import pytest
from unittest.mock import patch
from canvases.models import Canvas, Node
from canvases.tasks import (handle_node_action_persistence,
                            handle_node_action_request)
from messaging.constants import NodeActionPersistence, OrchestratorRequest

@pytest.mark.django_db
@patch("messaging.tasks.publish_event.delay")
def test_handle_node_action_request_success(mock_publish_delay):
    # Setup Canvas and Node
    canvas = Canvas.objects.create(title="Test Canvas")
    node = Node.objects.create(
        canvas=canvas,
        label="Test Node",
        node_type="llm",
        content="Hello world",
        pos_x=0.0,
        pos_y=0.0
    )

    payload = {
        "canvas_id": str(canvas.id),
        "node_id": str(node.id),
        "action_type": "DecompositionAgent",
        "session_id": "sess-123"
    }

    handle_node_action_request("NodeActionRequest", payload)

    mock_publish_delay.assert_called_once()
    called_args = mock_publish_delay.call_args[1]

    assert called_args["event_type"] == OrchestratorRequest.name
    assert called_args["queue"] == OrchestratorRequest.queue

    published_payload = called_args["payload"]
    assert published_payload["type"] == "graph"
    assert set(published_payload["configs"]) == {"DecompositionAgent"}
    assert published_payload["payload"]["action_type"] == "DecompositionAgent"
    assert published_payload["payload"]["source_node"]["id"] == str(node.id)
    assert published_payload["payload"]["source_node"]["label"] == "Test Node"
    assert published_payload["payload"]["source_node"]["type"] == "llm"
    assert published_payload["payload"]["source_node"]["content"] == "Hello world"
    assert published_payload["next_event_type"] == NodeActionPersistence.name
    assert published_payload["next_event_payload"]["canvas_id"] == str(canvas.id)
    assert published_payload["next_event_payload"]["session_id"] == "sess-123"

@pytest.mark.django_db
@patch("messaging.tasks.publish_event.delay")
def test_handle_node_action_request_node_not_found(mock_publish_delay):
    canvas = Canvas.objects.create(title="Test Canvas")

    payload = {
        "canvas_id": str(canvas.id),
        "node_id": "00000000-0000-0000-0000-000000000000",
        "action_type": "DecompositionAgent",
        "session_id": "sess-123"
    }

    # Should not raise exception, should handle Node.DoesNotExist and log error
    handle_node_action_request("NodeActionRequest", payload)

    mock_publish_delay.assert_not_called()


@pytest.mark.django_db
@patch("canvases.tasks.broadcast_event")
def test_persistence_none_output_broadcasts_empty(mock_broadcast):
    canvas = Canvas.objects.create(title="Test Canvas")
    handle_node_action_persistence("NodeActionPersistence", {
        "canvas_id": str(canvas.id),
        "session_id": "sess-123",
        "orchestrator_output": None,
    })
    mock_broadcast.assert_called_once()
    payload = mock_broadcast.call_args[1]["payload"]["payload"]
    assert payload["persisted_nodes"] == []
    assert payload["persisted_edges"] == []


@pytest.mark.django_db
@patch("canvases.tasks.CanvasGraphImportSerializer", side_effect=Exception("import failed"))
@patch("canvases.tasks.broadcast_event")
def test_persistence_error_broadcasts_session_id_key(mock_broadcast, mock_serializer):
    canvas = Canvas.objects.create(title="Test Canvas")
    with pytest.raises(Exception, match="import failed"):
        handle_node_action_persistence("NodeActionPersistence", {
            "canvas_id": str(canvas.id),
            "session_id": "sess-123",
            "orchestrator_output": {"nodes": {}, "edges": []},
        })
    mock_broadcast.assert_called_once()
    payload = mock_broadcast.call_args[1]["payload"]["payload"]
    assert payload["canvas_id"] == str(canvas.id)
    assert payload["sessionId"] == "sess-123"
    assert payload["error"] == "import failed"


@pytest.mark.django_db
@patch("canvases.tasks.broadcast_event")
def test_persistence_string_output_is_parsed(mock_broadcast):
    canvas = Canvas.objects.create(title="Test Canvas")
    handle_node_action_persistence("NodeActionPersistence", {
        "canvas_id": str(canvas.id),
        "session_id": "sess-123",
        "orchestrator_output": '{"nodes": {}, "edges": []}',
    })
    mock_broadcast.assert_called_once()
