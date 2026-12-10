import logging
from typing import Optional

from django.db import transaction
from canvases.models import Canvas
from projects.models import Project
from repositories.models import Repository, RepositoryFile
from services.repository_service import RepositoryService

logger = logging.getLogger(__name__)


class ProjectCreationService:
    def create_project(self, validated_data: dict, user_id: str) -> Project:
        """
        Create a project along with automatically generated Canvas and Repository.
        Ensures atomicity via transaction.atomic().
        """
        with transaction.atomic():
            # 1. Create Canvas if not provided
            canvas = validated_data.get('canvas')
            if not canvas:
                canvas_title = f"{validated_data.get('name', 'Project')} Canvas"
                canvas = Canvas.objects.create(title=canvas_title)

            # 2. Create Repository if not provided
            repository = validated_data.get('repository')
            if not repository:
                repo_name = f"{validated_data.get('name', 'Project')}-repo"
                repository = Repository.objects.create(name=repo_name)

            # 3. Create Project
            validated_data['canvas'] = canvas
            validated_data['repository'] = repository
            validated_data['user_id'] = user_id

            project = Project.objects.create(**validated_data)
            logger.info(f"Project {project.id} created successfully with Canvas {canvas.id} and Repository {repository.id}.")
            return project


class ProjectDeletionService:
    def __init__(self, repository_service: Optional[RepositoryService] = None):
        self.repository_service = repository_service or RepositoryService()

    def delete_project(self, project):
        """
        Delete project and its associated resources.
        """
        with transaction.atomic():
            # 1. Cleanup associated resources (Repository, Canvas)

            # Repository cleanup
            if project.repository:
                repo = project.repository
                # Cleanup files within the repository
                files = RepositoryFile.objects.filter(repository=repo)
                for file_record in files:
                    try:
                        self.repository_service.delete_file(file_record)
                    except Exception as e:
                        logger.error(f"Failed to cleanup file {file_record.id}: {str(e)}")

                repo.delete()

            # Canvas cleanup
            if project.canvas:
                canvas = project.canvas
                canvas.delete()

            # 2. Delete project instance
            project.delete()

        logger.info(f"Project {project.id} deleted successfully.")
