"""One bounded Images API edit; never retry a possibly paid request."""
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
import math
import time

from PIL import Image
import requests

from scriptneko.sdk import EditableImage,ImageEditCapability,ImageEditResponse,PluginError

MODELS={'gpt-image-2.5-sunburst','gpt-image-2.5-sunburst-2026-09-08',
        'gpt-image-2.5-flare','gpt-image-2.5-flare-2026-09-08'}
MAX_RESPONSE=48*1024*1024


def image_edit_capability(model):
    # n=1, quality=high, PNG, maximum3840x2160 output; reserve conservatively.
    return ImageEditCapability(input_token_bound=65536,output_token_bound=65536) if model in MODELS else None


def _size(image):
    width,height=image.width,image.height
    ratio=width/height
    if ratio<1/3 or ratio>3:
        return 'auto'
    factor=min(1,3840/max(width,height),math.sqrt(8294400/(width*height)))
    if width*height*factor*factor<655360:
        factor=math.sqrt(655360/(width*height))
    width=max(16,round(width*factor/16)*16)
    height=max(16,round(height*factor/16)*16)
    while width*height<655360:
        width+=16
    return f'{width}x{height}' if 1/3<=width/height<=3 and max(width,height)<=3840 and width*height<=8294400 else 'auto'


def validate_image_edit_settings(settings):
    if not settings.get('api_key'):
        raise PluginError('OpenAI: configure an API key in Plugins.',code='input')
    if image_edit_capability(settings.get('image_model')) is None:
        raise PluginError('OpenAI: select a supported image editing model.',code='image_unsupported')


def edit_image(request,settings):
    if len(request.prompt)>32000:
        raise PluginError('OpenAI: image editing prompt exceeds 32000 characters.',code='input')
    if image_edit_capability(request.model) is None:
        raise PluginError('OpenAI: selected model cannot edit images.',code='image_unsupported')
    key=settings.get('api_key')
    if not key:
        raise PluginError('OpenAI: configure an API key in Plugins.',code='input')
    response=None;deadline=time.monotonic()+request.timeout
    try:
        response=requests.post('https://api.openai.com/v1/images/edits',
            headers={'Authorization':f'Bearer {key}'},
            files={'image':('source.png',request.image.data,request.image.mime)},
            data={'model':request.model,'prompt':request.prompt,'n':'1','quality':'high',
                  'size':_size(request.image),'output_format':'png'},
            timeout=request.timeout,stream=True)
        if response.status_code!=200:
            raise PluginError(f'OpenAI image edit HTTP {response.status_code}.',
                code='rate_limit' if response.status_code==429 else 'provider',
                uncertain=response.status_code>=500 or response.status_code==408)
        raw=bytearray()
        for chunk in response.iter_content(128*1024):
            if time.monotonic()>deadline:
                raise PluginError('OpenAI image editing exceeded its response deadline.',code='uncertain',uncertain=True)
            raw.extend(chunk)
            if len(raw)>MAX_RESPONSE:
                raise PluginError('OpenAI image edit exceeded its response boundary.',code='response_too_large',uncertain=True)
        try:
            result=json.loads(raw)
            rows=result['data']
            if type(rows) is not list or len(rows)!=1 or type(rows[0].get('b64_json')) is not str:
                raise ValueError()
            encoded=rows[0]['b64_json']
            if len(encoded)>45*1024*1024:
                raise ValueError()
            data=b64decode(encoded,validate=True)
            if not 1<=len(data)<=32*1024*1024:
                raise ValueError()
            with Image.open(BytesIO(data),formats=('PNG',)) as image:
                width,height=image.size
            output=EditableImage(data,'image/png',width,height,sha256(data).hexdigest())
            tokens=(result.get('usage') or {}).get('total_tokens',0)
            if type(tokens) is not int or tokens<0:
                raise ValueError()
            return ImageEditResponse(output,tokens)
        except (ValueError,TypeError,KeyError,AttributeError,OSError):
            raise PluginError('OpenAI returned an invalid image edit.',code='response_invalid',uncertain=True) from None
    except requests.RequestException:
        raise PluginError('OpenAI image editing outcome is uncertain; inspect before retrying.',code='uncertain',uncertain=True) from None
    finally:
        if response is not None:
            response.close()
