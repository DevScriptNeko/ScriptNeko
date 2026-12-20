"""Canonical durable JSON representation of immutable provider request DTOs.

SDK image data is bytes in memory and standard padded base64 in JSON. The wire
record has exactly the DTO's fields; aliases, coercions and unknown properties
are rejected. Parsing a persisted record never changes its text or budgets.
"""
import base64
from dataclasses import fields
import math
import re

from scriptneko.languages import locale
from scriptneko.paths import components
from scriptneko.sdk import PluginError, ProviderImage, TranslationRequest
from .provider_images import verify_provider_image

_REQUEST_ORDER = tuple(field.name for field in fields(TranslationRequest))
_REQUEST_FIELDS = frozenset(_REQUEST_ORDER)
_IMAGE_ORDER = tuple(field.name for field in fields(ProviderImage))
_IMAGE_FIELDS = frozenset(_IMAGE_ORDER)
_IMAGE_BYTES = 128 * 1024
_BASE64_CHARS = 4 * ((_IMAGE_BYTES + 2) // 3)
_ID = re.compile(r'[a-f0-9]{32}\Z')


def _invalid():
    raise PluginError('Persisted provider request record is invalid', code='input') from None


def _image(value):
    if type(value) is not dict or set(value) != _IMAGE_FIELDS:
        _invalid()
    encoded = value['data']
    if type(encoded) is not str or not 1 <= len(encoded) <= _BASE64_CHARS:
        _invalid()
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > _IMAGE_BYTES or base64.b64encode(raw).decode('ascii') != encoded:
            _invalid()
        image = ProviderImage(**(value | {'data': raw}))
        verify_provider_image(image)
        return image
    except (ValueError, TypeError, UnicodeError, PluginError):
        _invalid()


def request_from_record(value):
    """Hydrate only the current JSON record; do not repair historical schemas."""
    if type(value) is not dict or set(value) != _REQUEST_FIELDS:
        _invalid()
    for name in ('system', 'user', 'file_key', 'batch_id', 'surface', 'source_locale', 'target_locale'):
        if type(value[name]) is not str:
            _invalid()
        try:
            value[name].encode('utf-8')
        except UnicodeError:
            _invalid()
    if (value['project_id'] is not None and
            (type(value['project_id']) is not str or not _ID.fullmatch(value['project_id']))):
        _invalid()
    if not value['file_key'] or not _ID.fullmatch(value['batch_id']) or not value['surface']:
        _invalid()
    try:
        if '/'.join(components(value['file_key'])) != value['file_key']:
            _invalid()
    except ValueError:
        _invalid()
    if (type(value['timeout']) not in (int, float) or not 1 <= value['timeout'] <= 300
            or not math.isfinite(value['timeout'])
            or type(value['attempt']) is not int or value['attempt'] < 0
            or value['actor_id'] is not None and (type(value['actor_id']) is not int or not 0 < value['actor_id'] < 2**63)
            or value['max_output_tokens'] is not None and (type(value['max_output_tokens']) is not int or value['max_output_tokens'] < 1)):
        _invalid()
    try:
        if any(locale(value[key]) != value[key] for key in ('source_locale', 'target_locale')):
            _invalid()
    except ValueError:
        _invalid()
    if type(value['images']) is not list or len(value['images']) > 10:
        _invalid()
    if value['images'] and value['max_output_tokens'] is None:
        _invalid()
    images = tuple(_image(item) for item in value['images'])
    return TranslationRequest(**(value | {'images': images}))


def request_to_record(request):
    """Serialize the same canonical contract used by durable hydration."""
    if type(request) is not TranslationRequest or type(request.images) is not tuple or len(request.images) > 10:
        _invalid()
    record = {name: getattr(request, name) for name in _REQUEST_ORDER}
    images = []
    for image in request.images:
        if type(image) is not ProviderImage or type(image.data) is not bytes or len(image.data) > _IMAGE_BYTES:
            _invalid()
        images.append({name: base64.b64encode(image.data).decode('ascii') if name == 'data' else getattr(image, name)
                       for name in _IMAGE_ORDER})
    record['images'] = images
    if request_from_record(record) != request:
        _invalid()
    return record
