# SPDX-License-Identifier: GPL-3.0-only
"""Additive native I2 literal route; legacy English/plain codec stays strict."""
from io import BytesIO
from functools import partial

from scriptneko.sdk import GameAssetError
from .freeze import configuration
from .serialized import SerializedArchiveCodec
from .unbound_i2_literals import UnboundI2Literals, VARIANT as TEXT_VARIANT
from .unbound_plus_i2_package import UnboundI2Plus, config_check as legacy_config, VARIANT as LEGACY, capture
from .unbound_plus_i2_composition import rebuild, TEXT_CONFIG, LIMIT, source_map, qualify

ID = 'vn_unity_container:unbound-i2-english-literal-package'
VARIANT = 'unbound-i2-2020-3-english-opaque-controls-native-pair-v1'
TEXT_CONFIG_LITERAL = {'variant': TEXT_VARIANT}
RESOURCE_LIMIT = 128 * 1024**2


def config_check(config, context):
    try:
        value = configuration(config)
    except ValueError as error:
        raise GameAssetError('config', 'Unstable native English I2 configuration') from error
    if value != {'variant': VARIANT}:
        raise GameAssetError('config', 'Select the separate native English I2 literal pair')
    legacy_config({'variant': LEGACY}, context)


def native_rebuild(qualified, text, image_changes, context):
    # Existing image transport validates each changed native image and preserves
    # opaque sidecar bytes. The new text is applied only after that pass.
    asset, resource = rebuild(qualified, None, image_changes, context=context, resource_limit=RESOURCE_LIMIT)
    if len(resource) > RESOURCE_LIMIT:
        raise GameAssetError('limit', 'Native English resource sidecar exceeds its separate128MiB bound')
    if text is None or text == qualified.original_text:
        return asset, resource
    codec = UnboundI2Literals()
    before = codec.parse(qualified.original_text, TEXT_CONFIG_LITERAL)
    after = codec.parse(text, TEXT_CONFIG_LITERAL)
    if tuple(u.key for u in before.units) != tuple(u.key for u in after.units):
        raise GameAssetError('variant', 'Native English literal identities changed')
    changes = {a.key:b.source for a,b in zip(before.units, after.units, strict=True) if a.source != b.source}
    if codec.render(before, changes, TEXT_CONFIG_LITERAL) != text:
        raise GameAssetError('variant', 'Protected I2 metadata, controls or language slots changed')
    native = SerializedArchiveCodec()
    source = BytesIO(asset)
    index = native.inspect(source, TEXT_CONFIG)
    selected = [m for m in index.members if m.state.path_id == qualified.path_id and m.state.class_id == 114]
    if len(selected) != 1:
        raise GameAssetError('variant', 'Native English I2 object identity disappeared')
    output = BytesIO()
    native.rebuild(source, index, {selected[0].key:BytesIO(text)}, output, TEXT_CONFIG)
    result = output.getvalue()
    if len(result) > LIMIT:
        raise GameAssetError('limit', 'Native English I2 asset exceeds the existing pair bound')
    return result, resource


class UnboundLiteralPackage(UnboundI2Plus):
    codec_id = ID
    config_check = staticmethod(config_check)
    format_factory = UnboundI2Literals
    format_config = TEXT_CONFIG_LITERAL
    native_rebuild = staticmethod(native_rebuild)
    capture_sources = staticmethod(partial(capture, resource_limit=RESOURCE_LIMIT))
    qualify_native = staticmethod(partial(qualify, resource_limit=RESOURCE_LIMIT))
    source_map_native = staticmethod(partial(source_map, resource_limit=RESOURCE_LIMIT))
