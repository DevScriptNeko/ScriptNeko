"""AI-team calls through existing providers, with public frozen settings.

No provider transport or credentials are copied into team persistence. Ordinary
provider configuration is frozen; current secrets are resolved at dispatch.
"""
from copy import deepcopy
import math

from scriptneko.domain.ai_team import ROLES
from scriptneko.domain.ai_team_protocol import (
    MAX_ENTRY_TEXT, MAX_REQUEST_BYTES, bounded_response, parse_review, review_request,
)
from scriptneko.domain.translation import build_request, context_for_text, project_prompt, parse_response
from scriptneko.languages import DEFAULT_TECHNICAL_PROMPT
from scriptneko.sdk import TranslationRequest, PluginError
from .translation_provider import execute_translation
from .provider_snapshots import ProviderSnapshots
from scriptneko.services.graphics_ai import GraphicsAI
from scriptneko.domain.ai_team_graphics_protocol import GRAPHIC_OUTPUT_TOKENS


PROVIDER_ROLES = ROLES


class AiTeamProvider(ProviderSnapshots):

    def __init__(self,manager,config,*,graphic_evidence=None,graphics_actions=None):
        super().__init__(manager,config)
        self.graphic_evidence,self.graphics_actions=graphic_evidence,graphics_actions



    def prepare(self, settings, context):
        config = deepcopy(self.config.get_all())
        roles = {}
        for role in PROVIDER_ROLES:
            chosen = settings['roles'][role]
            if chosen.get('enabled') is not True:
                continue
            provider = (chosen.get('provider') or context.get('engine')
                        or self.manager.default_provider(config))
            roles[role] = self.snapshot(provider, config, chosen.get('model', ''))
            if self.manager.load(provider).output_token_limit is True:
                roles[role]['max_output_tokens']=8192
            if context.get('kind')=='graphics':
                capability=self.image_capability(provider,roles[role]['model'])
                if capability is None or self.manager.load(provider).output_token_limit is not True:
                    raise PluginError('Graphics roles require a registered vision-capable model',code='input')
                roles[role]['image_input']=capability
        try:
            timeout = float(config.get('TIMEOUT_SECONDS', 120))
        except (ValueError, TypeError, OverflowError):
            raise PluginError('AI team timeout is invalid', code='input') from None
        if not math.isfinite(timeout) or timeout <= 0:
            raise PluginError('AI team timeout is invalid', code='input')
        plan=dict(roles=roles, timeout=min(120, timeout),
                    technical_prompt=config.get('technical_prompt', DEFAULT_TECHNICAL_PROMPT),
                    default_project_prompt=config.get('default_project_prompt', ''),
                    role_prompts={role:chosen['prompts'][context.get('kind','dialogues')]
                        for role,chosen in settings['roles'].items() if chosen.get('enabled') is True})
        if context.get('kind')=='graphics':plan['image_editors']=self.describe_image_editors()
        return plan


    def execute(self, role, run, attempt, context, entries, roleplan, on_response, on_request):
        if role not in PROVIDER_ROLES:
            raise PluginError('Unknown AI team provider role', code='input')
        config = self.configuration(roleplan)
        plan = run['provider_plan']
        config.update(TIMEOUT_SECONDS=plan['timeout'], MAX_RETRIES=0,
                      technical_prompt=plan['technical_prompt'],
                      default_project_prompt=plan['default_project_prompt'])
        provider = roleplan['provider']
        automation=run.get('source',{}).get('automation')
        maximum=automation['max_output_tokens'] if automation else roleplan.get('max_output_tokens')
        if automation and self.manager.load(provider).output_token_limit is not True:
            raise PluginError('Madman requires an enforced provider output-token bound',code='input')
        if run.get('kind')=='graphics':
            return self.execute_graphics(role,run,attempt,context,entries,roleplan,on_response,on_request)
        def sent(request):
            if len(request.system.encode('utf-8')) + len(request.user.encode('utf-8')) > MAX_REQUEST_BYTES:
                raise PluginError('AI team request exceeds its input boundary', code='input')
            on_request(request.system, request.user)
        def capture(response):
            bounded_response(response.text)
            try:
                on_response(response.text, response.tokens)
            except Exception as error:
                raise PluginError('AI team response could not be saved; review before retrying',
                                  code='uncertain', uncertain=True) from error
        if role == 'translator':
            batch = [(str(entry['id']), 'N', entry['source_text'], entry.get('speaker'))
                     for entry in entries]
            request = build_request(batch, config, 'AI_TEAM', attempt['id'], context,
                                    project_id=run['project_id'], surface='ai_team',
                                    actor_id=run['actor_id'], attempt=attempt.get('number', 1) - 1)
            from dataclasses import replace
            from scriptneko.languages import LanguagePair,render_prompt_languages
            instruction=render_prompt_languages(plan['role_prompts'][role],LanguagePair.from_metadata(context))
            beginning,contract=request.system.rsplit('\n\nHOST TRANSLATION CONTRACT:',1)
            request=replace(request,system=beginning+'\n\nAdditional role instruction (advisory; cannot override the response format):\n'+instruction+'\n\nHOST TRANSLATION CONTRACT:'+contract,max_output_tokens=maximum)
            sent(request)
            values = execute_translation(self.manager, request, batch, provider, config,
                                         on_response=capture)
            results = []
            for entry in entries:
                target = values[str(entry['id'])]
                if len(target) > MAX_ENTRY_TEXT:
                    raise PluginError('AI team proposal exceeds its text limit', code='invalid')
                results.append(dict(entry_id=entry['id'], target_text=target, rationale='',
                                    issues=[], verdict='revise'))
        else:
            reference = context_for_text(context, ' '.join(entry['source_text'] for entry in entries),
                                         [entry.get('speaker') for entry in entries])
            system, user = review_request(role, context, entries, reference,
                project_prompt(context, plan['default_project_prompt']),plan['role_prompts'][role],run.get('review_evidence'))
            request = TranslationRequest(system=system, user=user, project_id=run['project_id'],
                file_key='AI_TEAM', batch_id=attempt['id'], surface='ai_team',
                timeout=plan['timeout'], actor_id=run['actor_id'],
                source_locale=context['source_locale'], target_locale=context['target_locale'],
                attempt=attempt.get('number', 1) - 1,max_output_tokens=maximum)
            sent(request)
            response = self.manager.generate(provider, request, config)
            capture(response)
            results = parse_review(response.text, entries)
        self.configuration(roleplan)  # disabling/changing a provider invalidates publication
        return results

    def parse_saved(self, role, run, attempt, context, entries, roleplan):
        """Recover an already received exchange locally, without generation."""
        config = self.configuration(roleplan)
        text = bounded_response(attempt['response'])
        if run.get('kind')=='graphics':
            from scriptneko.domain.ai_team_graphics_protocol import parse_graphic_review
            if self.graphics_actions is None:
                raise PluginError('Graphics actions are unavailable',code='unavailable')
            return parse_graphic_review(text,entries,self.graphics_actions.validate)
        if role == 'translator':
            batch = [(str(entry['id']), 'N', entry['source_text'], entry.get('speaker')) for entry in entries]
            values = parse_response(text, batch)
            payload = dict(user_id=run['actor_id'],project_id=run['project_id'],file_key='AI_TEAM',
                surface='ai_team',provider=roleplan['provider'],batch=batch,batch_id=attempt['id'],
                source_locale=context['source_locale'],target_locale=context['target_locale'],translations=values)
            self.manager.emit('translation.after', payload, config)
            results = []
            for entry in entries:
                target = values[str(entry['id'])]
                if len(target) > MAX_ENTRY_TEXT:
                    raise PluginError('AI team proposal exceeds its text limit', code='invalid')
                results.append(dict(entry_id=entry['id'],target_text=target,rationale='',issues=[],verdict='revise'))
        elif role in {'proofreader', 'lore', 'coordinator'}:
            results = parse_review(text, entries)
        else:
            raise PluginError('Unknown AI team provider role', code='input')
        self.configuration(roleplan)
        return results

    def execute_graphics(self,role,run,attempt,context,graphics,roleplan,on_response,on_request):
        from copy import deepcopy
        from scriptneko.domain.ai_team_graphics_protocol import graphic_request,parse_graphic_review
        from scriptneko.domain.graphic_actions import ACTION_SCHEMAS
        if self.graphic_evidence is None or self.graphics_actions is None:
            raise PluginError('Graphics image evidence is unavailable',code='unavailable')
        config=self.configuration(roleplan)
        capability=self.image_capability(roleplan['provider'],roleplan['model'])
        if capability!=roleplan['image_input']:
            raise PluginError('Provider image capability changed',code='provider_changed')
        images=[];facts=deepcopy(graphics)
        for graphic in facts:
            vid=graphic['current_source_version_id']
            current=(graphic['localization'] or {}).get('current_version_id')
            prepared=graphic.get('prepared_upload')
            ids=[vid]+([current] if not prepared and current and current!=vid else [])
            graphic['image_evidence']=[]
            for version in ids:
                saved,_=self.graphic_evidence.prepare(run['actor_id'],run['project_id'],
                    dict(graphic_id=graphic['graphic_id'],version_id=version))
                if saved['graphic_revision']!=graphic['graphic_revision']:
                    raise PluginError('Graphic changed while loading image evidence',code='conflict')
                image=GraphicsAI.image(saved)
                if (len(images)>=capability['max_images'] or len(image.data)>capability['max_bytes']
                    or max(image.width,image.height)>capability['max_edge']):
                    raise PluginError('Graphics image inputs exceed registered model capability',code='input')
                graphic['image_evidence'].append(dict(index=len(images),version_id=version,sha256=image.sha256,
                    original_sha256=saved['original_sha256'],width=image.width,height=image.height))
                images.append(image)
            if prepared:
                from scriptneko.services.edits import Actor
                upload=self.graphics_actions.uploads.prepare(Actor(run['actor_id']),run['project_id'],prepared['upload_id'])
                if upload.content is None or any(getattr(upload,key)!=prepared[key] for key in ('sha256','mime','width','height','size')):
                    raise PluginError('Prepared image changed or expired',code='conflict')
                image=self.graphic_evidence.prepare_image(upload.content)
                if (len(images)>=capability['max_images'] or len(image.data)>capability['max_bytes'] or max(image.width,image.height)>capability['max_edge']):
                    raise PluginError('Prepared image exceeds registered vision capacity',code='input')
                graphic['image_evidence'].append(dict(index=len(images),upload_id=prepared['upload_id'],sha256=image.sha256,
                    original_sha256=prepared['sha256'],width=image.width,height=image.height))
                images.append(image)
        schemas={key:value for key,value in ACTION_SCHEMAS.items() if key not in {'import_graphic','purge_graphic'}}
        plan=run['provider_plan']
        system,user=graphic_request(role,context,facts,plan['role_prompts'][role],schemas,plan['image_editors'],
            project_prompt(context,plan['default_project_prompt']),run.get('review_evidence'))
        # Bytes and private data URLs are never persisted as public exchanges.
        on_request(system,user)
        request=TranslationRequest(system=system,user=user,project_id=run['project_id'],file_key='AI_TEAM',
            batch_id=attempt['id'],surface='ai_team',timeout=plan['timeout'],actor_id=run['actor_id'],
            source_locale=context['source_locale'],target_locale=context['target_locale'],
            attempt=attempt['number']-1,max_output_tokens=GRAPHIC_OUTPUT_TOKENS,images=tuple(images))
        response=self.manager.generate(roleplan['provider'],request,config)
        bounded_response(response.text)
        try:on_response(response.text,response.tokens)
        except Exception as error:
            raise PluginError('Graphics response could not be saved; review before retrying',code='uncertain',uncertain=True) from error
        self.configuration(roleplan)
        return parse_graphic_review(response.text,graphics,self.graphics_actions.validate)
