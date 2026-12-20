"""Bounded single-file EN text and texture composition."""
from dataclasses import dataclass
from io import BytesIO

from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .texture_package import VARIANT as TEXTURES
from .unbound_plus_package import PrimaryPlus as SerializedTexturePackageCodec
from scriptneko.sdk import NativePackageContext
from scriptneko.sdk import native_context_to_dict
from .unbound_i2_policy import parse, render

VERSION = "2020.3.31f1"
ASSET = "A Space for the Unbound_Data/resources.assets"
RESOURCE = "A Space for the Unbound_Data/resources.assets.resS"
LIMIT = 64 * 1024 * 1024
TEXT_CONFIG = {"variant": SERIALIZED, "unity_version": VERSION}
TEXTURE_CONFIG = {"variant": TEXTURES, "unity_version": VERSION, "asset_file": ASSET, "resource_files": [RESOURCE]}
CONTEXT = NativePackageContext("en", "pl")


def source_map(asset, resource, *, resource_limit=LIMIT):
    if (type(asset) is not bytes or type(resource) is not bytes
            or len(asset) > LIMIT or len(resource) > resource_limit):
        raise ValueError("source must be bounded immutable bytes")
    return {ASSET: BytesIO(asset), RESOURCE: BytesIO(resource)}


@dataclass(frozen=True)
class Qualified:
    asset: bytes
    resource: bytes
    path_id: int
    text_key: str
    original_text: bytes
    image_keys: tuple
    context: NativePackageContext


def qualify(asset, resource, path_id, context=CONTEXT, *, resource_limit=LIMIT):
    if type(path_id) is not int:
        raise ValueError("exact object id required")
    if native_context_to_dict(context)["source_locale"] != "en":
        raise ValueError("English source locale required")
    sources = source_map(asset, resource, resource_limit=resource_limit)
    textures = SerializedTexturePackageCodec()
    index = textures.inspect(sources, TEXTURE_CONFIG, context=context)
    native = textures.serialized
    matching = [m for m in index.state.asset_index.members if m.state.class_id == 114 and m.state.path_id == path_id]
    if len(matching) != 1:
        raise ValueError("English object id is missing or ambiguous")
    target = matching[0]
    sink = BytesIO()
    native.read_member(sources[ASSET], index.state.asset_index, target.key, sink, TEXT_CONFIG)
    body = sink.getvalue()
    parse(body)
    return Qualified(asset, resource, path_id, target.key, body, tuple(m.key for m in index.members), context)


def rebuild(qualified, text_replacement=None, image_replacements=None, context=CONTEXT, *, resource_limit=LIMIT):
    if (type(qualified) is not Qualified or context != qualified.context
            or qualify(qualified.asset, qualified.resource, qualified.path_id, context,
                       resource_limit=resource_limit) != qualified):
        raise ValueError("snapshot mismatch")
    originals = source_map(qualified.asset, qualified.resource, resource_limit=resource_limit)
    textures = SerializedTexturePackageCodec()
    texture_index = textures.inspect(originals, TEXTURE_CONFIG, context=context)
    image_replacements = {} if image_replacements is None else image_replacements
    if type(image_replacements) is not dict or any(type(k) is not str or k not in qualified.image_keys or type(v) is not bytes
                                                  for k, v in image_replacements.items()):
        raise ValueError("unknown or non-immutable texture replacement")
    if text_replacement is not None:
        if type(text_replacement) is not bytes:
            raise ValueError("text replacement must be immutable")
        old, new = parse(qualified.original_text), parse(text_replacement)
        if len(old.terms) != len(new.terms):
            raise ValueError("text row count changed")
        changes = {before.key: after.text for before, after in zip(old.terms, new.terms, strict=True) if before.text != after.text}
        if render(old, changes) != text_replacement:
            raise ValueError("noncanonical or protected text changed")
    temp_asset, result_resource = BytesIO(), BytesIO()
    textures.rebuild(originals, texture_index, {k: BytesIO(v) for k, v in image_replacements.items()},
                     {ASSET: temp_asset, RESOURCE: result_resource}, TEXTURE_CONFIG, context=context)
    if not result_resource.getvalue().startswith(qualified.resource):
        raise ValueError("resource sidecar changed")
    native = SerializedArchiveCodec()
    index = native.inspect(temp_asset, TEXT_CONFIG)
    matching = [m for m in index.members if m.state.class_id == 114 and m.state.path_id == qualified.path_id]
    if len(matching) != 1:
        raise ValueError("rebuilt object id disappeared")
    result_asset = BytesIO()
    changes = {} if text_replacement is None else {matching[0].key: BytesIO(text_replacement)}
    native.rebuild(temp_asset, index, changes, result_asset, TEXT_CONFIG)
    result = (result_asset.getvalue(), result_resource.getvalue())
    if len(result[0]) > LIMIT:
        raise ValueError("result exceeds research budget")
    return result
