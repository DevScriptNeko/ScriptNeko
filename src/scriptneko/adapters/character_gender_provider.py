"""One bounded call through the configured translation plugin, never a retry."""
from scriptneko.sdk import TranslationRequest
from .ai_assistant_provider import AiAssistantProvider


class CharacterGenderProvider(AiAssistantProvider):
    def generate(self, row):
        payload = row['payload']
        plan = payload['provider_plan']
        config = self.check(plan)
        config.update(MAX_RETRIES=0, TIMEOUT_SECONDS=plan['timeout'])
        request = TranslationRequest(system=payload['system'], user=payload['user'],
            project_id=row['project_id'], actor_id=row['actor_id'],
            file_key='CHARACTER_GRAMMAR_CHECK', batch_id=row['id'],
            surface='character_gender', timeout=plan['timeout'], attempt=0,
            source_locale=payload['source_locale'], target_locale=payload['target_locale'],
            max_output_tokens=plan['max_output_tokens'])
        return self.snapshots.manager.generate(plan['provider'], request, config)
