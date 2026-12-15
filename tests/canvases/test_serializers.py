import pytest
from canvases.models import Canvas, Edge, Node, NodeHandle
from canvases.serializers import BatchDeleteNodeSerializer, NodeSerializer


@pytest.mark.django_db
def test_batch_delete_node_serializer():
    canvas = Canvas.objects.create(title="Test Canvas")

    # Create nodes
    node_review1 = Node.objects.create(canvas=canvas, label="Review 1", status='REVIEW', pos_x=0, pos_y=0)
    node_review2 = Node.objects.create(canvas=canvas, label="Review 2", status='REVIEW', pos_x=0, pos_y=0)
    node_active = Node.objects.create(canvas=canvas, label="Active 1", status='ACTIVE', pos_x=0, pos_y=0)

    # Create edges
    # Edge between REVIEW nodes
    Edge.objects.create(canvas=canvas, source=node_review1, target=node_review2, status='ACTIVE')
    # Edge between REVIEW and ACTIVE nodes
    Edge.objects.create(canvas=canvas, source=node_review1, target=node_active, status='ACTIVE')
    # Edge between ACTIVE nodes
    edge_active = Edge.objects.create(canvas=canvas, source=node_active, target=node_active, status='ACTIVE')

    serializer = BatchDeleteNodeSerializer()
    deleted_nodes, deleted_edges = serializer.delete_nodes(canvas.id) # type: ignore

    # Assertions
    assert len(deleted_nodes) == 2
    assert set(deleted_nodes) == {node_review1.id, node_review2.id}
    assert len(deleted_edges) == 2 # The two edges involving review nodes

    # Database check
    assert Node.objects.filter(id__in=deleted_nodes).count() == 0
    assert Edge.objects.filter(id__in=deleted_edges).count() == 0
    assert Node.objects.filter(id=node_active.id).exists()
    assert Edge.objects.filter(id=edge_active.id).exists()

@pytest.mark.django_db
def test_node_serializer_with_handles():
    canvas = Canvas.objects.create(title="Test Canvas")
    node = Node.objects.create(canvas=canvas, label="Node 1", pos_x=0, pos_y=0)

    # Create handles. Note: NodeCreateSerializer automatically creates handles
    # but for unit test control we can create them manually.
    handle1 = NodeHandle.objects.create(node=node, handle_type="source", position="top")
    handle2 = NodeHandle.objects.create(node=node, handle_type="target", position="bottom")

    serializer = NodeSerializer(node)
    data = serializer.data

    data_dict = dict(data)
    assert "handles" in data_dict
    # Note: If NodeCreateSerializer ran, there might be more handles.
    # Check if handle1 and handle2 are present in the serialized handles list.
    serialized_handle_ids = [h["id"] for h in data_dict["handles"]]
    assert str(handle1.id) in serialized_handle_ids
    assert str(handle2.id) in serialized_handle_ids

@pytest.mark.django_db
def test_node_serializer_without_handles():
    canvas = Canvas.objects.create(title="Test Canvas")
    # For a completely new node, it might have handles created by post_save or serializer.
    # We create a node without automatic handle generation by directly using the model.
    node = Node.objects.create(canvas=canvas, label="Node 2", pos_x=10, pos_y=10)

    # Clear any potential handles if auto-created
    NodeHandle.objects.filter(node=node).delete()

    serializer = NodeSerializer(node)
    data = serializer.data

    data_dict = dict(data)
    assert "handles" in data_dict
    assert data_dict["handles"] == []


@pytest.mark.django_db
def test_canvas_graph_import_serializer_success():
    from canvases.serializers import CanvasGraphImportSerializer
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

    serializer = CanvasGraphImportSerializer(data=payload, context={'canvas_id': canvas.id})
    assert serializer.is_valid(), serializer.errors
    result = serializer.save()

    assert isinstance(result, dict)
    assert result.get("canvas") == canvas
    assert len(result.get("persisted_nodes", [])) == 2
    assert len(result.get("persisted_edges", [])) == 1

    # Check NodeHandles were created (8 handles per node: 2 handle types * 4 positions)
    for node in result.get("persisted_nodes", []):
        assert NodeHandle.objects.filter(node=node).count() == 8


@pytest.mark.django_db
def test_canvas_graph_import_serializer_invalid_canvas():
    import uuid
    from rest_framework.exceptions import ValidationError
    from canvases.serializers import CanvasGraphImportSerializer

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

    serializer = CanvasGraphImportSerializer(data=payload, context={'canvas_id': payload['canvas_id']})
    assert serializer.is_valid()
    with pytest.raises(ValidationError):
        serializer.save()


@pytest.mark.django_db
def test_canvas_graph_import_serializer_invalid_edge_reference():
    from rest_framework.exceptions import ValidationError
    from canvases.serializers import CanvasGraphImportSerializer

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

    serializer = CanvasGraphImportSerializer(data=payload, context={'canvas_id': canvas.id})
    assert serializer.is_valid()
    with pytest.raises(ValidationError):
        serializer.save()


