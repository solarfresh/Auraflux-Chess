from unittest.mock import MagicMock

import pytest
from canvases.models import Canvas
from projects.models import Project
from repositories.models import Repository, RepositoryFile
from services.project_service import ProjectDeletionService


@pytest.mark.django_db
def test_delete_project_happy_path():
    # Setup
    repo_service = MagicMock()
    service = ProjectDeletionService(repository_service=repo_service)

    # Create project structure
    project = Project.objects.create(name="Test Project")
    repo = Repository.objects.create(name="Test Repo")
    project.repository = repo
    project.save()
    file_record = RepositoryFile.objects.create(repository=repo, file_name="test.txt", file_size="10kb")
    canvas = Canvas.objects.create(title="Test Canvas")
    project.canvas = canvas
    project.save()

    # Execution
    service.delete_project(project)

    # Assertions
    assert not Project.objects.filter(id=project.id).exists()
    assert not Repository.objects.filter(id=repo.id).exists()
    assert not RepositoryFile.objects.filter(id=file_record.id).exists()
    assert not Canvas.objects.filter(id=canvas.id).exists()

    # Verify mock call
    repo_service.delete_file.assert_called_once_with(file_record)
