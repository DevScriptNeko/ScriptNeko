"""Public provider discovery and credential-free snapshots for AI workflows."""
from copy import deepcopy
from hashlib import sha256
import json
import re

from scriptneko.sdk import PluginError, ImageInputCapability,ImageEditCapability
from scriptneko.sdk.contracts import _invoke


def translation_models(manifest):
    """Bound the optional public hint list independently of configured settings."""
    values = manifest.get('x-translation-models')
    if ('translation' not in manifest.get('capabilities', ())
            or manifest.get('settings', {}).get('model', {}).get('type') != 'string'
            or type(values) is not list or not 1 <= len(values) <= 32):
        return []
    if not all(type(name) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}', name)
               for name in values):
        return []
    return list(dict.fromkeys(values))


class ProviderSnapshots:
    def __init__(self, manager, config):
        self.manager, self.config = manager, config


    def describe(self):
        """Public chooser metadata only; credentials never reach the browser."""
        config = self.config.get_all()
        result = []
        for manifest in self.manager.providers(config):
            provider = manifest['id']
            definition = manifest.get('settings', {}).get('model', {})
            editable = definition.get('type') == 'string'
            try:
                current = self.manager.settings(provider, config)
                context = self.manager.load(provider)
                image_input=self.image_capability(provider,current.get('model',''))
            except PluginError:
                continue  # One invalid plugin cannot hide all other providers.
            result.append(dict(id=provider, name=manifest['name'],
                output_token_limit=context.output_token_limit,
                image_input=image_input,
                model_editable=editable,
                model_default=current.get('model', '') if editable else ''))
            suggestions = translation_models(manifest)
            if suggestions:
                result[-1]['model_suggestions'] = suggestions
        return result

    def image_capability(self, provider, model):
        context=self.manager.load(provider)
        try:
            value=_invoke(context.image_input,model) if context.image_input else None
        except Exception:
            raise PluginError('Provider image capability lookup failed',code='input') from None
        if value is not None and type(value) is not ImageInputCapability:
            raise PluginError('Provider returned invalid image capability',code='input')
        return value.public() if value else None


    def describe_image_editors(self):
        config=self.config.get_all()
        result=[]
        for manifest in self.manager.image_editors(config):
            pid=manifest['id']
            try:
                context=self.manager.load(pid)
                model=self.manager.settings(pid,config).get(context.image_edit_model_setting,'')
                capability=self.image_edit_capability(pid,model)
            except PluginError:
                continue
            result.append(dict(id=pid,name=manifest['name'],model_default=model,capability=capability))
        return result

    def image_edit_capability(self,provider,model):
        context=self.manager.load(provider)
        try:
            value=_invoke(context.image_edit_capability,model) if context.image_edit_capability else None
        except Exception:
            raise PluginError('Image editor capability lookup failed',code='input') from None
        if value is not None and type(value) is not ImageEditCapability:
            raise PluginError('Image editor returned invalid capability',code='input')
        return value.public() if value else None

    def snapshot(self, provider, config, model='',*,capability='translation'):
        record = self.manager.records.get(provider)
        if (not record or not self.manager.enabled(provider)
                or not self.manager.enabled(provider, config)
                or provider not in {item['id'] for item in (self.manager.image_editors(config) if capability=='image_edit' else self.manager.providers(config))}):
            raise PluginError('Select an enabled AI provider', code='input')
        schema = record['manifest'].get('settings', {})
        settings = self.manager.settings(provider, config)
        model_field=self.manager.load(provider).image_edit_model_setting if capability=='image_edit' else 'model'
        if model:
            if model_field not in schema or schema[model_field]['type'] != 'string':
                raise PluginError('This provider cannot select a model', code='input')
            settings[model_field] = model
        self.manager.validate_settings(provider, settings)
        public = {key: deepcopy(value) for key, value in settings.items()
                  if schema[key]['type'] not in {'secret', 'secret_list'}}
        digest = sha256()
        for path in sorted(record['path'].rglob('*.py')):
            digest.update(path.relative_to(record['path']).as_posix().encode())
            digest.update(path.read_bytes())
        digest.update(json.dumps(record['manifest'], sort_keys=True).encode())
        model_name = public.get(model_field, '')
        result=dict(provider=provider, model=model_name if type(model_name) is str else '',
                    version=record['manifest']['version'], implementation_hash=digest.hexdigest(),
                    settings=public)
        if capability=='image_edit':
            result['capability']='image_edit'
        return result


    def configuration(self, roleplan):
        config = deepcopy(self.config.get_all())
        provider = roleplan['provider']
        current = self.snapshot(provider, config,capability=roleplan.get('capability','translation'))
        if ((current['version'], current['implementation_hash'])
                != (roleplan['version'], roleplan['implementation_hash'])):
            raise PluginError('AI provider implementation changed', code='provider_changed')
        schema = self.manager.records[provider]['manifest'].get('settings', {})
        # The database snapshot is host-authored but still checked at dispatch.
        public = roleplan['settings']
        if (not isinstance(public, dict) or set(public) - set(schema)
                or any(schema[key]['type'] in {'secret', 'secret_list'} for key in public)):
            raise PluginError('AI provider snapshot is invalid', code='input')
        settings = self.manager.settings(provider, config)
        settings.update(deepcopy(public))
        self.manager.validate_settings(provider, settings)
        entry = deepcopy(config.get('PLUGINS', {}).get(provider, {}))
        entry.update(enabled=True, settings=settings)
        config['PLUGINS'] = {**config.get('PLUGINS', {}), provider: entry}
        return config

