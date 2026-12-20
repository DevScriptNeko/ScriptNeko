"""Format API 1. Documents are snapshots; adapters never write files."""

from dataclasses import dataclass, field, replace
from hashlib import sha256
from typing import Any, Mapping, Protocol

_GENDER_CODES = {"m": "M", "male": "M", "f": "F", "female": "F"}
MAX_DOCUMENT_BYTES = 64 * 1024 * 1024
MAX_DOCUMENT_UNITS = 100000
MAX_UNIT_CHARACTERS = 1000000


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    location: str = ""
    severity: str = "error"


class FormatError(ValueError):
    def __init__(self, code, message, location=""):
        super().__init__(message)
        self.diagnostic = Diagnostic(code, message, location)


@dataclass(frozen=True)
class Unit:
    key: str
    source: str
    target: str | None = None
    speaker: str | None = None
    gender: str = "unknown"
    order: int = 0


@dataclass(frozen=True)
class Document:
    format_id: str
    raw: bytes = field(repr=False)
    units: tuple[Unit, ...]
    state: Any = field(repr=False, compare=False)
    diagnostics: tuple[Diagnostic, ...] = ()
    api_version: int = 1

    @property
    def digest(self):
        return sha256(self.raw).hexdigest()


class FormatAdapter(Protocol):
    api_version: int
    format_id: str

    def parse(self, raw: bytes, config: Mapping) -> Document: ...
    def render(
        self, document: Document, translations: Mapping[str, str], config: Mapping
    ) -> bytes: ...


def validate_document(document):
    if (
        not isinstance(document, Document)
        or type(document.api_version) is not int
        or document.api_version != 1
    ):
        raise FormatError("contract", "Adapter must return a Format API 1 document")
    if len(document.units) > MAX_DOCUMENT_UNITS:
        raise FormatError("limit", "Document exceeds 100000 units")
    seen, normalized_units = set(), None
    for index, unit in enumerate(document.units):
        if not isinstance(unit, Unit) or not isinstance(unit.key, str) or not unit.key:
            raise FormatError("key", "Unit requires a nonempty string key")
        if unit.key in seen:
            raise FormatError("duplicate_key", "Duplicate unit key", unit.key)
        seen.add(unit.key)
        if not isinstance(unit.source, str) or (
            unit.target is not None and not isinstance(unit.target, str)
        ):
            raise FormatError("text", "Source and target must be strings", unit.key)
        if max(len(unit.source), len(unit.target or "")) > MAX_UNIT_CHARACTERS:
            raise FormatError("limit", "Unit exceeds 1000000 characters", unit.key)
        if not isinstance(unit.gender, str):
            raise FormatError("gender", "Gender must be text", unit.key)
        gender = _GENDER_CODES.get(unit.gender.strip().casefold(), "unknown")
        if gender != unit.gender:
            if normalized_units is None:
                normalized_units = list(document.units)
            normalized_units[index] = replace(unit, gender=gender)
    if normalized_units is not None:
        return replace(document, units=tuple(normalized_units))
    return document
