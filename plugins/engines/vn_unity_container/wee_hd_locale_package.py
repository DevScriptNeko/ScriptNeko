# SPDX-License-Identifier: GPL-3.0-only
"""Context-select exact native WEE HD XML objects beside existing texture views."""
import re

from scriptneko.sdk import GameAssetError, NativePackageContext, native_context_to_dict
from collections.abc import Mapping

from .coffee2_stream_package import WeeNativePackage
from .freeze import configuration as capture_configuration


CID = 'vn_unity_container:wee-hd-contextual-textures'
LANGUAGES = frozenset(('en', 'ja', 'fr'))
MEMBER = re.compile(r'class-49/path-p[1-9]\d{0,5}\.textasset\Z')


def captured(config):
    try:
        options = capture_configuration(config)
    except ValueError as error:
        raise GameAssetError('config', 'WEE HD route configuration could not be captured') from error
    if set(options) != {'variant', 'unity_version', 'asset_file', 'resource_files', 'locale_members'}:
        raise GameAssetError('config', 'Expected exact WEE HD locale package fields')
    options = dict(options)
    routes = options.pop('locale_members')
    if (not isinstance(routes, Mapping) or set(routes) != LANGUAGES
            or any(type(members) is not tuple or not 1 <= len(members) <= 128
                   or any(type(member) is not str or MEMBER.fullmatch(member) is None for member in members)
                   or tuple(sorted(set(members))) != members for members in routes.values())
            or len(set().union(*routes.values())) != sum(map(len, routes.values()))):
        raise GameAssetError('config', 'Expected disjoint exact WEE HD locale member names')
    return options, routes


class _Native(WeeNativePackage):
    codec_id = CID
    unity_versions = ('2018.4.36f1',)


class WeeHdContextualTextures:
    api_version = 2
    batch_read_api_version = 1
    codec_id = CID
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.native = _Native(cancellation)

    @staticmethod
    def validate_config(config):
        ordinary, routes = captured(config)
        if ordinary['unity_version'] not in _Native.unity_versions:
            raise GameAssetError('config', 'Expected Unity 2018.4.36f1 WEE HD materials')
        for members in routes.values():
            WeeNativePackage.validate_config(ordinary | {'text_members': members})

    def validate_context(self, config, *, context):
        if type(context) is not NativePackageContext:
            raise GameAssetError('context', 'WEE HD requires an explicit locale context')
        native_context_to_dict(context)
        if context.source_locale not in LANGUAGES:
            raise GameAssetError('source_locale', 'Select English, Japanese or French for WEE HD')

    def routed(self, config, context):
        self.validate_context(config, context=context)
        ordinary, routes = captured(config)
        return ordinary | {'text_members': routes[context.source_locale]}

    def inspect(self, sources, config, *, context):
        return self.native.inspect(sources, self.routed(config, context), context=context)

    def read_member(self, sources, index, member_key, output, config, *, context):
        self.native.read_member(sources, index, member_key, output, self.routed(config, context), context=context)

    def read_members(self, sources, index, member_keys, open_output, config, *, context):
        self.native.read_members(sources, index, member_keys, open_output, self.routed(config, context), context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        self.native.rebuild(sources, index, replacements, outputs, self.routed(config, context), context=context)
