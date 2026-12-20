"""Metadata-free image editing envelopes, separate from reduced vision previews."""
from hashlib import sha256
from io import BytesIO

from PIL import Image,ImageOps

from scriptneko.sdk import EditableImage,PluginError
from scriptneko.adapters.image_validation import validate_upload,decoder_slot,check_dimensions


def verify_editable_image(value):
    if type(value) is not EditableImage:
        raise PluginError('Invalid editable image',code='input')
    try:
        if validate_upload(value.data)!=value.mime:
            raise ValueError()
        with decoder_slot(),Image.open(BytesIO(value.data),formats=('PNG','JPEG')) as image:
            if image.size!=(value.width,value.height) or image.getexif() or getattr(image,'n_frames',1)!=1:
                raise ValueError()
    except Exception:
        raise PluginError('Editable image cannot be verified',code='input') from None


def prepare_editable_image(data,*,size=None):
    """Strip metadata. Optional normalization is explicit in the job result."""
    if type(data) is not bytes or not 1<=len(data)<=32*1024*1024:
        raise PluginError('Editable image exceeds the byte boundary',code='input')
    mime=validate_upload(data)
    if mime not in ('image/png','image/jpeg'):
        raise PluginError('Editable images must be PNG/JPEG',code='input')
    with decoder_slot(),Image.open(BytesIO(data),formats=('PNG','JPEG')) as source:
        check_dimensions(source)
        if getattr(source,'n_frames',1)!=1:
            raise PluginError('Image editing requires a static image',code='input')
        source=ImageOps.exif_transpose(source).convert('RGBA')
        if size is not None:
            width,height=size
            if any(type(n) is not int or not 1<=n<=8192 for n in size) or width*height>16000000:
                raise PluginError('Invalid normalized image size',code='input')
            # Fit preserves proportions; never stretch the returned artwork.
            source=ImageOps.fit(source,size,method=Image.Resampling.LANCZOS)
        result=BytesIO()
        source.save(result,format='PNG',optimize=True)
        raw=result.getvalue()
    if len(raw)>32*1024*1024:
        raise PluginError('Normalized image exceeds the byte boundary',code='input')
    return EditableImage(raw,'image/png',source.width,source.height,sha256(raw).hexdigest())
