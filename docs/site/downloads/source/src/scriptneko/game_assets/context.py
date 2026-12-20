"""Explicit immutable language intent for a native package projection."""
from dataclasses import dataclass

from scriptneko.languages import locale
from .contracts import GameAssetError

MAX_NATIVE_LOCALE_BYTES = 128


def _locale(value):
    if type(value) is not str or len(value) > MAX_NATIVE_LOCALE_BYTES:
        raise GameAssetError('context', 'Native package languages require canonical bounded tags')
    try:
        if locale(value) != value:
            raise ValueError('Noncanonical language tag')
    except ValueError as error:
        raise GameAssetError('context', 'Native package languages require canonical bounded tags') from error
    return value


@dataclass(frozen=True, slots=True)
class NativePackageContext:
    """Language intent only; no paths, project handles or implicit defaults."""
    source_locale: str
    target_locale: str

    def __post_init__(self):
        _locale(self.source_locale)
        _locale(self.target_locale)


def native_context_to_dict(context):
    """Return one fresh canonical shape, revalidating even a forged value."""
    if type(context) is not NativePackageContext:
        raise GameAssetError('context', 'A NativePackageContext value is required')
    return {'source_locale': _locale(getattr(context, 'source_locale', None)),
            'target_locale': _locale(getattr(context, 'target_locale', None))}


def native_context_from_dict(value):
    """Read exactly the current two-key shape; legacy inference is forbidden."""
    if type(value) is not dict or len(value) != 2 or set(value) != {'source_locale', 'target_locale'}:
        raise GameAssetError('context', 'Native package context requires exactly two language tags')
    return NativePackageContext(value['source_locale'], value['target_locale'])
