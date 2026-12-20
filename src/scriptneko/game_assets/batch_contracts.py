"""Optional synchronous archive batch protocol; ordinary archive API1 stays valid."""
from typing import BinaryIO, Callable, ContextManager, Literal, Mapping, Protocol

from .contracts import ArchiveCodec, ArchiveIndex

ARCHIVE_BATCH_API_VERSION = 1


class ArchiveBatchCodec(ArchiveCodec, Protocol):
    """One freshness transaction; consumers are provisional until full closure.

    Keep read_member as the unchanged fallback. The provider captures private
    native/index/config authority before the first output and validates complete
    source/body/public closure after every output callback has finished.
    """
    batch_read_api_version: Literal[1]

    def read_members(self, source: BinaryIO, index: ArchiveIndex,
                     member_keys: tuple[str, ...],
                     open_output: Callable[[str], ContextManager[BinaryIO]],
                     config: Mapping) -> None: ...
