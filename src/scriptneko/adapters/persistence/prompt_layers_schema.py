"""V40: retire runtime prompt presets; leave frozen provider requests untouched."""
import json
from scriptneko.languages import DEFAULT_PROJECT_PROMPT


def prompt_layers(conn, projects_file):
    for row in conn.execute("SELECT id,metadata FROM projects WHERE metadata IS NOT NULL").fetchall():
        value = json.loads(row['metadata'])
        if 'prompt_preset' not in value and value.get('prompt_mode') in ('default', 'custom'):
            continue
        previous = value.pop('prompt_preset', 'neutral')
        context = value.get('_configuration')
        prompt = context.get('prompt', '') if isinstance(context, dict) else ''
        if prompt.strip():
            # Preserve the exact saved user text, including surrounding whitespace.
            value['prompt_mode'] = 'custom'
        elif previous == 'neutral' and isinstance(context, dict):
            # Neutral projects used an independent instruction. Freeze that game-
            # neutral meaning instead of inheriting an unrelated global game prompt.
            context['prompt'] = DEFAULT_PROJECT_PROMPT
            value['prompt_mode'] = 'custom'
        else:
            value['prompt_mode'] = 'default'
        conn.execute("UPDATE projects SET metadata=? WHERE id=?",
                     (json.dumps(value, ensure_ascii=False), row['id']))
