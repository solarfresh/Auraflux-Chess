import logging

import pytest
from agents.exceptions import AgentConfigNotFoundError
from agents.models import AgentConfig
from embeddings.exceptions import EmbeddingConfigNotFoundError
from embeddings.models import EmbeddingConfig
from services.agent_service import AgentConfigService
from services.embedding_service import EmbeddingConfigService


@pytest.mark.django_db
def test_get_agent_config_returns_configured_role():
    AgentConfig.objects.create(
        name="graph", provider="openai", model="gpt-4o", role="GraphAgent"
    )

    config = AgentConfigService.get_agent_config("GraphAgent")

    assert config.provider == "openai"
    assert config.model == "gpt-4o"


@pytest.mark.django_db
def test_get_agent_config_missing_role_raises_and_logs(caplog):
    with caplog.at_level(logging.ERROR, logger="services.agent_service"):
        with pytest.raises(AgentConfigNotFoundError, match="GraphAgent"):
            AgentConfigService.get_agent_config("GraphAgent")

    assert "agent_config_not_found" in caplog.text
    assert "GraphAgent" in caplog.text


@pytest.mark.django_db
def test_get_embedding_config_returns_configured_role():
    EmbeddingConfig.objects.create(
        name="default-embedding",
        role="default",
        provider="openai",
        model="text-embedding-3-small",
    )

    config = EmbeddingConfigService.get_embedding_config("default")

    assert config.provider == "openai"
    assert config.model == "text-embedding-3-small"


@pytest.mark.django_db
def test_get_embedding_config_missing_role_raises_and_logs(caplog):
    with caplog.at_level(logging.ERROR, logger="services.embedding_service"):
        with pytest.raises(EmbeddingConfigNotFoundError, match="default"):
            EmbeddingConfigService.get_embedding_config("default")

    assert "embedding_config_not_found" in caplog.text
    assert "default" in caplog.text
