from django.db import transaction
from django.shortcuts import get_object_or_404
import logging

from adrf.views import APIView
from asgiref.sync import sync_to_async
from core.utils import get_serialized_data
from drf_spectacular.utils import (OpenApiParameter, OpenApiResponse,
                                   extend_schema)
from iam.permissions import HasRequiredScope
from projects.models import Project
from projects.serializers import ProjectSerializer
from rest_framework import status
from rest_framework.response import Response
from services.project_service import ProjectCreationService, ProjectDeletionService

logger = logging.getLogger(__name__)


class ProjectListAPIView(APIView):
    """
    Handles the listing and creation of projects.
    """

    permission_classes = [HasRequiredScope]

    def get_permissions(self):
        if self.request.method == 'GET':
            self.required_scope = 'chess:read'
        elif self.request.method == 'POST':
            self.required_scope = 'chess:write'
        return super().get_permissions()

    @extend_schema(
        summary="Retrieve project list",
        description="Returns a list of all projects in the system. Optionally filters projects by a specific tag.",
        parameters=[
            OpenApiParameter(
                name="tag",
                type=str,
                description="Filter projects by a specific tag",
                required=False
            )
        ],
        responses={200: ProjectSerializer(many=True)}
    )
    async def get(self, request, *args, **kwargs):
        user = request.user
        tag_filter = request.query_params.get('tag')

        query = {'user_id': user.id}
        if tag_filter:
            # Filter the JSONField array for the specific tag
            query['tags__contains'] = [tag_filter]

        data = await sync_to_async(get_serialized_data)(query, Project, ProjectSerializer, many=True)
        return Response(data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Create a new project",
        description="Creates a new project along with default Canvas and Repository using ProjectCreationService.",
        request=ProjectSerializer,
        responses={
            201: ProjectSerializer,
            400: OpenApiResponse(description="Validation error")
        }
    )
    async def post(self, request, *args, **kwargs):
        user = request.user
        payload = request.data

        serializer = ProjectSerializer(data=payload)
        is_valid = await sync_to_async(serializer.is_valid)()
        if not is_valid:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        creation_service = ProjectCreationService()
        try:
            val_data = serializer.validated_data
            data_dict = dict(val_data) if isinstance(val_data, dict) else {}
            project = await sync_to_async(creation_service.create_project)(
                validated_data=data_dict,
                user_id=str(user.id)
            )
            response_serializer = ProjectSerializer(project)
            return Response(response_serializer.data, status=status.HTTP_201_CREATED)
        except Exception as e:
            logger.error(f"Failed to create project: {str(e)}")
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class ProjectDetailAPIView(APIView):
    """
    Handles the retrieval and deletion of a project.
    """
    permission_classes = [HasRequiredScope]

    def get_permissions(self):
        if self.request.method == 'GET':
            self.required_scope = 'chess:read'
        elif self.request.method == 'DELETE':
            self.required_scope = 'chess:write'
        return super().get_permissions()

    @extend_schema(
        summary="Delete a project",
        description="Deletes a project and its associated resources.",
        responses={204: None}
    )
    async def delete(self, request, pk, *args, **kwargs):
        project = await sync_to_async(get_object_or_404)(Project, pk=pk)

        deletion_service = ProjectDeletionService()
        await sync_to_async(deletion_service.delete_project)(project)

        return Response(status=status.HTTP_204_NO_CONTENT)
