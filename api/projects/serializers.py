import logging

from adrf.serializers import ModelSerializer
from core.constants import EntityStatus
from rest_framework import serializers
from projects.models import Project
from canvases.models import Canvas
from repositories.models import Repository

logger = logging.getLogger(__name__)


class ProjectSerializer(ModelSerializer):
    status = serializers.ChoiceField(
        choices=EntityStatus.choices,
        required=False,
        help_text="The current status of the project entity"
    )
    canvasId = serializers.PrimaryKeyRelatedField(
        source='canvas',
        queryset=Canvas.objects.all(),
        required=False,
        allow_null=True,
        help_text="The ID of the canvas associated with this project"
    )
    canvas = serializers.PrimaryKeyRelatedField(
        queryset=Canvas.objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
        help_text="The canvas instance associated with this project (alternative for writing)"
    )
    repositoryId = serializers.PrimaryKeyRelatedField(
        source='repository',
        queryset=Repository.objects.all(),
        required=False,
        allow_null=True,
        help_text="The ID of the repository associated with this project"
    )
    repository = serializers.PrimaryKeyRelatedField(
        queryset=Repository.objects.all(),
        required=False,
        allow_null=True,
        write_only=True,
        help_text="The repository instance associated with this project (alternative for writing)"
    )
    createdAt = serializers.DateTimeField(
        source='created_at',
        read_only=True,
        help_text="The timestamp when the project was created"
    )
    updatedAt = serializers.DateTimeField(
        source='updated_at',
        read_only=True,
        help_text="The timestamp when the project was last updated"
    )

    class Meta:
        model = Project
        fields = [
            'id',
            'name',
            'description',
            'canvasId',
            'canvas',
            'repositoryId',
            'repository',
            'status',
            'tags',
            'createdAt',
            'updatedAt',
        ]
        read_only_fields = ['id', 'createdAt', 'updatedAt']
