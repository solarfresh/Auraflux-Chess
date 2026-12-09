import logging

from adrf.views import APIView
from asgiref.sync import sync_to_async
from core.constants import ProcessStatus
from core.utils import get_serialized_data, instance_to_data
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from iam.permissions import HasRequiredScope
from messaging.constants import ProcessRepositoryFile
from messaging.tasks import publish_event
from repositories.models import RepositoryFile, SupportedFileType
from repositories.serializers import RepositoryFileSerializer
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from services.opensearch import (OpenSearchSchemaFactory, OpenSearchService,
                                 get_opensearch_client)
from services.storage import FileStorageService

logger = logging.getLogger(__name__)


class RepositoryFileView(APIView):
    """
    API view for uploading document files into the repository and triggering
    background processing (parsing, chunking, and embedding).
    """

    parser_classes = [MultiPartParser, FormParser]
    MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024

    permission_classes = [HasRequiredScope]

    def get_permissions(self):
        if self.request.method == 'GET':
            self.required_scope = 'mull:read'
        elif self.request.method == 'POST':
            self.required_scope = 'mull:write'

    async def get(self, request, repository_id, *args, **kwargs):
        user = request.user

        query = {'user_id': user.id, 'repository_id': repository_id}
        data = await sync_to_async(get_serialized_data)(
            query,
            RepositoryFile,
            RepositoryFileSerializer,
            prefetch_related=['chunks'],
            many=True
        )
        return Response(data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Upload a document file",
        description="Uploads a document (PDF, DOCX, TXT, CSV), registers a RepositoryFile entry, and triggers chunk processing.",
        request={
            'multipart/form-data': {
                'type': 'object',
                'properties': {
                    'file': {
                        'type': 'string',
                        'format': 'binary',
                        'description': 'Single file to upload'
                    },
                    'files': {
                        'type': 'array',
                        'items': {'type': 'string', 'format': 'binary'},
                        'description': 'Multiple files to upload'
                    }
                }
            }
        },
        responses={202: RepositoryFileSerializer, 400: OpenApiTypes.OBJECT}
    )
    async def post(self, request, repository_id, *args, **kwargs):
        user = request.user
        uploaded_files = request.FILES.getlist('files') or request.FILES.getlist('file')

        if not uploaded_files:
            single_file = request.FILES.get('file')
            if single_file:
                uploaded_files = [single_file]

        if not uploaded_files:
            return Response(
                {"error": "No files or file was provided in the request."},
                status=status.HTTP_400_BAD_REQUEST
            )

        storage_service = FileStorageService()
        successful_records = []
        failed_files = []

        valid_types = [choice[0] for choice in SupportedFileType.choices]
        for uploaded_file in uploaded_files:
            filename = uploaded_file.name

            is_valid, error_msg = self._validate_file(uploaded_file, valid_types)
            if not is_valid:
                failed_files.append({"file_name": filename, "reason": error_msg})
                continue

            try:
                file_record = await sync_to_async(self._save_single_file_record)(
                    uploaded_file=uploaded_file,
                    repository_id=repository_id,
                    user_id=str(user.id),
                    storage_service=storage_service
                )

                publish_event.delay(
                    event_type=ProcessRepositoryFile.name,
                    payload={
                        'file_id': str(file_record.id),
                    },
                    queue=ProcessRepositoryFile.queue
                )
                successful_records.append(file_record)
            except Exception as e:
                failed_files.append({"file_name": filename, "reason": f"Internal error during save: {str(e)}"})

        response_data = {
            "successCount": len(successful_records),
            "failedCount": len(failed_files),
            "successfulFiles": await sync_to_async(instance_to_data)(successful_records, RepositoryFileSerializer, many=True),
            "failedFiles": failed_files
        }

        response_status = status.HTTP_202_ACCEPTED if successful_records else status.HTTP_400_BAD_REQUEST
        return Response(response_data, status=response_status)

    def _validate_file(self, uploaded_file, valid_types) -> tuple[bool, str | None]:
        filename = uploaded_file.name

        if uploaded_file.size > self.MAX_FILE_SIZE_BYTES:
            max_mb = self.MAX_FILE_SIZE_BYTES // (1024 * 1024)
            return False, f"File size exceeds limit ({max_mb} MB)."

        ext = filename.split('.')[-1].lower() if '.' in filename else ''
        if ext not in valid_types:
            return False, f"Unsupported file type '.{ext}'."

        return True, None

    def _save_single_file_record(
        self,
        uploaded_file,
        user_id: str,
        repository_id: str,
        storage_service: FileStorageService
    ) -> RepositoryFile:
        filename = uploaded_file.name
        ext = filename.split('.')[-1].lower()
        human_readable_size = self._format_file_size(uploaded_file.size)

        with transaction.atomic():
            file_record = RepositoryFile.objects.create(
                user_id=user_id,
                repository_id=repository_id,
                file_name=filename,
                file_size=human_readable_size,
                file_type=ext,
                status=ProcessStatus.QUEUED
            )

            file_path, storage_type = storage_service.save_file(
                uploaded_file=uploaded_file,
                folder_prefix=f'repositories/{repository_id}',
            )
            file_record.file_path = file_path
            file_record.storage_type = storage_type
            file_record.save(update_fields=['file_path', 'storage_type'])

        return file_record

    @staticmethod
    def _format_file_size(size_in_bytes: int) -> str:
        """Helper function to format bytes to human-readable file size."""
        size: float = float(size_in_bytes)
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"

            size /= 1024.0

        return f"{size:.1f} TB"


