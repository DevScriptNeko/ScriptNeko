"""Public, dependency-free ScriptNeko plugin contract (API version 2)."""
from dataclasses import dataclass
from hashlib import sha256
import inspect
import math
import re
from typing import Any, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from .project_transfer import ProjectExporter, ProjectValidator, ProjectImporter, ProjectRemapper

API_VERSION = 2
SDK_VERSION = "2.27.0"


@dataclass(frozen=True)
class ProviderImage:
    """Host-authored immutable image input; no paths, URLs or credentials."""
    data: bytes
    mime: str
    width: int
    height: int
    sha256: str

    def __post_init__(self):
        if (type(self.data) is not bytes or not 1 <= len(self.data) <= 128 * 1024
                or self.mime not in {'image/png', 'image/jpeg'}
                or any(type(n) is not int or not 1 <= n <= 1024 for n in (self.width,self.height))
                or self.width * self.height > 1048576
                or self.sha256 != sha256(self.data).hexdigest()):
            raise ValueError('Invalid bounded provider image')


@dataclass(frozen=True)
class ImageInputCapability:
    """One verified model's input envelope and conservative per-image tokens."""
    max_images: int = 1
    max_bytes: int = 128 * 1024
    max_edge: int = 1024
    input_token_bound: int = 32768

    def __post_init__(self):
        for value, maximum in ((self.max_images,10),(self.max_bytes,128*1024),
                               (self.max_edge,1024),(self.input_token_bound,65536)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError('Invalid image capability boundary')

    def public(self):
        return dict(max_images=self.max_images,max_bytes=self.max_bytes,
                    max_edge=self.max_edge,input_token_bound=self.input_token_bound,
                    mime_types=['image/png','image/jpeg'])


def _callback(value):
    """Callbacks are synchronous; accepting async validators would bypass vetoes."""
    target = value if inspect.isfunction(value) or inspect.ismethod(value) else getattr(value, '__call__', value)
    async_checks = (inspect.iscoroutinefunction, inspect.isgeneratorfunction, inspect.isasyncgenfunction)
    if not callable(value) or any(check(fn) for fn in (value, target) for check in async_checks):
        raise ValueError('API 2 requires a synchronous callback')
    return value


def _invoke(callback, *args, **kwargs):
    result = callback(*args, **kwargs)
    if inspect.isawaitable(result) or inspect.isgenerator(result) or inspect.isasyncgen(result):
        # Also catch synchronous decorators/wrappers returning a coroutine.
        if inspect.iscoroutine(result) or inspect.isgenerator(result):
            result.close()
        raise TypeError('API 2 callbacks must complete synchronously')
    return result


class PluginError(Exception):
    """A safe, user-visible error. Never include credentials or raw HTTP headers."""
    def __init__(self, message, retryable=False, *, code='provider', uncertain=False):
        super().__init__(message)
        self.retryable = retryable
        self.code = code
        self.uncertain = uncertain


@dataclass(frozen=True)
class TranslationRequest:
    """One provider input. project_id is a catalog ID, or None for an
    installation-scoped synthetic diagnostic. file_key is relative. A request
    with no project never grants access to the host's project services.
    """
    system: str
    user: str
    project_id: str | None
    file_key: str
    batch_id: str
    surface: str = 'translator'
    timeout: float = 120
    attempt: int = 0
    source_locale: str = 'en'
    target_locale: str = 'pl'
    actor_id: int | None = None
    max_output_tokens: int | None = None
    images: tuple[ProviderImage, ...] = ()

    def __post_init__(self):
        if self.max_output_tokens is not None and (type(self.max_output_tokens) is not int or self.max_output_tokens < 1):
            raise ValueError('max_output_tokens must be a positive integer or None')
        if type(self.images) is not tuple or len(self.images)>10 or any(type(image) is not ProviderImage for image in self.images):
            raise ValueError('images must contain at most ten bounded ProviderImage values')


@dataclass(frozen=True)
class TranslationResponse:
    text: str
    tokens: int = 0


@dataclass(frozen=True)
class EditableImage:
    """Verified full-resolution input/output; the manager also decodes bytes."""
    data: bytes
    mime: str
    width: int
    height: int
    sha256: str

    def __post_init__(self):
        if (type(self.data) is not bytes or not 1 <= len(self.data) <= 32 * 1024 * 1024
                or self.mime not in {'image/png', 'image/jpeg'}
                or any(type(n) is not int or not 1 <= n <= 8192 for n in (self.width,self.height))
                or self.width*self.height > 16000000
                or self.sha256 != sha256(self.data).hexdigest()):
            raise ValueError('Invalid editable image envelope')


@dataclass(frozen=True)
class ImageEditCapability:
    """Registered model envelope and worst-case token reservations per edit."""
    max_bytes: int = 32 * 1024 * 1024
    max_edge: int = 8192
    max_pixels: int = 16000000
    input_token_bound: int = 65536
    output_token_bound: int = 65536

    def __post_init__(self):
        for value, maximum in ((self.max_bytes,32*1024*1024),(self.max_edge,8192),
                               (self.max_pixels,16000000),(self.input_token_bound,1000000),
                               (self.output_token_bound,1000000)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError('Invalid image edit capability boundary')

    def public(self):
        return dict(max_bytes=self.max_bytes,max_edge=self.max_edge,max_pixels=self.max_pixels,
                    input_token_bound=self.input_token_bound,output_token_bound=self.output_token_bound,
                    mime_types=['image/png','image/jpeg'])


@dataclass(frozen=True)
class ImageEditRequest:
    image: EditableImage
    prompt: str
    model: str
    project_id: str
    batch_id: str
    actor_id: int
    timeout: float = 120
    surface: str = 'graphics_image_edit'
    preserve_dimensions: bool = True

    def __post_init__(self):
        if (type(self.image) is not EditableImage or type(self.prompt) is not str
                or not self.prompt.strip() or len(self.prompt.encode('utf-8')) > 64000
                or len(self.prompt)>32000
                or '\x00' in self.prompt or type(self.model) is not str or not self.model
                or len(self.model)>200 or '\x00' in self.model
                or any(type(value) is not str or re.fullmatch(r'[a-f0-9]{32}',value) is None for value in (self.project_id,self.batch_id))
                or type(self.actor_id) is not int or not 0<self.actor_id<(1<<53)
                or type(self.timeout) not in (float,int) or not math.isfinite(self.timeout) or not 1<=self.timeout<=600
                or self.surface!='graphics_image_edit' or type(self.preserve_dimensions) is not bool):
            raise ValueError('Invalid image edit request')


@dataclass(frozen=True)
class ImageEditResponse:
    image: EditableImage
    tokens: int = 0

    def __post_init__(self):
        if type(self.image) is not EditableImage or type(self.tokens) is not int or not 0<=self.tokens<(1<<53):
            raise ValueError('Invalid image edit response')


@dataclass(frozen=True)
class ActionContext:
    """Host-authorized identity. A global action has project_id=None."""
    project_id: str | None
    user_id: int | None
    is_admin: bool
    server_port: int | None = None


Settings = dict[str, Any]
HookPayload = dict[str, Any]
Provider = Callable[[TranslationRequest, Settings], TranslationResponse]
Hook = Callable[[HookPayload, Settings], None]
Action = Callable[[ActionContext, dict[str, Any], Settings], Any]
SettingsValidator = Callable[[Settings, bool], None]


class PluginContext:
    """Registration is staged: a failing setup never leaves half-registered hooks."""
    def __init__(self, plugin_id: str, data_dir=None, *, host=None):
        self.plugin_id = plugin_id
        self.host = host
        self.formats = {}
        self.archive_codecs = {}
        self.package_codecs = {}
        self.image_codecs = {}
        self.game_profiles = {}
        self.data_migration = None
        self.settings_migration = None
        self.startup = None
        # Optional, installation-specific persistent storage; creation is explicit.
        self.data_dir = data_dir
        self.provider = None
        self.output_token_limit = False
        self.image_input = None
        self.image_editor = None
        self.image_edit_capability = None
        self.image_edit_settings_validator = None
        self.image_edit_model_setting = None
        self.hooks = {}
        self.actions = {}
        self.challenge = None
        self.shutdown = None
        self.settings_validator = None
        self.project_transfer = None

    def register_challenge(self, render: Callable[[Settings], str],
                           verify: Callable[[str, str, Settings], bool]) -> None:
        _callback(render)
        _callback(verify)
        if self.challenge:
            raise ValueError('Register one challenge renderer and verifier')
        self.challenge = (render, verify)

    def on_shutdown(self, callback: Callable[[], None]) -> None:
        _callback(callback)
        if self.shutdown:
            raise ValueError('Register one cleanup callback')
        self.shutdown = callback

    def validate_settings(self, callback: SettingsValidator) -> None:
        _callback(callback)
        if self.settings_validator:
            raise ValueError('Register one settings validator')
        self.settings_validator = callback

    def register_provider(self, callback: Provider, *, output_token_limit: bool = False,
                          image_input: Callable[[str], ImageInputCapability | None] | None = None) -> None:
        """Declare whether this provider enforces host output budgets at its API.

        A bounded request must never be sent without its limit. Providers opt
        in only if they transmit request.max_output_tokens to the model API.
        """
        _callback(callback)
        if type(output_token_limit) is not bool:
            raise ValueError('output_token_limit must be boolean')
        if self.provider is not None:
            raise ValueError('Register exactly one callable provider per plugin')
        if image_input is not None:
            _callback(image_input)
            if not output_token_limit:
                raise ValueError('Image input requires host-enforced output limits')
        self.provider = callback
        self.output_token_limit = output_token_limit
        self.image_input = image_input

    def register_image_editor(self, callback, *, capability, validate_settings, model_setting='image_model') -> None:
        """Separate optional modality; no inference in capability callbacks."""
        _callback(callback)
        _callback(capability)
        _callback(validate_settings)
        if self.image_editor is not None or type(model_setting) is not str or not model_setting:
            raise ValueError('Register one image editor and a model-setting identity')
        self.image_editor = callback
        self.image_edit_capability = capability
        self.image_edit_settings_validator = validate_settings
        self.image_edit_model_setting = model_setting

    def on(self, event: str, callback: Hook) -> None:
        _callback(callback)
        if event not in {'translation.before', 'translation.after', 'editor.before_save', 'editor.after_save'}:
            raise ValueError(f'Unknown hook: {event}')
        self.hooks.setdefault(event, []).append(callback)

    def register_action(self, name: str, callback: Action) -> None:
        _callback(callback)
        if not isinstance(name, str) or name in self.actions:
            raise ValueError('Invalid/duplicate action')
        self.actions[name] = callback

    def register_format(self, adapter) -> None:
        from scriptneko.formats import FormatRegistry
        _callback(adapter.parse)
        _callback(adapter.render)
        if getattr(adapter, 'validate_config', None) is not None:
            _callback(adapter.validate_config)
        FormatRegistry().register(adapter)
        if not adapter.format_id.startswith(self.plugin_id + ":") or adapter.format_id in self.formats:
            raise ValueError("Format ID must be unique and namespaced as plugin_id:name")
        self.formats[adapter.format_id] = adapter

    def _game_asset_registration(self, kind, value, identity):
        from scriptneko.game_assets import GameAssetRegistry
        registry = GameAssetRegistry()
        getattr(registry, "register_" + kind)(value)
        target = getattr(self, {"archive_codec": "archive_codecs", "package_codec": "package_codecs", "image_codec": "image_codecs", "game_profile": "game_profiles"}[kind])
        if not identity.startswith(self.plugin_id + ":") or identity in target:
            raise ValueError("Game asset identity must be unique and namespaced as plugin_id:name")
        target[identity] = value

    def register_archive_codec(self, codec) -> None:
        self._game_asset_registration("archive_codec", codec, getattr(codec, "codec_id", ""))

    def register_package_codec(self, codec) -> None:
        self._game_asset_registration("package_codec", codec, getattr(codec, "codec_id", ""))

    def register_image_codec(self, codec) -> None:
        self._game_asset_registration("image_codec", codec, getattr(codec, "codec_id", ""))

    def register_game_profile(self, profile) -> None:
        self._game_asset_registration("game_profile", profile, getattr(profile, "profile_id", ""))

    def on_start(self, callback: Callable[[], None]) -> None:
        _callback(callback)
        if self.startup:
            raise ValueError("Register one startup callback")
        self.startup = callback

    def migrate_data(self, callback: Callable[[int, dict], dict]) -> None:
        _callback(callback)
        if self.data_migration:
            raise ValueError("Register one data migration")
        self.data_migration = callback

    def migrate_settings(self, callback: Callable[[int, dict], dict]) -> None:
        _callback(callback)
        if self.settings_migration:
            raise ValueError("Register one settings migration")
        self.settings_migration = callback

    def register_project_transfer(self, *, data_version: int, export: 'ProjectExporter',
                                  validate: 'ProjectValidator', import_data: 'ProjectImporter',
                                  remap: 'ProjectRemapper') -> None:
        """Opt in to portable project content using four pure sync callbacks.

        Export must build an explicit allowlist from project storage. Settings,
        installation storage, credentials and arbitrary code are never inputs.
        Portable data_version is independent from the native storage version.
        """
        from .project_transfer import ProjectTransfer
        if type(data_version) is not int or not 0 <= data_version <= 2147483647:
            raise ValueError('Portable data version must be a nonnegative integer')
        if self.project_transfer is not None:
            raise ValueError('Register one project transfer handler')
        for callback in (export, validate, import_data, remap):
            _callback(callback)
        self.project_transfer = ProjectTransfer(data_version, export, validate, import_data, remap)
