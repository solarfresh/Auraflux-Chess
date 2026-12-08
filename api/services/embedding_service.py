from embeddings.models import EmbeddingConfig, EmbeddingConfigNotFoundError


class EmbeddingConfigService:
    """Service for handling EmbeddingConfig business logic and fallback mechanisms."""

    @staticmethod
    def get_embedding_config(role: str) -> EmbeddingConfig:
        """Retrieve embedding configuration by name with fallback support."""
        try:
            return EmbeddingConfig.get_config(role)
        except EmbeddingConfigNotFoundError:
            # Fallback to default configuration if specified config is missing
            return EmbeddingConfig(
                name="default",
                role=role,
                provider="experiment",
                model="text-embedding-ada-002",
                parameters={}
            )