class RepositoryFileDetailView(APIView):
    """
    API view for retrieving, updating, or deleting a specific repository file.
    """
    permission_classes = [HasRequiredScope]

    def get_permissions(self):
        if self.request.method == 'GET':
            self.required_scope = 'mull:read'
        elif self.request.method in ['PUT', 'PATCH', 'DELETE']:
            self.required_scope = 'mull:write'

    async def delete(self, request, repository_id, file_id, *args, **kwargs):
        user = request.user

        file_info, error_msg = await sync_to_async(self._get_and_delete_file)(
            user_id=str(user.id),
            repository_id=repository_id,
            file_id=file_id
        )

        if error_msg or not file_info:
            return Response(
                {"error": error_msg or "File not found or permission denied."},
                status=status.HTTP_404_NOT_FOUND
            )

        if file_info["repository"]:
            try:
                await sync_to_async(self._delete_opensearch_docs)(file_info["repository"], file_id)
            except Exception as e:
                logger.warning(f"Failed to delete OpenSearch docs for file_id {file_id}: {str(e)}")

        if file_info["file_path"]:
            try:
                storage_service = FileStorageService()
                await sync_to_async(storage_service.delete_file)(file_info["file_path"])
            except Exception as e:
                logger.warning(f"Failed to delete physical file from storage: {str(e)}")

        return Response(
            {"message": "File deleted successfully.", "id": file_id},
            status=status.HTTP_200_OK
        )

    def _get_and_delete_file(self, user_id: str, repository_id: str, file_id: str):
        try:
            file_record = RepositoryFile.objects.select_related("repository").get(
                id=file_id,
                repository_id=repository_id,
                user_id=user_id
            )
        except RepositoryFile.DoesNotExist:
            return None, "File not found or permission denied."

        file_info = {
            "file_path": file_record.file_path,
            "storage_type": file_record.storage_type,
            "repository": file_record.repository
        }

        file_record.delete()

        return file_info, None

    def _delete_opensearch_docs(self, repository_obj, file_id: str):
        """Helper method to delete OpenSearch documents synchronously."""
        opensearch_service = OpenSearchService(client=get_opensearch_client())

        schema = OpenSearchSchemaFactory.build_delete_by_file_schema(
            repository=repository_obj,
            file_ids=[file_id]
        )
        opensearch_service.delete_by_file_ids(schema)
