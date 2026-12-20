"""Explicit native packages: one logical archive over required physical files.

File names are recipe data, never filesystem capabilities. Hosts own all stream
lifetimes and publish the complete rebuilt group in one staging transaction.
"""
from collections.abc import Mapping
from typing import BinaryIO, Protocol

from .contracts import (ArchiveIndex, GameAssetError, GameSource, NativeFile,
                        GamePackage)
from .context import NativePackageContext

PACKAGE_CODEC_API_VERSION = 2

def source_files(source):
    if type(source) is GameSource:
        return (NativeFile(source.name, source.sha256),)
    if type(source) is GamePackage:
        return source.files
    raise GameAssetError('profile', 'Expected an independent archive or a native package')


def profile_files(profile):
    return tuple(item for source in profile.sources for item in source_files(source))


def selected_containers(profile, names=None):
    """Partial independent archives are allowed; partial packages fail closed."""
    declared = {item.name for item in profile_files(profile)}
    selected = declared if names is None else set(names)
    if not selected or selected - declared:
        raise GameAssetError('sources', 'Select files declared by the game profile')
    result = []
    for source in profile.sources:
        required = {item.name for item in source_files(source)}
        if not required & selected:
            continue
        if required - selected:
            raise GameAssetError('package_incomplete', 'Select all required files of the native package', source.name)
        result.append(source)
    return tuple(result)


class PackageCodec(Protocol):
    api_version: int
    codec_id: str
    version: str
    can_write: bool

    def validate_context(self, config: Mapping, *, context: NativePackageContext) -> None: ...
    def inspect(self, sources: Mapping[str, BinaryIO], config: Mapping,
                *, context: NativePackageContext) -> ArchiveIndex: ...
    def read_member(self, sources: Mapping[str, BinaryIO], index: ArchiveIndex,
                    member_key: str, output: BinaryIO, config: Mapping,
                    *, context: NativePackageContext) -> None: ...
    def rebuild(self, sources: Mapping[str, BinaryIO], index: ArchiveIndex,
                replacements: Mapping[str, BinaryIO], outputs: Mapping[str, BinaryIO],
                config: Mapping, *, context: NativePackageContext) -> None: ...
