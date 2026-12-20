"""Plain release copy and sanitized raster banners, with fixed output limits."""
import base64
import binascii
from io import BytesIO
import re
import warnings

from .errors import PatchError

BANNER_LIMIT = 2 * 1024**2
FIELDS = {'title': 160, 'version': 40, 'author': 120, 'welcome': 4000,
          'instructions': 4000, 'changelog': 4000, 'credits': 4000, 'completion': 2000,
          'readme_text': 20000}
COLOR_FIELDS = frozenset(('background', 'surface', 'field', 'text', 'muted', 'border', 'accent_text', 'progress'))
ICON_LIMIT = 512 * 1024


def normalize_branding(value):
    if type(value) is not dict or set(value) - (set(FIELDS) | {'accent', 'banner', 'colors', 'icon'}):
        raise PatchError('invalid_branding')
    result = {}
    for name, limit in FIELDS.items():
        # Keep the frozen intent of existing releases unchanged when this new
        # optional override was not supplied by their author.
        if name == 'readme_text' and name not in value:
            continue
        text = value.get(name, '')
        if (type(text) is not str or len(text) > limit
                or any(ord(c) < 32 and c not in '\n\r\t' or 0xD800 <= ord(c) <= 0xDFFF for c in text)):
            raise PatchError('invalid_branding')
        result[name] = text.replace('\r\n', '\n').replace('\r', '\n').strip()
    if not result['title'] or not result['version']:
        raise PatchError('invalid_branding')
    accent = value.get('accent', '#8b5cf6')
    if type(accent) is not str or not re.fullmatch(r'#[0-9a-fA-F]{6}', accent):
        raise PatchError('invalid_branding')
    result['accent'] = accent.lower()
    colors = value.get('colors', {})
    if (type(colors) is not dict or set(colors) - COLOR_FIELDS
            or any(type(color) is not str or not re.fullmatch(r'#[0-9a-fA-F]{6}', color) for color in colors.values())):
        raise PatchError('invalid_branding')
    # Keep old command normalization byte-for-byte compatible: an absent
    # palette must not change a frozen 1.0 release's replay fingerprint.
    if 'colors' in value:
        result['colors'] = {name: color.lower() for name, color in colors.items()}
    banner = value.get('banner')
    result['banner'] = None
    if banner is not None:
        if (type(banner) is not dict or set(banner) != {'mime', 'data'}
                or banner['mime'] not in ('image/png', 'image/jpeg') or type(banner['data']) is not str
                or len(banner['data']) > 4 * ((BANNER_LIMIT + 2) // 3)):
            raise PatchError('invalid_banner')
        from PIL import Image, ImageOps
        try:
            raw = base64.b64decode(banner['data'], validate=True)
            if not 0 < len(raw) <= BANNER_LIMIT:
                raise PatchError('invalid_banner')
            # The server alone decodes uploads. The offline runtime displays only
            # this host-produced, metadata-free, fixed-dimension PNG.
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(BytesIO(raw)) as image:
                    if (image.format not in ('PNG', 'JPEG') or image.width * image.height > 20_000_000
                            or image.width < 1 or image.height < 1
                            or banner['mime'] != ('image/png' if image.format == 'PNG' else 'image/jpeg')):
                        raise PatchError('invalid_banner')
                    image.load()
                    clean = ImageOps.fit(ImageOps.exif_transpose(image).convert('RGB'), (1160, 290))
                    output = BytesIO()
                    clean.save(output, 'PNG')
                    raw = output.getvalue()
            if len(raw) > BANNER_LIMIT:
                raise PatchError('invalid_banner')
            result['banner'] = {'mime': 'image/png', 'data': base64.b64encode(raw).decode('ascii')}
        except (ValueError, binascii.Error, OSError, Warning, Image.DecompressionBombError) as error:
            raise PatchError('invalid_banner') from error
    if value.get('icon') is not None:
        result['icon'] = normalize_icon(value['icon'])
    return result


def normalize_icon(value):
    if value is None:
        return None
    if (type(value) is not dict or set(value) != {'mime', 'data'}
            or value['mime'] != 'image/png' or type(value['data']) is not str
            or not 0 < len(value['data']) <= 4 * ((ICON_LIMIT + 2) // 3)):
        raise PatchError('invalid_icon')
    from PIL import Image, ImageOps
    try:
        raw = base64.b64decode(value['data'], validate=True)
        if not 0 < len(raw) <= ICON_LIMIT:
            raise PatchError('invalid_icon')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as source:
                if source.format != 'PNG' or not 1 <= source.width * source.height <= 20_000_000:
                    raise PatchError('invalid_icon')
                source.load()
                with ImageOps.exif_transpose(source) as oriented, oriented.convert('RGBA') as rgba:
                    fitted = (ImageOps.contain(rgba, (256, 256), Image.Resampling.LANCZOS)
                              if rgba.width > 256 or rgba.height > 256 else rgba.copy())
                    with fitted:
                        with Image.new('RGBA', (256, 256), (0, 0, 0, 0)) as clean:
                            clean.paste(fitted, ((256 - fitted.width) // 2, (256 - fitted.height) // 2))
                            output = BytesIO()
                            clean.save(output, 'PNG')
                            raw = output.getvalue()
        if len(raw) > ICON_LIMIT:
            raise PatchError('invalid_icon')
        return {'mime': 'image/png', 'data': base64.b64encode(raw).decode('ascii')}
    except (ValueError, binascii.Error, OSError, Warning, Image.DecompressionBombError) as error:
        raise PatchError('invalid_icon') from error
