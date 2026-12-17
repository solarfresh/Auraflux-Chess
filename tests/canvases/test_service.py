import pytest
from canvases.models import Canvas, Edge, Node, NodeHandle
from canvases.serializers import CanvasGraphImportSerializer
from canvases.service import CanvasGraphImportService


def import_graph(payload):
    """Validate fields, then persist through the service class."""
    serializer = CanvasGraphImportSerializer(data=payload)
    assert serializer.is_valid(), serializer.errors
    return CanvasGraphImportService().import_graph(serializer.validated_data)


@pytest.mark.django_db
def test_canvas_graph_import_service_success():
    canvas = Canvas.objects.create(title="Import Canvas")

    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [
            {
                "temp_id": "node_a",
                "label": "Node A",
                "type": "CONCEPT",
                "position": {"x": 100, "y": 200}
            },
            {
                "temp_id": "node_b",
                "label": "Node B",
                "type": "CONCEPT",
                "position": {"x": 300, "y": 400}
            }
        ],
        "edges": [
            {
                "source": "node_a",
                "target": "node_b",
                "type": "LINK",
                "label": "Link A-B"
            }
        ]
    }

    result = import_graph(payload)

    assert isinstance(result, dict)
    assert result.get("canvas") == canvas
    assert len(result.get("persisted_nodes", [])) == 2
    assert len(result.get("persisted_edges", [])) == 1

    # Check NodeHandles were created (8 handles per node: 2 handle types * 4 positions)
    for node in result.get("persisted_nodes", []):
        assert NodeHandle.objects.filter(node=node).count() == 8

@pytest.mark.django_db
def test_canvas_graph_import_service_invalid_canvas():
    import uuid
    from canvases.exceptions import CanvasGraphImportError
    
    payload = {
        "canvas_id": str(uuid.uuid4()),
        "nodes": [
            {
                "temp_id": "node_a",
                "label": "Node A",
                "type": "CONCEPT",
                "position": {"x": 0, "y": 0}
            }
        ]
    }

    with pytest.raises(CanvasGraphImportError):
        import_graph(payload)

@pytest.mark.django_db
def test_canvas_graph_import_service_invalid_edge_reference():
    from canvases.exceptions import CanvasGraphImportError
    
    canvas = Canvas.objects.create(title="Import Canvas 2")
    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [
            {
                "temp_id": "node_a",
                "label": "Node A",
                "type": "CONCEPT",
                "position": {"x": 0, "y": 0}
            }
        ],
        "edges": [
            {
                "source": "node_a",
                "target": "non_existent_node",
                "type": "LINK"
            }
        ]
    }

    with pytest.raises(CanvasGraphImportError):
        import_graph(payload)

@pytest.mark.django_db
def test_canvas_graph_import_service_edge_with_existing_node():
    canvas = Canvas.objects.create(title="Existing Canvas")

    # Pre-create an existing node in the canvas
    existing_node = Node.objects.create(
        canvas=canvas,
        label="Existing Node",
        node_type="CONCEPT",
        pos_x=0.0,
        pos_y=0.0
    )

    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [
            {
                "temp_id": "node_new",
                "label": "New Node",
                "type": "CONCEPT",
                "position": {"x": 100, "y": 100}
            }
        ],
        "edges": [
            {
                "source": str(existing_node.id),
                "target": "node_new",
                "type": "LINK",
                "label": "Existing to New"
            }
        ]
    }

    result = import_graph(payload)

    assert isinstance(result, dict)
    assert len(result.get("persisted_nodes", [])) == 1
    assert len(result.get("persisted_edges", [])) == 1
    edges = result.get("persisted_edges")
    assert edges is not None
    assert len(edges) == 1
    edge = edges[0]
    assert edge.source == existing_node
    assert edge.target.label == "New Node"

