"""Safe presentation overrides: tokens and local raster identities, never CSS."""
import re

from .projects import ProjectError

TOKENS = ('primary', 'bg', 'surface', 'sidebar', 'text', 'text-soft', 'border')
IMAGE_SLOTS = ('sidebar', 'topbar')


def default_customization():
    return {'palettes': {'light': {}, 'dark': {}},
            'images': {'sidebar': None, 'topbar': None}}


def validate_customization(value):
    if not isinstance(value, dict) or set(value) != {'palettes', 'images'}:
        raise ProjectError('invalid', 'Expected appearance palettes and images')
    palettes = value['palettes']
    if not isinstance(palettes, dict) or set(palettes) != {'light', 'dark'}:
        raise ProjectError('invalid', 'Expected light and dark palettes')
    for colors in palettes.values():
        if not isinstance(colors, dict) or set(colors) - set(TOKENS):
            raise ProjectError('invalid', 'Unsupported appearance color')
        if any(not isinstance(color, str) or not re.fullmatch('#[0-9a-fA-F]{6}', color)
               for color in colors.values()):
            raise ProjectError('invalid', 'Expected six-digit hexadecimal colors')
    images = value['images']
    if not isinstance(images, dict) or set(images) != set(IMAGE_SLOTS):
        raise ProjectError('invalid', 'Unsupported appearance image slot')
    if any(identity is not None and (not isinstance(identity, str)
           or not re.fullmatch('[0-9a-f]{64}', identity)) for identity in images.values()):
        raise ProjectError('invalid', 'Expected a local appearance image ID')
    return value
