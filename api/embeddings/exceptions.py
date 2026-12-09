class EmbeddingConfigNotFoundError(Exception):
    """Raised when the specified EmbeddingConfig is not found."""
    def __init__(self, name_or_role):
        self.name_or_role = name_or_role
        super().__init__(f"Embedding configuration '{name_or_role}' not found")