@pytest.mark.django_db
def test_canvas_graph_import_service_handles():
    canvas = Canvas.objects.create(title="Import Canvas with Handles")

    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [
            {
                "temp_id": "node_a",
                "label": "Node A",
                "type": "CONCEPT",
                "position": {"x": 100, "y": 200}
            },
            {
                "temp_id": "node_b",
                "label": "Node B",
                "type": "CONCEPT",
                "position": {"x": 300, "y": 400}
            }
        ],
        "edges": [
            {
                "source": "node_a",
                "target": "node_b",
                "type": "LINK",
                "label": "Link A to B"
            }
        ]
    }

    result = import_graph(payload)

    assert isinstance(result, dict)
    edges = result.get("persisted_edges")
    assert edges is not None
    assert len(edges) == 1
    edge = edges[0]
    assert edge.source_handle is not None
    assert edge.target_handle is not None

    # Verify handles exist on the respective nodes
    source_handle = NodeHandle.objects.get(id=edge.source_handle)
    target_handle = NodeHandle.objects.get(id=edge.target_handle)
    assert source_handle.node == edge.source
    assert target_handle.node == edge.target

@pytest.mark.django_db
def test_import_exact_duplicate_reuses_existing_node():
    
    canvas = Canvas.objects.create(title="Dup Canvas")
    existing = Node.objects.create(
        canvas=canvas, label="Same", content="Body", node_type="QUERY",
        status="ACTIVE", pos_x=10, pos_y=20,
    )
    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [
            {"temp_id": "copy", "label": "Same", "content": "Body", "type": "QUERY",
             "status": "REVIEW", "position": {"x": 0, "y": 0}},
            {"temp_id": "new", "label": "New", "content": "Other", "type": "CONCEPT",
             "status": "REVIEW", "position": {"x": 100, "y": 100}},
        ],
        "edges": [{"source": "copy", "target": "new", "type": "REF"}],
    }
    result = import_graph(payload)

    assert Node.objects.filter(canvas=canvas, label="Same").count() == 1
    existing.refresh_from_db()
    assert existing.status == "ACTIVE"
    assert (existing.pos_x, existing.pos_y) == (10, 20)
    edge = Edge.objects.get(canvas=canvas)
    assert edge.source_id == existing.id
    assert existing.id not in [n.id for n in result["persisted_nodes"]]

@pytest.mark.django_db
def test_import_same_label_different_content_creates_new_node():
    
    canvas = Canvas.objects.create(title="Near Dup Canvas")
    Node.objects.create(canvas=canvas, label="Same", content="Body", node_type="QUERY", pos_x=0, pos_y=0)
    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [{"temp_id": "n1", "label": "Same", "content": "Different", "type": "QUERY",
                   "status": "REVIEW", "position": {"x": 0, "y": 0}}],
        "edges": [],
    }
    import_graph(payload)
    assert Node.objects.filter(canvas=canvas, label="Same").count() == 2

@pytest.mark.django_db
def test_import_batch_duplicates_create_one_node():
    
    canvas = Canvas.objects.create(title="Batch Dup Canvas")
    node_payload = {"label": "Same", "content": "Body", "type": "CONCEPT",
                    "status": "REVIEW", "position": {"x": 0, "y": 0}}
    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [dict(node_payload, temp_id="a"), dict(node_payload, temp_id="b"),
                  {"temp_id": "c", "label": "Other", "content": "X", "type": "QUERY",
                   "status": "REVIEW", "position": {"x": 50, "y": 50}}],
        "edges": [{"source": "b", "target": "c", "type": "REF"}],
    }
    import_graph(payload)
    assert Node.objects.filter(canvas=canvas, label="Same").count() == 1
    same = Node.objects.get(canvas=canvas, label="Same")
    assert Edge.objects.get(canvas=canvas).source_id == same.id

@pytest.mark.django_db
def test_import_duplicate_null_content_and_self_loop():
    
    canvas = Canvas.objects.create(title="Null Content Canvas")
    existing = Node.objects.create(
        canvas=canvas, label="Same", content=None, node_type="QUERY", pos_x=0, pos_y=0,
    )
    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [{"temp_id": "copy", "label": "Same", "content": "", "type": "QUERY",
                   "status": "REVIEW", "position": {"x": 0, "y": 0}}],
        "edges": [{"source": "copy", "target": str(existing.id), "type": "REF"}],
    }
    import_graph(payload)
    assert Node.objects.filter(canvas=canvas, label="Same").count() == 1
    assert Edge.objects.filter(canvas=canvas).count() == 0
