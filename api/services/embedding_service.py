from embeddings.models import EmbeddingConfig, EmbeddingConfigNotFoundError


class EmbeddingConfigService:
    """Service for handling EmbeddingConfig business logic and fallback mechanisms."""

    @staticmethod
    def get_embedding_config(name: str) -> EmbeddingConfig:
        """Retrieve embedding configuration by name with fallback support."""
        try:
            return EmbeddingConfig.get_config(name)
        except EmbeddingConfigNotFoundError:
            # Fallback to default configuration if specified config is missing
            return EmbeddingConfig(
                name=name,
                role="default",
                provider="experiment",
                model="text-embedding-ada-002",
                parameters={}
            )
