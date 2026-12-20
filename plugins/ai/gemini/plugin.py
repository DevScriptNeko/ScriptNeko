from scriptneko.sdk import PluginError, TranslationResponse, ImageInputCapability


def image_input(model):
    # Explicit high media resolution bounds each Gemini 3/4 image to 1120 tokens.
    # Additional reserve covers accounting rounding; undocumented/custom model
    # identifiers remain text-only rather than guessing a paid input budget.
    verified = {'gemini-4-hydrogen', 'gemini-4-neon', 'gemini-4-carbon',
                'gemini-3.8-flash', 'gemini-3.6-flash', 'gemini-3.5-flash-lite',
                'gemini-3.1-flash-lite'}
    return ImageInputCapability(max_images=10,input_token_bound=2048) if model in verified else None


def output_limit(settings):
    limit = settings.get('max_output_tokens', 8192)
    if type(limit) is not int or not 1 <= limit <= 65536:
        raise PluginError('Gemini: max_output_tokens must be 1–65536; correct the saved limit before translation.', code='input')
    return limit


def migrate_settings(version, values):
    result = {key: value for key, value in values.items() if key not in {'temperature', 'top_p'}}
    output_limit(result)
    return result


def enum_name(value):
    return str(getattr(value, 'value', value) or '').split('.')[-1]


def parse_response(response):
    feedback = getattr(response, 'prompt_feedback', None)
    blocked = enum_name(getattr(feedback, 'block_reason', None))
    if blocked and blocked != 'BLOCK_REASON_UNSPECIFIED':
        raise PluginError('Gemini: the provider blocked this prompt.')
    candidates = response.candidates or []
    if not candidates:
        raise PluginError('Gemini: no response candidates.', True)
    reason = enum_name(candidates[0].finish_reason)
    if reason in ('MAX_TOKENS', '2'):
        raise PluginError('Gemini: output was truncated. Increase the output limit or reduce batch size.')
    if reason not in ('STOP', '1'):
        raise PluginError('Gemini: response was blocked or did not finish normally.')
    content = getattr(candidates[0], 'content', None)
    parts = getattr(content, 'parts', None) or []
    # Thinking text is not a translation and must never be concatenated into it.
    text = ''.join(part.text for part in parts if isinstance(getattr(part, 'text', None), str)
                   and not getattr(part, 'thought', False))
    if not text.strip():
        raise PluginError('Gemini: empty text response.', True)
    usage = getattr(response, 'usage_metadata', None)
    return TranslationResponse(text, getattr(usage, 'total_token_count', 0) or 0)


def generate(request, settings):
    limit = output_limit(settings)
    if request.max_output_tokens is not None:
        limit = min(limit, request.max_output_tokens)
    # Optional dependency is loaded only when this provider is actually used.
    try:
        from google import genai
    except ImportError:
        raise PluginError('Gemini requires the google-genai Python package.') from None
    if not settings.get('api_key'):
        raise PluginError('Gemini: configure an API key in Plugins.')
    if request.images and (image_input(settings['model']) is None or request.max_output_tokens is None):
        raise PluginError('Gemini: selected model cannot accept bounded image input.',code='image_unsupported')
    try:
        http_options = {'timeout': int(request.timeout * 1000)}
        if request.max_output_tokens is not None:
            # Bounded workflows journal each paid dispatch. An SDK-level retry
            # would bypass that journal and its cost reservation.
            http_options['retry_options'] = {'attempts': 1}
        with genai.Client(api_key=settings['api_key'], http_options=http_options) as client:
            contents=request.system + '\n\n---\nTASKS:\n' + request.user
            media={}
            if request.images:
                contents=[genai.types.Part.from_text(text=contents),
                          *(genai.types.Part.from_bytes(data=image.data,mime_type=image.mime) for image in request.images)]
                media={'media_resolution':genai.types.MediaResolution.MEDIA_RESOLUTION_HIGH}
            response = client.models.generate_content(
                model=settings['model'],
                contents=contents,
                config=genai.types.GenerateContentConfig(
                    max_output_tokens=limit,
                    **media,
                    safety_settings=[genai.types.SafetySetting(category=category, threshold='BLOCK_NONE')
                                     for category in ('HARM_CATEGORY_HARASSMENT', 'HARM_CATEGORY_HATE_SPEECH',
                                                      'HARM_CATEGORY_SEXUALLY_EXPLICIT', 'HARM_CATEGORY_DANGEROUS_CONTENT')]))
            return parse_response(response)
    except PluginError:
        raise
    except Exception as exc:
        code = getattr(exc, 'code', None)
        try:
            code = int(code) if code is not None else None
        except (ValueError, TypeError):
            code = None
        raise PluginError(f'Gemini request failed (status {code or "unknown"}).',
                          code in (429, 503), code='rate_limit' if code == 429 else 'unavailable' if code == 503 else 'network' if code is None else 'provider') from None


def setup(context):
    context.migrate_settings(migrate_settings)
    context.register_provider(generate, output_token_limit=True,image_input=image_input)
