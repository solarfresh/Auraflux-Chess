import logging

from embeddings.models import EmbeddingConfig, EmbeddingConfigNotFoundError

logger = logging.getLogger(__name__)


class EmbeddingConfigService:
    """Service for handling EmbeddingConfig business logic."""

    @staticmethod
    def get_embedding_config(role: str) -> EmbeddingConfig:
        """Retrieve embedding configuration by role.

        Raises EmbeddingConfigNotFoundError naming the missing role. There
        is deliberately no fallback: the model is the user's choice, so a
        hardcoded default would assume they own a model they may not have,
        and it would hide missing configuration.
        """
        try:
            return EmbeddingConfig.get_config(role)
        except EmbeddingConfigNotFoundError:
            logger.error("embedding_config_not_found role=%s", role)
            raise
