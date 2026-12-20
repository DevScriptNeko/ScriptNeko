"""Original-based native-resolution tiles for vision analysis, with pixel maps.

This deliberately does not use the small chat preview derivative. Every model
image is independently bounded by the existing provider SDK and capability.
Decoding/encoding happens outside metadata writers and under the shared pool.
"""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import math

from PIL import Image, ImageOps

from scriptneko.adapters.image_validation import decoder_slot, validate_upload
from scriptneko.domain.graphic_text_analysis import (
    PREPROCESSING_VERSION, rectangle_coverage, validate_analysis_evidence,
)
from scriptneko.sdk import ProviderImage, PluginError, ImageInputCapability


@dataclass(frozen=True)
class PreparedGraphicAnalysis:
    images: tuple[ProviderImage, ...]
    evidence: dict


def _capability(value):
    if type(value) is ImageInputCapability:
        value = value.public()
    if (type(value) is not dict or set(value) != {'max_images', 'max_bytes', 'max_edge',
            'input_token_bound', 'mime_types'} or type(value['mime_types']) is not list
            or not value['mime_types'] or any(type(mime) is not str for mime in value['mime_types'])
            or len(set(value['mime_types'])) != len(value['mime_types'])
            or set(value['mime_types']) - {'image/png', 'image/jpeg'}):
        raise PluginError('Invalid registered image-analysis capability', code='input')
    try:
        ImageInputCapability(**{key:value[key] for key in ('max_images', 'max_bytes', 'max_edge', 'input_token_bound')})
    except (ValueError, TypeError):
        raise PluginError('Invalid registered image-analysis capability', code='input') from None
    if value['max_edge'] < 64:
        raise PluginError('Registered analysis image size is too small to inspect text', code='input')
    return value


def _positions(length, edge):
    if length <= edge:
        return [0]
    # A 32px overlap protects words lying on tile edges; the final tile remains
    # full-sized, with no duplicated tiny strip at the image boundary.
    step = max(1, edge-min(32, edge//8))
    positions = list(range(0, length-edge+1, step))
    if positions[-1] != length-edge:
        positions.append(length-edge)
    return positions


def _selection(count, limit):
    if count <= limit:
        return list(range(count))
    if limit == 1:
        return [count//2]
    # Distributed deterministic sampling, explicitly marked incomplete. A scan
    # budget must not silently inspect only the top-left corner of large art.
    return [round(index*(count-1)/(limit-1)) for index in range(limit)]


def _encode(tile, capability):
    allowed, maximum = capability['mime_types'], capability['max_bytes']
    candidate = tile
    while True:
        # PNG preserves small text exactly when its byte budget permits it.
        if 'image/png' in allowed:
            output = BytesIO()
            candidate.save(output, format='PNG', optimize=True)
            if len(output.getvalue()) <= maximum:
                return output.getvalue(), 'image/png', candidate.size
        if 'image/jpeg' in allowed:
            for quality in (95, 90, 85, 80):
                output = BytesIO()
                # Keep 4:4:4 text edges. Pillow's optimized JPEG encoder can
                # overflow its buffer on high-entropy 4:4:4 input; ordinary
                # encoding is bounded and avoids a global MAXBLOCK mutation.
                candidate.save(output, format='JPEG', quality=quality, optimize=False, subsampling=0)
                if len(output.getvalue()) <= maximum:
                    return output.getvalue(), 'image/jpeg', candidate.size
        if max(candidate.size) <= 64:
            raise PluginError('Registered image limit cannot preserve a useful analysis tile', code='input')
        # Capability-constrained last resort, never hidden from the QA contract.
        width, height = max(1, math.floor(candidate.width*.8)), max(1, math.floor(candidate.height*.8))
        candidate = tile.resize((width, height), Image.Resampling.LANCZOS)


def prepare_analysis_images(data, capability, *, max_tiles=10):
    """Return immutable provider images and bounded evidence for one original.

The returned dimensions/boxes refer to the oriented original used for display.
Raw file dimensions and original EXIF orientation are recorded for consumers
that need to map back to file pixels. No metadata is sent to the model.
"""
    capability = _capability(capability)
    if type(max_tiles) is not int or not 1 <= max_tiles <= 10:
        raise PluginError('Choose one to ten analysis tiles', code='input')
    if type(data) is not bytes or not 1 <= len(data) <= 32*1024*1024:
        raise PluginError('Graphic source exceeds processing limits', code='input')
    mime = validate_upload(data)
    if mime not in {'image/png', 'image/jpeg'}:
        raise PluginError('Graphic analysis requires PNG or JPEG', code='input')
    original_sha = sha256(data).hexdigest()
    with decoder_slot(), Image.open(BytesIO(data)) as original:
        if getattr(original, 'n_frames', 1) != 1:
            raise PluginError('Graphic analysis requires a static image', code='input')
        raw_width, raw_height = original.size
        orientation = original.getexif().get(274, 1)
        if type(orientation) is not int or not 1 <= orientation <= 8:
            orientation = 1
        source = ImageOps.exif_transpose(original).convert('RGBA')
        canvas = Image.new('RGBA', source.size, '#808080')
        canvas.alpha_composite(source)
        canvas = canvas.convert('RGB')
        width, height = canvas.size
        edge = capability['max_edge']
        rectangles = [(x, y, min(edge, width-x), min(edge, height-y))
                      for y in _positions(height, edge) for x in _positions(width, edge)]
        selected = _selection(len(rectangles), min(max_tiles, capability['max_images']))
        images, mappings = [], []
        for index, chosen in enumerate(selected):
            x, y, tile_width, tile_height = rectangles[chosen]
            tile = canvas.crop((x, y, x+tile_width, y+tile_height))
            content, prepared_mime, size = _encode(tile, capability)
            digest = sha256(content).hexdigest()
            images.append(ProviderImage(content, prepared_mime, *size, digest))
            mappings.append(dict(index=index, x=x, y=y, width=tile_width, height=tile_height,
                                 input_width=size[0], input_height=size[1], sha256=digest,
                                 resolution_reduced=size != (tile_width, tile_height)))
        coverage = rectangle_coverage([rectangles[index] for index in selected], width, height)
        evidence = dict(original_sha256=original_sha, width=width, height=height,
                        raw_width=raw_width, raw_height=raw_height, orientation=orientation,
                        preprocessing_version=PREPROCESSING_VERSION, tiles=mappings,
                        scope_coverage=coverage, total_tiles=len(rectangles),
                        truncated=coverage < 1 or len(rectangles) > len(selected)
                                  or any(tile['resolution_reduced'] for tile in mappings))
    return PreparedGraphicAnalysis(tuple(images), validate_analysis_evidence(evidence))
