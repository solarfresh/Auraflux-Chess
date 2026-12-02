from core.models import BaseModel
from django.db import models

from .exceptions import EmbeddingConfigNotFoundError


class EmbeddingConfig(BaseModel):
    """
    Defines the embedding model configuration bound to a specific project.
    """
    name = models.CharField(
        max_length=100,
        unique=True,
        default="Default Embedding",
        help_text="The display name for this embedding configuration."
    )

    role = models.CharField(
        max_length=50,
        help_text="The role or purpose of this embedding configuration (e.g., 'search', 'recommendation')."
    )

    provider = models.CharField(max_length=50)
    model = models.CharField(max_length=100)

    parameters = models.JSONField(
        default=dict,
        blank=True,
        help_text="Specific runtime parameters for the embedding model (e.g., dimensions, chunk_size)."
    )

    class Meta:
        verbose_name = "Embedding Configuration"
        verbose_name_plural = "Embedding Configurations"

    def __str__(self):
        return self.name

    @classmethod
    def get_config(cls, name):
        """Retrieve EmbeddingConfig by name, raising EmbeddingConfigNotFoundError if missing."""
        try:
            return cls.objects.get(name=name)
        except cls.DoesNotExist:
            raise EmbeddingConfigNotFoundError(name)
