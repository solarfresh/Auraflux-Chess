from unittest.mock import MagicMock, patch

import pytest

from repositories.models import Repository, RepositoryFile
from services.repository_service import RepositoryService


@pytest.fixture
def mock_storage():
    return MagicMock()

@pytest.fixture
def mock_opensearch():
    return MagicMock()

@pytest.fixture
def service(mock_storage, mock_opensearch):
    return RepositoryService(file_storage=mock_storage, opensearch=mock_opensearch)

@pytest.fixture
def mock_file_record():
    file_record = MagicMock(spec=RepositoryFile)
    file_record.id = "test-file-id"
    file_record.file_path = "path/to/file.txt"
    file_record.repository = MagicMock(spec=Repository)
    file_record.delete = MagicMock()
    return file_record

@pytest.mark.django_db
def test_delete_file_happy_path(service, mock_storage, mock_opensearch, mock_file_record):
    service.delete_file(mock_file_record)

    mock_opensearch.delete_by_file_ids.assert_called_once()
    mock_storage.delete_file.assert_called_once_with(mock_file_record.file_path)
    mock_file_record.delete.assert_called_once()

@pytest.mark.django_db
def test_delete_file_opensearch_fails(service, mock_storage, mock_opensearch, mock_file_record):
    mock_opensearch.delete_by_file_ids.side_effect = Exception("OpenSearch error")

    service.delete_file(mock_file_record)

    mock_storage.delete_file.assert_called_once_with(mock_file_record.file_path)
    mock_file_record.delete.assert_called_once()

@pytest.mark.django_db
def test_delete_file_storage_fails(service, mock_storage, mock_opensearch, mock_file_record):
    mock_storage.delete_file.side_effect = Exception("Storage error")

    service.delete_file(mock_file_record)

    mock_opensearch.delete_by_file_ids.assert_called_once()
    mock_file_record.delete.assert_called_once()
