"""Optional after-save notifications. No translation text or secrets in payloads."""
from urllib.parse import urlsplit
import re
import requests
from scriptneko.sdk import PluginError


def validate(settings, enabled):
    url = settings.get('webhook_url', '')
    if not enabled and not url:
        return
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc not in ('discord.com', 'discordapp.com')
            or not re.fullmatch(r'/api/webhooks/[0-9]+/[A-Za-z0-9_-]+', parsed.path)
            or parsed.query or parsed.fragment):
        raise PluginError('Provide a valid Discord webhook URL.', code='input')


def setup(context):
    context.validate_settings(validate)

    def after_save(event, settings):
        validate(settings, True)
        identity = event['event_id']
        if identity in context.host.storage.read().get('delivered', []):
            return
        # A crash between the HTTP success and local receipt can duplicate this
        # message. Discord supplies no idempotency contract for webhook sends.
        message = f"ScriptNeko: zapis dialogu #{event['entry_id']}, rewizja {event['revision']}. Zdarzenie {identity}"
        try:
            with requests.post(settings['webhook_url'], json={'content': message, 'allowed_mentions': {'parse': []}},
                               timeout=10, allow_redirects=False) as response:
                if response.status_code not in (200, 204):
                    raise PluginError('Discord did not accept the notification.', code='unavailable')
        except requests.RequestException:
            raise PluginError('The Discord delivery could not be confirmed.', code='network', uncertain=True) from None
        context.host.storage.update(lambda state: state | {'delivered': (state.get('delivered', []) + [identity])[-500:]})

    context.on('editor.after_save', after_save)
