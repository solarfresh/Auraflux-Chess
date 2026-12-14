import json
import uuid
from unittest.mock import patch

import pytest
from canvases.models import Canvas, Node
from core.constants import EntityStatus


@pytest.fixture
def active_node(db):
    canvas = Canvas.objects.create(title="Test Canvas")
    node = Node.objects.create(
        canvas=canvas, label="Node 1", pos_x=0, pos_y=0,
        status=EntityStatus.ACTIVE,
    )
    return canvas, node


async def post_action(client, url, action_type, **headers):
    # AsyncAPIClient.post resolves to Django's AsyncClient.post, which
    # re-encodes the body as multipart; generic() preserves content type.
    return await client.post(
        url,
        data=json.dumps({"actionType": action_type}),
        content_type="application/json",
        headers={"Content-Type": "application/json"},
        **headers,
    )


def action_url(canvas, node):
    return f"/api/canvases/{canvas.pk}/nodes/{node.pk}/actions/"


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_node_action_accepted_with_session_header(authenticated_api_client, active_node):
    canvas, node = active_node
    with patch("canvases.views.publish_event") as publish:
        response = await post_action(
            authenticated_api_client, action_url(canvas, node),
            "QueryExplore", HTTP_X_SESSION_ID="session-123",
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
async def test_node_action_generates_session_id_without_header(authenticated_api_client, active_node):
    canvas, node = active_node
    with patch("canvases.views.publish_event"):
        response = await post_action(
            authenticated_api_client, action_url(canvas, node), "QueryProbe",
        )
    assert response.status_code == 202
    uuid.UUID(response.data["sessionId"])


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_node_action_missing_node_returns_404(authenticated_api_client, active_node):
    canvas, _ = active_node
    with patch("canvases.views.publish_event") as publish:
        response = await post_action(
            authenticated_api_client,
            f"/api/canvases/{canvas.pk}/nodes/{uuid.uuid4()}/actions/",
            "QueryExplore",
        )
    assert response.status_code == 404
    assert response.data["code"] == "NODE_NOT_FOUND"
    publish.delay.assert_not_called()


@pytest.fixture
def draft_node(db):
    canvas = Canvas.objects.create(title="Test Canvas")
    node = Node.objects.create(
        canvas=canvas, label="Draft", pos_x=0, pos_y=0,
        status=EntityStatus.DRAFT,
    )
    return canvas, node


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_node_action_non_active_node_returns_400(authenticated_api_client, draft_node):
    canvas, node = draft_node
    with patch("canvases.views.publish_event") as publish:
        response = await post_action(
            authenticated_api_client, action_url(canvas, node), "QueryExplore",
        )
    assert response.status_code == 400
    assert response.data["code"] == "INVALID_STATUS"
    publish.delay.assert_not_called()


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_node_action_without_scope_is_denied(active_node):
    from unittest.mock import MagicMock

    from adrf.test import AsyncAPIClient

    canvas, node = active_node
    client = AsyncAPIClient()
    user = MagicMock()
    user.is_authenticated = True
    user.has_scope = MagicMock(return_value=False)
    client.force_authenticate(user=user)
    with patch("canvases.views.publish_event") as publish:
        response = await post_action(
            client, action_url(canvas, node), "QueryExplore",
        )
    assert response.status_code == 403
    publish.delay.assert_not_called()
