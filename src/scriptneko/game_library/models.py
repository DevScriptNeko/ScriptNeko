"""Private local-machine discovery records, independent of HTTP and imports."""
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Protocol


@dataclass(frozen=True, slots=True)
class ManifestEvidence:
    source: str
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class CoverSource:
    """Private, store-derived cache locator; never serialized to the browser."""
    root: Path
    relative: str
    sha256: str | None = None


@dataclass(frozen=True, slots=True)
class Installation:
    store: str
    store_id: str
    name: str
    root: Path
    manifest_evidence: tuple[ManifestEvidence, ...] = ()
    kind: str = 'game'
    covers: tuple[CoverSource, ...] = ()


@dataclass(frozen=True, slots=True)
class Diagnostic:
    store: str
    code: str
    count: int = 1


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    installations: tuple[Installation, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


class RegistrySource(Protocol):
    def read(self, hive: str, view: int, key: str, names: tuple[str, ...]) -> Mapping[str, str]: ...
    def children(self, hive: str, view: int, key: str) -> tuple[str, ...]: ...


@dataclass(frozen=True, slots=True)
class Sources:
    registry: RegistrySource
    environ: Mapping[str, str]
