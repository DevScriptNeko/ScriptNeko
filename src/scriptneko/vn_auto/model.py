"""Decisions made from static file evidence, before codec validation."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Container:
    codec_id: str
    config: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Binding:
    kind: str
    codec_id: str
    config: dict = field(default_factory=dict)
