"""Own bounded signature diagnostics; deliberately not a dialogue adapter.

Only four-byte STSC/CSTS magic and byte order are established. DBD does not
have a qualified signature or record schema. No body, string or instruction
is interpreted and no FormatAdapter/codec is registered by this module.
See AQUAPLUS_DIALOGUE_FACTS.md in the development source-facts directory.
"""
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import GameAssetError

MAX_MEMBER = 64 * 1024**2


@dataclass(frozen=True)
class ScriptEnvelopeSummary:
    member_bytes: int
    prefix_bytes_read: int
    prefix_sha256: str
    signature: str
    byte_order: str | None

    def metadata_summary(self):
        return {
            'member_bytes': self.member_bytes,
            'prefix_bytes_read': self.prefix_bytes_read,
            'prefix_sha256': self.prefix_sha256,
            'signature': self.signature,
            'byte_order': self.byte_order,
            'dialogue_qualified': False,
            'write_supported': False,
            'strings_decoded': 0,
        }


class ScriptEnvelopeProbe:
    """Inspect an explicit member span without classifying arbitrary DBD data.

    A signature is an envelope candidate, never proof of bytecode validity.
    Callers must retain their archive's bounds/name/font policy. The cursor
    is restored, including failures and cancellation after the bounded read.
    """

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    def inspect(self, source, *, offset=0, length=None):
        self._check()
        if type(offset) is not int or offset < 0:
            raise GameAssetError('bounds', 'Script metadata offset must be a nonnegative integer')
        if length is not None and (type(length) is not int or length < 0):
            raise GameAssetError('bounds', 'Script metadata length must be a nonnegative integer')
        try:
            position = source.tell()
            if type(position) is not int or position < 0:
                raise GameAssetError('stream', 'Script metadata requires a binary seekable source')
            try:
                source.seek(0, 2)
                extent = source.tell()
                if type(extent) is not int or extent < 0 or offset > extent:
                    raise GameAssetError('bounds', 'Script metadata span lies outside its source')
                selected = extent - offset if length is None else length
                if selected > extent - offset:
                    raise GameAssetError('bounds', 'Script metadata span lies outside its source')
                if selected > MAX_MEMBER:
                    raise GameAssetError('limit', 'Script metadata span exceeds 64 MiB')
                self._check()
                source.seek(offset)
                amount = min(4, selected)
                prefix = source.read(amount)
                if type(prefix) is not bytes or len(prefix) != amount:
                    raise GameAssetError('truncated', 'Script metadata source refused its bounded prefix')
                self._check()
            finally:
                source.seek(position)
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'Script metadata requires a binary seekable source') from error
        kind, order = {
            b'STSC': ('STSC-envelope-candidate', 'little'),
            b'CSTS': ('STSC-envelope-candidate', 'big'),
        }.get(prefix, ('unqualified', None))
        return ScriptEnvelopeSummary(selected, amount, sha256(prefix).hexdigest(), kind, order)
