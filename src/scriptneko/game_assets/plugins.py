"""Lazy, lifecycle-aware host bridges for native game asset plugins."""
from .contracts import GameAssetError


def _scope():
    from scriptneko.sdk import Invocation
    from scriptneko.sdk._scope import current
    parent = current.get()
    return Invocation(project_id=parent.project_id if parent else None,
                      actor_id=parent.actor_id if parent else None,
                      request_id=parent.request_id if parent else "",
                      surface="game_asset", readonly=True)


class PluginCodec:
    api_version = 1

    def __init__(self, manager, plugin_id, codec_id, kind):
        self.manager, self.plugin_id, self.codec_id = manager, plugin_id, codec_id
        self.collection = {"archive": "archive_codecs", "image": "image_codecs", "package": "package_codecs"}[kind]

    def _call(self, method, *args, **kwargs):
        from scriptneko.sdk.contracts import _invoke
        try:
            with self.manager.operation(self.plugin_id, invocation=_scope()) as context:
                codec = getattr(context, self.collection)[self.codec_id]
                if method in ("version", "can_write"):
                    return getattr(codec, method)
                if method == "parallel_decode":
                    return getattr(codec, method, False)
                if method == "batch_read_api_version":
                    return getattr(codec, method, None)
                if method == "validate_config":
                    from .registry import validate_configuration
                    return validate_configuration(codec, args[0])
                return _invoke(getattr(codec, method), *args, **kwargs)
        except GameAssetError:
            raise
        except Exception:
            raise GameAssetError("plugin_unavailable", "Game asset plugin is unavailable or returned an invalid result", self.codec_id) from None

    @property
    def version(self):
        return self._call("version")

    @property
    def can_write(self):
        return self._call("can_write")

    @property
    def parallel_decode(self):
        return self._call("parallel_decode")

    @property
    def batch_read_api_version(self):
        return self._call("batch_read_api_version")

    def inspect(self, source, config):
        return self._call("inspect", source, config)

    def validate_config(self, config):
        return self._call("validate_config", config)

    def read_member(self, source, index, member_key, output, config):
        return self._call("read_member", source, index, member_key, output, config)

    def read_members(self, source, index, keys, open_output, config):
        return self._call("read_members", source, index, keys, open_output, config)

    def rebuild(self, source, index, replacements, output, config):
        return self._call("rebuild", source, index, replacements, output, config)

    def decode(self, raw, config):
        return self._call("decode", raw, config)

    def encode(self, document, replacements, config):
        return self._call("encode", document, replacements, config)


class PluginPackageCodec(PluginCodec):
    """The single package API 2 bridge; archive/image calls remain API 1."""
    api_version = 2

    def __init__(self, manager, plugin_id, codec_id):
        super().__init__(manager, plugin_id, codec_id, 'package')

    def validate_context(self, config, *, context):
        return self._call('validate_context', config, context=context)

    def inspect(self, sources, config, *, context):
        return self._call('inspect', sources, config, context=context)

    def read_member(self, sources, index, member_key, output, config, *, context):
        return self._call('read_member', sources, index, member_key, output, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        return self._call('read_members', sources, index, keys, open_output, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        return self._call('rebuild', sources, index, replacements, outputs, config, context=context)


def profile_loader(manager, plugin_id, profile_id):
    def load():
        try:
            with manager.operation(plugin_id, invocation=_scope()) as context:
                return context.game_profiles[profile_id]
        except GameAssetError:
            raise
        except Exception:
            raise GameAssetError("plugin_unavailable", "Game profile plugin is unavailable", profile_id) from None
    return load
