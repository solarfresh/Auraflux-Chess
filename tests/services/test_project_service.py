from unittest.mock import MagicMock

import pytest
from django.db import transaction
from canvases.models import Canvas
from projects.models import Project
from repositories.models import Repository, RepositoryFile
from services.project_service import ProjectCreationService, ProjectDeletionService


@pytest.mark.django_db
def test_create_project_with_resources():
    # Setup
    service = ProjectCreationService()
    user_id = "550e8400-e29b-41d4-a716-446655440000"
    validated_data = {"name": "Auraflux Test Project"}

    # Execution
    project = service.create_project(validated_data, user_id)

    # Assertions
    assert project.id is not None
    assert project.canvas is not None
    assert project.repository is not None
    assert project.name == "Auraflux Test Project"

    # Verify resources exist in DB
    assert Canvas.objects.filter(id=project.canvas.id).exists()
    assert Repository.objects.filter(id=project.repository.id).exists()


@pytest.mark.django_db
def test_project_creation_rollback_on_failure():
    # Setup
    service = ProjectCreationService()
    user_id = "550e8400-e29b-41d4-a716-446655440000"

    from unittest.mock import patch
    with patch('projects.models.Project.objects.create', side_effect=Exception("DB Error")):
        # Execution
        with pytest.raises(Exception, match="DB Error"):
            service.create_project({"name": "Fail Project"}, user_id)

    # Assertions: Should have rolled back
    assert Canvas.objects.count() == 0
    assert Repository.objects.count() == 0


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
