import requests
from scriptneko.sdk import PluginError, TranslationResponse


def output_limit(settings):
    limit = settings.get('max_output_tokens', 0)
    if type(limit) is not int or not 0 <= limit <= 393216:
        raise PluginError('DeepSeek: max_output_tokens must be 0–393216; correct the saved limit before translation.', code='input')
    return limit


def migrate_settings(version, values):
    # Same canonical field and meaning; invalid old budgets require correction.
    # Never clamp a saved budget or rewrite a historical job snapshot.
    output_limit(values)
    return values


def parse_response(data):
    try:
        choice = data['choices'][0]
        reason = choice.get('finish_reason')
        if reason == 'length':
            raise PluginError('DeepSeek: output was truncated. Increase the output limit or reduce batch size.')
        if reason == 'content_filter':
            raise PluginError('DeepSeek: the provider filtered this response.')
        if reason == 'insufficient_system_resource':
            raise PluginError('DeepSeek: inference resources unavailable.', True)
        if reason not in (None, 'stop'):
            raise PluginError('DeepSeek: response did not finish as a text completion.')
        text = choice['message']['content']
        if not isinstance(text, str) or not text.strip():
            raise PluginError('DeepSeek: empty text response.', True)
        usage = data.get('usage') or {}
        return TranslationResponse(text, usage.get('total_tokens') or 0)
    except (KeyError, TypeError, IndexError, AttributeError):
        raise PluginError('DeepSeek: malformed response from provider.', True) from None


def generate(request, settings):
    limit = output_limit(settings)
    if request.max_output_tokens is not None:
        limit = min(limit, request.max_output_tokens) if limit else request.max_output_tokens
    keys = settings.get('api_key', [])
    if not isinstance(keys, list) or any(not isinstance(key, str) for key in keys):
        raise PluginError('DeepSeek: API keys must be a list of strings.')
    keys = [key.strip() for key in keys if key.strip()]
    if not keys:
        raise PluginError('DeepSeek: configure an API key in Plugins.')
    key = keys[request.attempt % len(keys) if settings.get('rotate_keys', True) else 0]
    thinking = settings.get('thinking_enabled', False)
    if type(thinking) is not bool:
        raise PluginError('DeepSeek: thinking_enabled must be boolean.', code='input')
    payload = {'model': settings['model'], 'messages': [
        {'role': 'system', 'content': request.system},
        {'role': 'user', 'content': request.user}],
        'thinking': {'type': 'enabled' if thinking else 'disabled'}, 'stream': False}
    if request.surface == 'ai_assistant':
        # The assistant exchanges typed JSON, while file translators may use
        # line-oriented engine formats. Keep JSON mode scoped to the assistant.
        payload['response_format'] = {'type': 'json_object'}
    if not thinking:
        payload['temperature'] = settings.get('temperature', 1.3)
    if limit:
        payload['max_tokens'] = limit
    response = None
    try:
        response = requests.post(
            'https://api.deepseek.com/chat/completions',
            headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
            json=payload,
            timeout=request.timeout)
        if response.status_code != 200:
            raise PluginError(f'DeepSeek HTTP {response.status_code}', response.status_code in (408, 429) or response.status_code >= 500, code='rate_limit' if response.status_code == 429 else 'unavailable' if response.status_code == 503 else 'timeout' if response.status_code == 408 else 'provider')
        try:
            data = response.json()
        except ValueError:
            raise PluginError('DeepSeek: invalid JSON response.', True) from None
        return parse_response(data)
    except requests.RequestException:
        raise PluginError('DeepSeek: network error or request timeout.', True, code='network', uncertain=True) from None
    finally:
        if response is not None:
            response.close()


def setup(context):
    context.migrate_settings(migrate_settings)
    context.register_provider(generate, output_token_limit=True)
