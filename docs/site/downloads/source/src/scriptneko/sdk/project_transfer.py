"""Portable project extension contracts, independent of host persistence.

Only registered callbacks choose portable content. This is not a dump of plugin
storage, settings, installation caches or executable extension code.
"""
from dataclasses import dataclass, field
import json
import math
import re
from types import MappingProxyType
from typing import Callable, Mapping, TypeAlias, TypedDict

from .contracts import PluginError

JsonValue: TypeAlias = None | bool | int | float | str | list['JsonValue'] | dict[str, 'JsonValue']
JsonObject: TypeAlias = dict[str, JsonValue]
ProjectIdentity: TypeAlias = str | int
MAX_EXTENSION_BYTES = 1024 * 1024
_PLUGIN_ID = re.compile(r'^[a-z][a-z0-9_-]{0,63}$')
_PLUGIN_VERSION = re.compile(r'^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$')


class ProjectExtension(TypedDict):
    plugin_id: str
    plugin_version: str
    data_version: int
    data: JsonObject


@dataclass(frozen=True)
class ProjectTransferContext:
    """Host-created ID maps. Remap only references explicitly owned by a plugin.

    All maps are source ID -> destination ID. Text, external IDs and filenames
    must never be altered using generic string substitution. No actor, settings,
    database handle or host services are made available to these callbacks.
    """
    source_project_id: str
    target_project_id: str | None = None
    document_ids: Mapping[str, str] = field(default_factory=dict)
    entry_ids: Mapping[int, int] = field(default_factory=dict)
    character_ids: Mapping[str, str] = field(default_factory=dict)
    revision_ids: Mapping[int, int] = field(default_factory=dict)
    version_ids: Mapping[int, int] = field(default_factory=dict)
    row_ids: Mapping[str, Mapping[ProjectIdentity, ProjectIdentity]] = field(default_factory=dict)
    source_plugin_version: str = ''
    target_plugin_version: str = ''

    def __post_init__(self):
        if not isinstance(self.source_project_id, str) or not self.source_project_id:
            raise ValueError('A source project ID is required')
        if self.target_project_id is not None and (not isinstance(self.target_project_id, str) or not self.target_project_id):
            raise ValueError('A destination project ID must be nonempty')
        for name, kind in (('document_ids', str), ('entry_ids', int), ('character_ids', str),
                           ('revision_ids', int), ('version_ids', int)):
            values = dict(getattr(self, name))
            if any(type(key) is not kind or type(value) is not kind for key, value in values.items()):
                raise ValueError('Invalid project transfer ID map: ' + name)
            object.__setattr__(self, name, MappingProxyType(values))
        rows = {}
        for table, mapping in self.row_ids.items():
            if not isinstance(table, str) or not table:
                raise ValueError('Invalid project transfer table ID map')
            values = dict(mapping)
            if any(type(key) not in (str, int) or type(value) not in (str, int) for key, value in values.items()):
                raise ValueError('Invalid project transfer row ID map')
            rows[table] = MappingProxyType(values)
        object.__setattr__(self, 'row_ids', MappingProxyType(rows))


ProjectExporter: TypeAlias = Callable[[JsonObject, ProjectTransferContext], JsonObject]
ProjectValidator: TypeAlias = Callable[[int, JsonObject, ProjectTransferContext], None]
ProjectImporter: TypeAlias = Callable[[int, JsonObject, ProjectTransferContext], JsonObject]
ProjectRemapper: TypeAlias = Callable[[JsonObject, ProjectTransferContext], JsonObject]


@dataclass(frozen=True)
class ProjectTransfer:
    data_version: int
    export: ProjectExporter
    validate: ProjectValidator
    import_data: ProjectImporter
    remap: ProjectRemapper


def project_json(value) -> JsonObject:
    """Validate bounded, genuine JSON and return a detached JSON object.

    No credential keyword guessing is performed: the trusted exporter must
    explicitly construct an allowlisted object containing project content only.
    """
    def check(item, depth):
        if depth > 40:
            raise PluginError('Portable extension nesting exceeds its limit', code='portable_extension_invalid')
        if item is None or type(item) in (bool, int, str):
            return
        if type(item) is float and math.isfinite(item):
            return
        if type(item) is list:
            for child in item:
                check(child, depth + 1)
            return
        if type(item) is dict and all(type(key) is str for key in item):
            for child in item.values():
                check(child, depth + 1)
            return
        raise PluginError('Portable extension must contain only JSON values', code='portable_extension_invalid')

    if type(value) is not dict:
        raise PluginError('Portable extension data must be a JSON object', code='portable_extension_invalid')
    check(value, 0)
    try:
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        if len(raw.encode('utf-8')) > MAX_EXTENSION_BYTES:
            raise PluginError('Portable extension exceeds 1 MiB', code='portable_extension_limit')
        return json.loads(raw)
    except (ValueError, UnicodeError, OverflowError, RecursionError):
        raise PluginError('Portable extension contains invalid JSON', code='portable_extension_invalid') from None


def validate_project_extension(value) -> ProjectExtension:
    """Envelope validation never imports, loads or executes plugin code."""
    if type(value) is not dict or set(value) != {'plugin_id', 'plugin_version', 'data_version', 'data'}:
        raise PluginError('Invalid portable extension envelope', code='portable_extension_invalid')
    if not isinstance(value['plugin_id'], str) or not _PLUGIN_ID.fullmatch(value['plugin_id']):
        raise PluginError('Invalid portable extension plugin ID', code='portable_extension_invalid')
    if not isinstance(value['plugin_version'], str) or len(value['plugin_version']) > 128 or not _PLUGIN_VERSION.fullmatch(value['plugin_version']):
        raise PluginError('Invalid portable extension plugin version', code='portable_extension_invalid')
    if type(value['data_version']) is not int or not 0 <= value['data_version'] <= 2147483647:
        raise PluginError('Invalid portable extension data version', code='portable_extension_invalid')
    return {key: value[key] for key in ('plugin_id', 'plugin_version', 'data_version')} | {'data': project_json(value['data'])}
