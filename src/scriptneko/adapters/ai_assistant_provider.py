"""Internal chat reuses the installed provider transport and current credentials."""
from copy import deepcopy
import math

from scriptneko.domain.ai_assistant import MAX_REQUEST, SYSTEM, bounded
from scriptneko.domain.ai_assistant_graphics import visible_facts
from scriptneko.sdk import PluginError, TranslationRequest


FINAL_ANSWER_INSTRUCTIONS = (' The read-only tool round is finished. Return exactly one JSON answer object '
    'with type "answer", text and any permitted suggestions. Do not return a tools object or request '
    'more tools. Use only the facts already supplied by the host.')


class AiAssistantProvider:
    def __init__(self, snapshots):
        self.snapshots = snapshots

    def describe(self):
        return [value for value in self.snapshots.describe() if value.get('output_token_limit') is True]

    def prepare(self, provider, model):
        if provider not in {value['id'] for value in self.describe()}:
            raise PluginError('Assistant requires a provider that enforces output token limits',code='input')
        config = self.snapshots.config.get_all()
        snapshot = self.snapshots.snapshot(provider, config, model)
        try:
            timeout = float(config.get('TIMEOUT_SECONDS', 90))
        except (ValueError, TypeError, OverflowError):
            raise PluginError('Assistant provider timeout is invalid', code='input') from None
        if not math.isfinite(timeout) or timeout <= 0:
            raise PluginError('Assistant provider timeout is invalid', code='input')
        return {**snapshot, 'timeout':min(timeout,90),
                'image_input':self.snapshots.image_capability(provider,snapshot['model'])}

    def check(self, plan):
        config=self.snapshots.configuration({key:deepcopy(value) for key,value in plan.items() if key not in {'timeout','max_output_tokens','image_input'}})
        if 'image_input' in plan and self.snapshots.image_capability(plan['provider'],plan['model'])!=plan['image_input']:
            raise PluginError('Provider image input capability changed',code='provider_changed')
        return config

    def execute(self, row, exchange, *, final, on_request, on_response):
        plan = row['provider_plan']
        config = self.check(plan)
        config.update(MAX_RETRIES=0,TIMEOUT_SECONDS=plan['timeout'])
        system=SYSTEM+FINAL_ANSWER_INSTRUCTIONS if final else SYSTEM
        context={key:value for key,value in row['context'].items() if not key.startswith('_')}
        try:
            user = bounded(dict(output_format='JSON object',message=row['message'],history=row['history'],project=context,
                facts=visible_facts(row['facts']),available_tools=row['available_tools'],
                final_answer_required=final),MAX_REQUEST)
            bounded(dict(system=system,user=user),MAX_REQUEST)
        except ValueError as error:
            if getattr(error,'code',None)=='too_large':
                raise PluginError('Assistant project context exceeds the request boundary',code='context_too_large') from None
            raise
        from scriptneko.services.graphics_ai import GraphicsAI
        images=(GraphicsAI.image(row['context']['_graphic_image']),) if row['context'].get('_graphic_image') else ()
        request = TranslationRequest(system=system,user=user,project_id=row['project_id'],file_key='AI_ASSISTANT',
            batch_id=exchange['id'],surface='ai_assistant',timeout=plan['timeout'],attempt=exchange['number']-1,
            actor_id=row['actor_id'],source_locale=row['context']['source_locale'],target_locale=row['context']['target_locale'],
            max_output_tokens=plan['max_output_tokens'],images=images)
        bounded(dict(system=request.system,user=request.user),MAX_REQUEST)
        on_request(request.system,request.user)
        response = self.snapshots.manager.generate(plan['provider'],request,config)
        try:
            on_response(response.text,response.tokens)
        except Exception as error:
            raise PluginError('Assistant response could not be durably saved; do not automatically retry', code='uncertain',uncertain=True) from error
        self.check(plan)
        return response.text
