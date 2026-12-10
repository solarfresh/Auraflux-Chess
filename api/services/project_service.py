import logging
from typing import Optional
from django.db import transaction
from services.repository_service import RepositoryService
from repositories.models import RepositoryFile
from canvases.models import Canvas

logger = logging.getLogger(__name__)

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
