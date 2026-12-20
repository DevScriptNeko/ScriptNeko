import requests
from base64 import b64encode
from scriptneko.sdk import PluginError, TranslationResponse, ImageInputCapability


def image_input(model):
    # Verified families only. Custom names remain text-only until this plugin
    # defines their processing envelope; the host knows no provider names.
    verified={'gpt-6.3-astra','gpt-6.2-astra','gpt-6.2-sol','gpt-6.1-terra','gpt-6-luna',
              'gpt-6-astra','gpt-5.6-sol','gpt-5.6-terra','gpt-5.6-luna',
              'gpt-5.5','gpt-5.4','gpt-5.4-mini','gpt-5.4-nano','gpt-5.2',
              'gpt-5.1','gpt-4.1','gpt-4.1-mini','gpt-4o','gpt-4o-mini'}
    return ImageInputCapability(max_images=10,input_token_bound=32768) if model in verified else None


def parse_response(data):
    if not isinstance(data, dict):
        raise PluginError('OpenAI: malformed response.', True)
    if any(data.get(key) is not None and not isinstance(data[key], dict)
           for key in ('incomplete_details', 'error')):
        raise PluginError('OpenAI: malformed response metadata.', True)
    status = data.get('status')
    if status == 'incomplete':
        reason = (data.get('incomplete_details') or {}).get('reason')
        if reason == 'max_output_tokens':
            raise PluginError('OpenAI: output was truncated. Increase the output limit or reduce batch size.')
        raise PluginError('OpenAI: response is incomplete; no partial translation was accepted.')
    if data.get('error') or status in ('failed', 'cancelled', 'queued', 'in_progress'):
        code = (data.get('error') or {}).get('code')
        raise PluginError('OpenAI: response did not complete.', code in ('server_error', 'rate_limit_exceeded'))
    parts = []
    try:
        for item in data.get('output', []):
            if item.get('type') != 'message':
                continue
            if item.get('status') == 'incomplete':
                raise PluginError('OpenAI: message was truncated.')
            for part in item.get('content', []):
                if part.get('type') == 'refusal':
                    raise PluginError('OpenAI: the provider refused this request.')
                if part.get('type') == 'output_text':
                    if not isinstance(part.get('text'), str):
                        raise ValueError('Expected text')
                    parts.append(part['text'])
        text = ''.join(parts)
        if not text.strip():
            raise PluginError('OpenAI: empty text response.', True)
        return TranslationResponse(text, (data.get('usage') or {}).get('total_tokens') or 0)
    except (KeyError, TypeError, AttributeError, ValueError):
        raise PluginError('OpenAI: malformed response from provider.', True) from None


def generate(request, settings):
    key = settings.get('api_key')
    if not key:
        raise PluginError('OpenAI: configure an API key in Plugins.')
    payload = {'model': settings['model'], 'instructions': request.system,
               'input': request.user, 'store': False}
    if request.surface == 'ai_assistant':
        payload['text'] = {'format': {'type': 'json_object'}}
    if request.images:
        if image_input(settings['model']) is None or request.max_output_tokens is None:
            raise PluginError('OpenAI: selected model cannot accept bounded image input.',code='image_unsupported')
        content=[{'type':'input_text','text':request.user}]
        content.extend({'type':'input_image','detail':'high',
            'image_url':'data:'+image.mime+';base64,'+b64encode(image.data).decode('ascii')} for image in request.images)
        payload['input']=[{'role':'user','content':content}]
    # GPT-6 uses provider-selected reasoning. Sampling parameters are
    # incompatible with reasoning efforts other than none.
    if settings.get('send_temperature', True) and not settings['model'].startswith(('gpt-6-', 'gpt-6.')):
        payload['temperature'] = settings.get('temperature', 1.0)
    if settings.get('max_output_tokens', 0):
        payload['max_output_tokens'] = settings['max_output_tokens']
    if request.max_output_tokens is not None:
        configured = payload.get('max_output_tokens', 0)
        payload['max_output_tokens'] = min(configured, request.max_output_tokens) if configured else request.max_output_tokens
    response = None
    try:
        response = requests.post(
            'https://api.openai.com/v1/responses',
            headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
            json=payload,
            timeout=request.timeout)
        if response.status_code != 200:
            raise PluginError(f'OpenAI HTTP {response.status_code}', response.status_code in (408, 429) or response.status_code >= 500, code='rate_limit' if response.status_code == 429 else 'unavailable' if response.status_code == 503 else 'timeout' if response.status_code == 408 else 'provider')
        try:
            data = response.json()
        except ValueError:
            raise PluginError('OpenAI: invalid JSON response.', True) from None
        return parse_response(data)
    except requests.RequestException:
        raise PluginError('OpenAI: network error or request timeout.', True, code='network', uncertain=True) from None
    finally:
        if response is not None:
            response.close()


def setup(context):
    context.register_provider(generate, output_token_limit=True,image_input=image_input)
    from .image_editor import edit_image,image_edit_capability,validate_image_edit_settings
    context.register_image_editor(edit_image,capability=image_edit_capability,validate_settings=validate_image_edit_settings)
