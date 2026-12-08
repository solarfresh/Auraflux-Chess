from agents.models import AgentConfig, AgentConfigNotFoundError


class AgentConfigService:
    """Service for handling AgentConfig business logic and fallback mechanisms."""

    @staticmethod
    def get_agent_config(role: str) -> AgentConfig:
        """Retrieve agent configuration by name with fallback support."""
        try:
            return AgentConfig.get_config(role)
        except AgentConfigNotFoundError:
            # Fallback to default configuration if specified config is missing
            return AgentConfig(
                name="default",
                provider="experiment",
                model="gpt-4",
                lang="default",
                role=role
            )
