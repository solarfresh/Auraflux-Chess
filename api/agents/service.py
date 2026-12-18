import logging

from agents.models import AgentConfig, AgentConfigNotFoundError

logger = logging.getLogger(__name__)


class AgentConfigService:
    """Service for handling AgentConfig business logic."""

    @staticmethod
    def get_agent_config(role: str) -> AgentConfig:
        """Retrieve agent configuration by role.

        Raises AgentConfigNotFoundError naming the missing role. There is
        deliberately no fallback: the model is the user's choice, so a
        hardcoded default would assume they own a model they may not have,
        and it would hide missing configuration.
        """
        try:
            return AgentConfig.get_config(role)
        except AgentConfigNotFoundError:
            logger.error("agent_config_not_found role=%s", role)
            raise
