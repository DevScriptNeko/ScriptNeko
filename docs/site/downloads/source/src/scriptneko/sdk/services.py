"""Synchronous, scoped service contracts. No database or web application objects."""
import builtins
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Mapping, Protocol, TypedDict, NotRequired
from .contracts import PluginError


class Cancellation:
    """Cooperative cancellation. It cannot undo an external API request."""
    def __init__(self, requested: Callable[[], bool] = lambda: False):
        self._requested = requested

    @property
    def requested(self) -> bool:
        return bool(self._requested())

    def check(self) -> None:
        if self.requested:
            raise PluginError("Plugin operation cancelled", code="cancelled")


@dataclass(frozen=True)
class Invocation:
    project_id: str | None = None
    actor_id: int | None = None
    request_id: str = ""
    surface: str = "setup"
    readonly: bool = True
    cancellation: Cancellation = field(default_factory=Cancellation, compare=False)


@dataclass(frozen=True)
class DocumentChange:
    document_id: str
    entry_id: int
    expected_revision: int
    changes: dict[str, Any]


class Documents(Protocol):
    def list(self, *, limit: int = 50, offset: int = 0) -> dict: ...
    def entries(self, document_id: str, *, limit: int = 100, offset: int = 0) -> dict: ...
    def apply(self, changes: builtins.list[DocumentChange], operation_id: str) -> dict: ...


class Jobs(Protocol):
    def list(self) -> list[dict]: ...
    def get(self, job_id: str) -> dict: ...
    def control(self, job_id: str, action: str, *, confirm_retry: bool = False) -> dict: ...


class Storage(Protocol):
    """JSON object per plugin and current project (or installation for global actions)."""
    def read(self) -> dict: ...
    def update(self, transform: Callable[[dict], dict]) -> dict: ...


class Formats(Protocol):
    def parse(self, format_id: str, raw: bytes, config: Mapping) -> Any: ...
    def render(self, document: Any, translations: Mapping[str, str], config: Mapping) -> bytes: ...


class ProjectSource(TypedDict):
    namespace: str
    id: str
    url: str
    label: str
    license: str
    snapshot_sha256: str


class CharacterProposal(TypedDict):
    source_id: str
    target_id: str | None
    name: str
    gender: str
    desc: str
    aliases: list[str]
    speakers: list[str]
    selected_fields: NotRequired[list[str]]


class ImageProposal(TypedDict):
    data: bytes
    source_url: str


ThumbnailProfile = Literal['portrait', 'cover']


class ImageThumbnail(TypedDict):
    """A bounded UI representation; never use its bytes as original import data."""
    data: bytes
    mime: Literal['image/webp']
    sha256: str


class PortraitProposal(ImageProposal):
    source_id: str


class GlossaryProposal(TypedDict):
    term: str
    translation: str
    notes: str


class EnrichmentProposal(TypedDict):
    source: ProjectSource
    characters: list[CharacterProposal]
    story_context: NotRequired[str]
    glossary: NotRequired[list[GlossaryProposal]]
    cover: NotRequired[ImageProposal]
    portraits: NotRequired[list[PortraitProposal]]
    replace: NotRequired[list[str]]


class Enrichment(Protocol):
    """Host-owned project import; validated staged previews never modify the project.

    Images are bounded bytes obtained before preview. Apply reauthorizes and uses
    the saved preview, revisions and operation receipt in one host transaction.
    """
    def read(self) -> dict: ...
    def image_thumbnail(self, data: bytes, profile: ThumbnailProfile = 'portrait') -> ImageThumbnail: ...
    def preview(self, proposal: EnrichmentProposal) -> dict: ...
    def apply(self, preview_id: str, operation_id: str) -> dict: ...


class HostServices(Protocol):
    @property
    def invocation(self) -> Invocation: ...
    documents: Documents
    jobs: Jobs
    storage: Storage
    formats: Formats
    enrichment: Enrichment
