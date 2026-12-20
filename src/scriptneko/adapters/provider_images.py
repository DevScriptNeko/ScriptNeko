"""One bounded, metadata-free image envelope shared by internal chat and MCP."""
from hashlib import sha256
from io import BytesIO

from PIL import Image, ImageOps

from scriptneko.sdk import ProviderImage, PluginError
from scriptneko.adapters.image_validation import decoder_slot, validate_upload


def verify_provider_image(value):
    try:
        with Image.open(BytesIO(value.data)) as image:
            if image.size!=(value.width,value.height) or image.getexif() or getattr(image,'n_frames',1)!=1:
                raise ValueError()
        mime=validate_upload(value.data)
        if mime!=value.mime:
            raise ValueError()
    except Exception:
        raise PluginError('Provider image is invalid',code='input') from None


def prepare_provider_image(data):
    """Separate derivative, preserving the original and removing all metadata."""
    if type(data) is not bytes or len(data)>32*1024*1024:
        raise PluginError('Image source exceeds processing limits',code='input')
    mime=validate_upload(data)
    if mime not in {'image/png','image/jpeg'}:
        raise PluginError('Expected PNG or JPEG graphics',code='input')
    with decoder_slot(),Image.open(BytesIO(data)) as source:
        if getattr(source,'n_frames',1)!=1:
            raise PluginError('AI image input requires a single static image',code='input')
        # Composite alpha onto a neutral surface: text does not disappear on a
        # transparent background when the provider decodes the JPEG derivative.
        source=ImageOps.exif_transpose(source).convert('RGBA')
        canvas=Image.new('RGBA',source.size,'#f1f1f1')
        canvas.alpha_composite(source)
        canvas=canvas.convert('RGB')
        canvas.thumbnail((1024,1024),Image.Resampling.LANCZOS)
        for edge in (1024,768,512):
            canvas.thumbnail((edge,edge),Image.Resampling.LANCZOS)
            for quality in (88,72,55):
                output=BytesIO()
                canvas.save(output,format='JPEG',quality=quality,optimize=True)
                result=output.getvalue()
                if len(result)<=64*1024:
                    return ProviderImage(result,'image/jpeg',canvas.width,canvas.height,sha256(result).hexdigest())
    raise PluginError('Image cannot fit the bounded preview envelope',code='input')
