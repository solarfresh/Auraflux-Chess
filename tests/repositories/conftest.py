import json
import uuid

import pytest
from core.constants import ProcessStatus
from repositories.models import RepositoryFile, SupportedFileType


@pytest.fixture
def create_project():
    """Mock project fixture."""
    from projects.models import Project
    return Project.objects.create(name="Test Project")


@pytest.fixture
def create_repository_file(db, create_project):
    """
    Creates a complete RepositoryFile database entry backed by an existing Project.
    """
    from repositories.models import Repository
    repository = Repository.objects.create(name="Test Repo", description="Test Description")
    return RepositoryFile.objects.create(
        file_name="test_concept_document.pdf",
        file_size="1.2 MB",
        file_type=SupportedFileType.PDF,
        status=ProcessStatus.PROCESSING,
        repository=repository,
        user_id=uuid.uuid4()
    )

@pytest.fixture
def valid_agent_output():
    """
    Provides a valid LLM agent JSON output payload for alignment and concept.
    """
    agent_data = {
        "alignment": {
            "targetQuestion": "What is concept synthesis?"
        },
        "concept": {
            "title": "Concept Synthesis",
            "description": "Synthesizing key insights from multiple chunks."
        }
    }
    return json.dumps(agent_data)

@pytest.fixture
def valid_chunk_payload(create_repository_file):
    """
    Provides a valid JSON string payload matching all required fields of StandardChunk.
    """
    chunk_data = {
        "id": str(uuid.uuid4()),
        "fileId": str(create_repository_file.id),
        "evidence": {
            "excerptText": "This section outlines the non-negotiable compliance rules for cloud storage.",
            "location": "Page 1, Section 2"
        }
    }
    return json.dumps(chunk_data)
