import uuid
from unittest.mock import MagicMock, patch

import pytest
from adrf.test import AsyncAPIClient
from canvases.models import Canvas, Node
from core.constants import EntityStatus


@pytest.fixture
def async_client():
    client = AsyncAPIClient()
    user = MagicMock()
    user.is_authenticated = True
    user.has_scope = MagicMock(return_value=True)
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def active_node(db):
    canvas = Canvas.objects.create(title="Test Canvas")
    node = Node.objects.create(
        canvas=canvas, label="Node 1", pos_x=0, pos_y=0,
        status=EntityStatus.ACTIVE,
    )
    return canvas, node


def action_url(canvas, node):
    return f"/api/canvases/{canvas.pk}/nodes/{node.pk}/actions/"


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_node_action_accepted_with_session_header(async_client, active_node):
    canvas, node = active_node
    with patch("canvases.views.publish_event") as publish:
        response = await async_client.post(
            action_url(canvas, node),
            {"actionType": "QueryExplore"},
            format="json",
            HTTP_X_SESSION_ID="session-123",
        )
    assert response.status_code == 202
    assert response.data["sessionId"] == "session-123"
    publish.delay.assert_called_once()
    kwargs = publish.delay.call_args.kwargs
    assert kwargs["payload"]["session_id"] == "session-123"
    assert kwargs["payload"]["action_type"] == "QueryExplore"
    assert str(kwargs["payload"]["canvas_id"]) == str(canvas.pk)
    assert str(kwargs["payload"]["node_id"]) == str(node.pk)


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_node_action_generates_session_id_without_header(async_client, active_node):
    canvas, node = active_node
    with patch("canvases.views.publish_event"):
        response = await async_client.post(
            action_url(canvas, node), {"actionType": "QueryProbe"}, format="json",
        )
    assert response.status_code == 202
    uuid.UUID(response.data["sessionId"])


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_node_action_missing_node_returns_404(async_client, active_node):
    canvas, _ = active_node
    with patch("canvases.views.publish_event") as publish:
        response = await async_client.post(
            f"/api/canvases/{canvas.pk}/nodes/{uuid.uuid4()}/actions/",
            {"actionType": "QueryExplore"},
            format="json",
        )
    assert response.status_code == 404
    assert response.data["code"] == "NODE_NOT_FOUND"
    publish.delay.assert_not_called()


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_node_action_non_active_node_returns_400(async_client, db):
    canvas = Canvas.objects.create(title="Test Canvas")
    node = Node.objects.create(
        canvas=canvas, label="Draft", pos_x=0, pos_y=0,
        status=EntityStatus.DRAFT,
    )
    with patch("canvases.views.publish_event") as publish:
        response = await async_client.post(
            action_url(canvas, node), {"actionType": "QueryExplore"}, format="json",
        )
    assert response.status_code == 400
    assert response.data["code"] == "INVALID_STATUS"
    publish.delay.assert_not_called()
