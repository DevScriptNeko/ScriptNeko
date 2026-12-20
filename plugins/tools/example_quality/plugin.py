"""Example extension: explicit validation, no file writes or network access."""
from collections import Counter
import re
from scriptneko.sdk import PluginError


def tags(text):
    return Counter(re.findall(r'\{[^}]*\}|\[[^\]]*\]', text))


def before_save(event, settings):
    if settings.get('enforce_tags') and tags(event['source']) != tags(event['text']):
        raise PluginError('Tag validation: preserve source tags before saving.')


def inspect(context, payload, settings):
    text = payload.get('text', '') if isinstance(payload, dict) else ''
    if not isinstance(text, str) or len(text) > 100000:
        raise PluginError('Invalid text; the maximum length is 100000 characters.')
    return {'project_id': context.project_id, 'characters': len(text), 'tags': dict(tags(text))}


def setup(context):
    context.on('editor.before_save', before_save)
    context.register_action('inspect', inspect)
