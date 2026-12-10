import logging
from typing import Optional
from services.storage import FileStorageService
from services.opensearch.service import OpenSearchService
from services.opensearch import get_opensearch_client
from repositories.models import RepositoryFile, Repository
from services.opensearch import OpenSearchSchemaFactory

logger = logging.getLogger(__name__)

class RepositoryService:
    def __init__(self, file_storage: Optional[FileStorageService] = None, opensearch: Optional[OpenSearchService] = None):
        self.file_storage = file_storage or FileStorageService()
        self.opensearch = opensearch or OpenSearchService(client=get_opensearch_client())

    def delete_file(self, file_record: RepositoryFile):
        """
        Deletes a single repository file and its associated resources.
        """
        # Delete from OpenSearch
        if file_record.repository:
            try:
                schema = OpenSearchSchemaFactory.build_delete_by_file_schema(
                    repository=file_record.repository,
                    file_ids=[str(file_record.id)]
                )
                self.opensearch.delete_by_file_ids(schema)
            except Exception as e:
                logger.warning(f"Failed to delete OpenSearch docs for file_id {file_record.id}: {str(e)}")

        # Delete physical file
        if file_record.file_path:
            try:
                self.file_storage.delete_file(file_record.file_path)
            except Exception as e:
                logger.warning(f"Failed to delete physical file from storage: {str(e)}")

        file_record.delete()

    def get_and_delete_file(self, user_id: str, repository_id: str, file_id: str):
        try:
            file_record = RepositoryFile.objects.select_related("repository").get(
                id=file_id,
                repository_id=repository_id,
                user_id=user_id
            )
        except RepositoryFile.DoesNotExist:
            return None, "File not found or permission denied."

        self.delete_file(file_record)
        return {"id": file_id}, None
