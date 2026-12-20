import requests
from html import escape
from scriptneko.sdk import PluginError


def validate(settings, enabled):
    if enabled and bool(settings.get('site_key')) != bool(settings.get('secret_key')):
        raise PluginError('Turnstile: configure both keys or remove both. An incomplete configuration does not protect forms.')


def render(settings):
    if not settings.get('site_key') and not settings.get('secret_key'):
        return ''
    key = escape(settings.get('site_key', ''), quote=True)
    return f'''<div class="form-group cf-turnstile" data-sitekey="{key}" data-response-field-name="challenge_cloudflare_turnstile" data-theme="auto"></div>
<script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>
<script>document.addEventListener('scriptneko:challenge-reset', () => {{ if (window.turnstile) window.turnstile.reset(); }});</script>'''


def verify(token, remote_ip, settings):
    site, secret = settings.get('site_key'), settings.get('secret_key')
    if not site and not secret:
        return True
    if not site or not secret or not isinstance(token, str) or not token or len(token) > 2048:
        return False
    try:
        with requests.post('https://challenges.cloudflare.com/turnstile/v0/siteverify',
                           data={'secret': secret, 'response': token, 'remoteip': remote_ip}, timeout=10) as response:
            return response.status_code == 200 and response.json().get('success') is True
    except (requests.RequestException, ValueError, AttributeError):
        return False


def setup(context):
    context.register_challenge(render, verify)
    context.validate_settings(validate)
