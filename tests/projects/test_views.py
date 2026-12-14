import uuid
from unittest.mock import MagicMock

import pytest
from adrf.test import AsyncAPIClient


def client_with_scope(granted):
    client = AsyncAPIClient()
    user = MagicMock()
    user.is_authenticated = True
    user.id = uuid.uuid4()
    user.has_scope = MagicMock(side_effect=lambda scope: granted and scope.startswith("chess:"))
    client.force_authenticate(user=user)
    return client


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_project_list_allowed_with_chess_scope():
    response = await client_with_scope(True).get("/api/projects/")
    assert response.status_code == 200


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_project_list_denied_without_scope():
    response = await client_with_scope(False).get("/api/projects/")
    assert response.status_code == 403


@pytest.mark.django_db(transaction=True)
@pytest.mark.asyncio
async def test_repository_files_denied_without_scope():
    response = await client_with_scope(False).get("/api/repositories/repo-1/files/")
    assert response.status_code == 403
