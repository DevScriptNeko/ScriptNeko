"""Explicit host-owned MCP image output; never arbitrary tool-provided blocks."""
from dataclasses import dataclass

from scriptneko.sdk import ProviderImage


@dataclass(frozen=True)
class McpImageResult:
    metadata: dict
    image: ProviderImage

    def __post_init__(self):
        if type(self.metadata) is not dict or type(self.image) is not ProviderImage:
            raise ValueError('Invalid MCP image result')
