"""Lazy registry entries: discovery never executes extension code."""
import copy
from scriptneko.sdk import FormatError, GameAssetError, Invocation
from scriptneko.sdk.contracts import _invoke
from scriptneko.sdk._scope import current


class PluginFormat:
    api_version = 1

    def __init__(self, manager, plugin_id, format_id):
        self.manager, self.plugin_id, self.format_id = manager, plugin_id, format_id

    @property
    def version(self):
        """Native profiles pin the adapter implementation, not plugin UI releases."""
        previous = current.get()
        invocation = Invocation(project_id=previous.project_id if previous else None,
                                actor_id=previous.actor_id if previous else None,
                                request_id=previous.request_id if previous else "", surface="format", readonly=True)
        try:
            with self.manager.operation(self.plugin_id, invocation=invocation) as context:
                return getattr(context.formats[self.format_id], "version", None)
        except Exception:
            raise FormatError("plugin_format", "Format plugin version is unavailable", self.format_id) from None

    def call(self, method, *args, readonly=False):
        previous = current.get()
        invocation = Invocation(project_id=previous.project_id if previous else None, actor_id=previous.actor_id if previous else None,
                                request_id=previous.request_id if previous else "", surface="format", readonly=readonly)
        try:
            with self.manager.operation(self.plugin_id, invocation=invocation) as context:
                if method == 'validate_config':
                    from scriptneko.game_assets.registry import validate_configuration
                    return validate_configuration(context.formats[self.format_id], copy.deepcopy(args[0]))
                return _invoke(getattr(context.formats[self.format_id], method), *copy.deepcopy(args))
        except FormatError:
            raise
        except GameAssetError as error:
            raise FormatError(error.code, str(error), error.location) from error
        except Exception:
            raise FormatError("plugin_format", "Format plugin unavailable or returned an invalid result", self.format_id) from None

    def parse(self, raw, config):
        return self.call("parse", raw, config)

    def validate_config(self, config):
        return self.call('validate_config', config, readonly=True)

    def render(self, document, translations, config):
        return self.call("render", document, translations, config)

    def validate_native_replacement(self, candidate, canonical, config):
        """Verify codec-specific equivalence without granting write access."""
        return self.call("validate_native_replacement", candidate, canonical, config, readonly=True)
