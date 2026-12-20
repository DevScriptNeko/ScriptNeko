"""Per-application adapter registry. Registration does not execute file I/O."""

from collections.abc import Mapping
from .contracts import FormatError, validate_document, MAX_DOCUMENT_BYTES, MAX_UNIT_CHARACTERS


class _CancellationRaised(Exception):
    def __init__(self, original):
        self.original = original


class _CancellationBridge:
    """Keep host cancellation errors distinct from malformed format errors."""
    def __init__(self, source):
        self.source = source

    def check(self):
        try:
            method = getattr(self.source, "check", None)
            if callable(method):
                method()
            elif callable(self.source):
                if self.source():
                    raise FormatError("cancelled", "Format operation was cancelled")
            else:
                raise FormatError("contract", "Cancellation must be a checker or predicate")
        except BaseException as error:
            raise _CancellationRaised(error) from error


class FormatRegistry:
    def __init__(self):
        self._adapters = {}

    def register(self, adapter):
        identity = getattr(adapter, "format_id", None)
        if (
            not isinstance(identity, str)
            or not identity
            or type(getattr(adapter, "api_version", None)) is not int
            or adapter.api_version != 1
        ):
            raise FormatError("version", "Adapter requires an ID and api_version=1")
        if identity in self._adapters:
            raise FormatError(
                "duplicate_adapter", "Adapter ID already registered", identity
            )
        if not callable(getattr(adapter, "parse", None)) or not callable(
            getattr(adapter, "render", None)
        ):
            raise FormatError(
                "contract", "Adapter must implement parse and render", identity
            )
        self._adapters[identity] = adapter

    def get(self, identity):
        try:
            return self._adapters[identity]
        except KeyError as exc:
            raise FormatError(
                "unknown_format", "Unknown format adapter", str(identity)
            ) from exc

    def parse(self, identity, raw, config):
        return self._parse(identity, raw, config, None)

    def parse_cancellable(self, identity, raw, config, cancellation):
        return self._parse(identity, raw, config, cancellation)

    def _parse(self, identity, raw, config, cancellation):
        if not isinstance(raw, bytes) or len(raw) > MAX_DOCUMENT_BYTES:
            raise FormatError("limit", "Input must be bytes up to 64 MiB")
        adapter = self.get(identity)
        try:
            method = getattr(adapter, "parse_with_cancellation", None)
            parsed = (method(raw, config, _CancellationBridge(cancellation))
                      if cancellation is not None and callable(method)
                      else adapter.parse(raw, config))
            document = validate_document(parsed)
        except _CancellationRaised as error:
            raise error.original
        except FormatError:
            raise
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise FormatError("parse", "Invalid document structure", identity) from exc
        if document.format_id != identity or document.raw != raw:
            raise FormatError("contract", "Adapter changed snapshot identity")
        return document

    def render(self, document, translations, config):
        return self._render(document, translations, config, None)

    def render_cancellable(self, document, translations, config, cancellation):
        return self._render(document, translations, config, cancellation)

    def _render(self, document, translations, config, cancellation):
        if not isinstance(translations, Mapping):
            raise FormatError("text", "Translations must be a key to text mapping")
        keys = {u.key for u in document.units}
        total_bytes = 0
        for key, text in translations.items():
            if key not in keys:
                raise FormatError(
                    "unknown_key",
                    "Translation key is not present in snapshot",
                    str(key),
                )
            if not isinstance(text, str) or len(text) > MAX_UNIT_CHARACTERS:
                raise FormatError(
                    "text", "Translation must be text up to 1000000 characters", key
                )
            try:
                total_bytes += len(text.encode('utf-8'))
            except UnicodeError as error:
                raise FormatError('text', 'Translation must contain valid Unicode text', key) from error
            if total_bytes > MAX_DOCUMENT_BYTES:
                raise FormatError('limit', 'Translation text exceeds the 64 MiB document budget')
        if not translations:
            return document.raw
        adapter = self.get(document.format_id)
        method = getattr(adapter, "render_with_cancellation", None)
        try:
            rendered = (method(document, translations, config, _CancellationBridge(cancellation))
                        if cancellation is not None and callable(method)
                        else adapter.render(document, translations, config))
        except _CancellationRaised as error:
            raise error.original
        if not isinstance(rendered, bytes) or len(rendered) > MAX_DOCUMENT_BYTES:
            raise FormatError("limit", "Output exceeds 64 MiB or is not bytes")
        return rendered

    def identify(self, raw, recipes):
        """Return all matches; the caller must resolve ambiguity explicitly."""
        matches, diagnostics = [], []
        for recipe in recipes:
            try:
                document = self.parse(recipe["template_type"], raw, recipe["config"])
                if document.units:
                    matches.append(recipe["name"])
            except FormatError as exc:
                diagnostics.append(exc.diagnostic)
        return matches, tuple(diagnostics)