@pytest.mark.django_db
def test_canvas_graph_import_serializer_edge_with_existing_node():
    from canvases.serializers import CanvasGraphImportSerializer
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

    serializer = CanvasGraphImportSerializer(data=payload, context={'canvas_id': canvas.id})
    assert serializer.is_valid(), serializer.errors
    result = serializer.save()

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
def test_canvas_graph_import_serializer_handles():
    from canvases.serializers import CanvasGraphImportSerializer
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

    serializer = CanvasGraphImportSerializer(data=payload)
    assert serializer.is_valid(), serializer.errors
    result = serializer.save()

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
def test_edge_update_serializer_endpoint_change():
    from canvases.serializers import EdgeUpdateSerializer

    canvas = Canvas.objects.create(title="Test Canvas")
    n1 = Node.objects.create(canvas=canvas, label="N1", pos_x=0, pos_y=0)
    n2 = Node.objects.create(canvas=canvas, label="N2", pos_x=0, pos_y=0)
    n3 = Node.objects.create(canvas=canvas, label="N3", pos_x=0, pos_y=0)
    edge = Edge.objects.create(canvas=canvas, source=n1, target=n2)

    serializer = EdgeUpdateSerializer(edge, data={"target": str(n3.id), "targetHandle": "h-new"}, partial=True)
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    edge.refresh_from_db()
    assert edge.target_id == n3.id
    assert edge.target_handle == "h-new"


@pytest.mark.django_db
def test_edge_update_serializer_rejects_cross_canvas_and_self_loop():
    from canvases.serializers import EdgeUpdateSerializer

    canvas = Canvas.objects.create(title="Test Canvas")
    other = Canvas.objects.create(title="Other Canvas")
    n1 = Node.objects.create(canvas=canvas, label="N1", pos_x=0, pos_y=0)
    n2 = Node.objects.create(canvas=canvas, label="N2", pos_x=0, pos_y=0)
    foreign = Node.objects.create(canvas=other, label="Foreign", pos_x=0, pos_y=0)
    edge = Edge.objects.create(canvas=canvas, source=n1, target=n2)

    serializer = EdgeUpdateSerializer(edge, data={"target": str(foreign.id)}, partial=True)
    assert not serializer.is_valid()

    serializer = EdgeUpdateSerializer(edge, data={"target": str(n1.id)}, partial=True)
    assert not serializer.is_valid()


@pytest.mark.django_db
def test_edge_update_serializer_allows_null_optional_fields():
    from canvases.serializers import EdgeUpdateSerializer

    canvas = Canvas.objects.create(title="Test Canvas")
    n1 = Node.objects.create(canvas=canvas, label="N1", pos_x=0, pos_y=0)
    n2 = Node.objects.create(canvas=canvas, label="N2", pos_x=0, pos_y=0)
    n3 = Node.objects.create(canvas=canvas, label="N3", pos_x=0, pos_y=0)
    edge = Edge.objects.create(canvas=canvas, source=n1, target=n2)

    serializer = EdgeUpdateSerializer(
        edge,
        data={"target": str(n3.id), "label": None, "evidence": None, "rationale": None},
        partial=True,
    )
    assert serializer.is_valid(), serializer.errors


@pytest.mark.django_db
def test_import_exact_duplicate_reuses_existing_node():
    from canvases.serializers import CanvasGraphImportSerializer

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
    serializer = CanvasGraphImportSerializer(data=payload)
    assert serializer.is_valid(), serializer.errors
    result = serializer.save()

    assert Node.objects.filter(canvas=canvas, label="Same").count() == 1
    existing.refresh_from_db()
    assert existing.status == "ACTIVE"
    assert (existing.pos_x, existing.pos_y) == (10, 20)
    edge = Edge.objects.get(canvas=canvas)
    assert edge.source_id == existing.id
    assert existing.id not in [n.id for n in result["persisted_nodes"]]


@pytest.mark.django_db
def test_import_same_label_different_content_creates_new_node():
    from canvases.serializers import CanvasGraphImportSerializer

    canvas = Canvas.objects.create(title="Near Dup Canvas")
    Node.objects.create(canvas=canvas, label="Same", content="Body", node_type="QUERY", pos_x=0, pos_y=0)
    payload = {
        "canvas_id": str(canvas.id),
        "nodes": [{"temp_id": "n1", "label": "Same", "content": "Different", "type": "QUERY",
                   "status": "REVIEW", "position": {"x": 0, "y": 0}}],
        "edges": [],
    }
    serializer = CanvasGraphImportSerializer(data=payload)
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    assert Node.objects.filter(canvas=canvas, label="Same").count() == 2


@pytest.mark.django_db
def test_import_batch_duplicates_create_one_node():
    from canvases.serializers import CanvasGraphImportSerializer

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
    serializer = CanvasGraphImportSerializer(data=payload)
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    assert Node.objects.filter(canvas=canvas, label="Same").count() == 1
    same = Node.objects.get(canvas=canvas, label="Same")
    assert Edge.objects.get(canvas=canvas).source_id == same.id


@pytest.mark.django_db
def test_import_duplicate_null_content_and_self_loop():
    from canvases.serializers import CanvasGraphImportSerializer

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
    serializer = CanvasGraphImportSerializer(data=payload)
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    assert Node.objects.filter(canvas=canvas, label="Same").count() == 1
    assert Edge.objects.filter(canvas=canvas).count() == 0
