"""Frozen plugin plans and bounded original-image calls for graphics automation."""
from copy import deepcopy
from hashlib import sha256
import json
import math

from scriptneko.domain.graphic_text_analysis import (
    OUTPUT_TOKENS, MAX_REQUEST_BYTES, MAX_RESPONSE_BYTES, analysis_cache_key,
    build_analysis_request, parse_analysis_response, validate_normalized_analysis,
)
from scriptneko.domain.ai_assistant_limits import request_reservation
from scriptneko.sdk import PluginError, TranslationRequest
from scriptneko.services.edits import Actor, EditError
from .graphic_analysis_images import prepare_analysis_images
from .provider_snapshots import ProviderSnapshots


class GraphicAiProvider(ProviderSnapshots):
    def __init__(self, manager, config, work, graphics, image_editor):
        super().__init__(manager, config)
        self.work, self.graphics, self.image_editor = work, graphics, image_editor

    def describe(self):
        providers = [row for row in super().describe()
                     if row['image_input'] is not None and row['output_token_limit']]
        return dict(providers=providers, image_editors=self.describe_image_editors())

    def prepare(self, settings, context):
        config = self.config.get_all()
        roles = {}
        for stage, role in (('detector', 'graphic_detector'), ('quality', 'graphic_quality')):
            if stage == 'quality' and settings['mode'] != 'localize':
                continue
            chosen = settings[stage]
            plan = self.snapshot(chosen['provider'], config, chosen['model'])
            capability = self.image_capability(plan['provider'], plan['model'])
            if capability is None or not self.manager.load(plan['provider']).output_token_limit:
                raise PluginError('Select a registered vision model with bounded output', code='input')
            if stage == 'quality' and capability['max_images'] < 2:
                raise PluginError('Quality control requires original and output image inputs', code='input')
            roles[role] = plan | {'image_input': capability}
        try:
            timeout = float(config.get('TIMEOUT_SECONDS', 120))
        except (TypeError, ValueError, OverflowError):
            raise PluginError('Invalid graphics analysis timeout', code='input') from None
        if not math.isfinite(timeout) or timeout < 1:
            raise PluginError('Invalid graphics analysis timeout', code='input')
        editor = (self.image_editor.prepare(settings['editor']['provider'], settings['editor']['model'])
                  if settings['mode'] == 'localize' else None)
        return dict(roles=roles, editor=editor, timeout=min(timeout, 120))

    def _role_configuration(self, plan):
        frozen = {key: deepcopy(value) for key, value in plan.items() if key != 'image_input'}
        config = self.configuration(frozen)
        if self.image_capability(plan['provider'], plan['model']) != plan['image_input']:
            raise PluginError('Vision capability changed after workflow admission', code='provider_changed')
        if not self.manager.load(plan['provider']).output_token_limit:
            raise PluginError('Vision output is no longer bounded', code='provider_changed')
        return config

    def check(self, plan):
        for role in plan['roles'].values():
            self._role_configuration(role)
        if plan['editor'] is not None:
            self.image_editor.check(plan['editor'])

    @staticmethod
    def reference_context(context):
        """Small, explicitly truncated reference facts; no secrets or authority."""
        result = {key: context.get(key, '') for key in ('source_locale', 'target_locale')}
        for key in ('prompt', 'story_context'):
            value = context.get(key)
            if isinstance(value, str):
                result[key] = value[:2000]
                result[key + '_truncated'] = len(value) > 2000
        glossary = context.get('glossary', [])
        if isinstance(glossary, list):
            result['glossary'] = [
                {key: str(row.get(key, ''))[:300] for key in ('term', 'trans', 'notes')}
                for row in glossary[:12] if isinstance(row, dict)]
            result['glossary_truncated'] = len(glossary) > 12
        while len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8')) > 32 * 1024:
            if result.get('glossary'):
                result['glossary'].pop()
                result['glossary_truncated'] = True
            else:
                for key in ('prompt','story_context'):
                    if key in result:
                        result[key] = result[key][:len(result[key])//2]
                        result[key+'_truncated'] = True
        return result

    def prepare_call(self, run, item, stage):
        if stage not in ('detect', 'quality'):
            raise EditError('invalid', 'Unknown graphics analysis stage')
        settings, plan = run['settings'], run['snapshot']['provider_plan']
        role = 'graphic_detector' if stage == 'detect' else 'graphic_quality'
        roleplan = plan['roles'][role]
        self._role_configuration(roleplan)
        actor = Actor(run['actor_id'])
        with self.work() as work:
            self.graphics.authorize_in_work(work, actor, run['project_id'], 'edit')
            original, source = work.graphics.image_bytes(run['project_id'], item['graphic_id'], item['source_version_id'])
            if source['sha256'] != item['source_sha256'] or sha256(original).hexdigest() != item['source_sha256']:
                raise EditError('source_changed', 'Original image evidence changed')
            raw, version_id = original, item['source_version_id']
            source_analysis = None
            if stage == 'quality':
                job = work.image_edits.by_id(item['image_job_id'])
                if (job is None or job['project_id'] != run['project_id'] or job['graphic_id'] != item['graphic_id']
                        or job['actor_id'] != run['actor_id'] or job['plan'] != plan['editor']
                        or job['source_version_id'] != item['source_version_id'] or job['state'] != 'ready'
                        or not job['output_image']):
                    raise EditError('state', 'Quality control needs this ready image output')
                raw = bytes(job['output_image'])
                if sha256(raw).hexdigest() != job['output_metadata']['sha256']:
                    raise EditError('unavailable', 'Edited image evidence could not be verified')
                version_id = job['id']
                cached = work.graphic_analysis_cache.get(run['project_id'], item['analysis_cache_key'],
                                                        source_sha256=item['source_sha256'])
                if cached is None:
                    raise EditError('unavailable', 'Original text analysis is unavailable')
                source_analysis = cached['result']
        cap = roleplan['image_input']
        max_images = min(10, cap['max_images'])
        if stage == 'quality' and max_images < 2:
            raise PluginError('Quality control requires both original and output image inputs', code='input')
        prepared = prepare_analysis_images(raw, cap, max_tiles=max_images if stage == 'detect' else max_images // 2)
        images, comparison = prepared.images, None
        if stage == 'quality':
            original_prepared = prepare_analysis_images(original, cap, max_tiles=max_images - len(images))
            images += original_prepared.images
            comparison = original_prepared.evidence
        mode = 'detect' if stage == 'detect' else 'qa'
        instructions = settings['detector' if stage == 'detect' else 'quality']['instruction']
        context = self.reference_context(run['snapshot']['context'])
        options = dict(mode=mode, expected_language=run['snapshot']['context']['source_locale'],
                       target_locale=run['snapshot']['context']['target_locale'],
                       source_analysis=source_analysis, context=context, comparison_evidence=comparison)
        system, user = build_analysis_request(prepared.evidence, instructions, **options)
        cache_key = analysis_cache_key(prepared.evidence['original_sha256'], roleplan, instructions,
                                       preprocessing_evidence=prepared.evidence, **options)
        amount = request_reservation(system, user, OUTPUT_TOKENS,
                                     image_tokens=len(images) * cap['input_token_bound'])
        return dict(system=system, user=user, images=images, evidence=prepared.evidence,
                    cache_key=cache_key, token_reservation=amount, version_id=version_id,
                    source_analysis=source_analysis, comparison_evidence=comparison)

    def execute(self, claimed, on_request, on_response):
        run, attempt, prepared = claimed['run'], claimed['attempt'], claimed['workflow']['prepared']
        roleplan = claimed['roleplan']
        config = self._role_configuration(roleplan)
        config.update(MAX_RETRIES=0, TIMEOUT_SECONDS=run['snapshot']['provider_plan']['timeout'])
        request = TranslationRequest(system=prepared['system'], user=prepared['user'],
            project_id=run['project_id'], file_key='GRAPHICS_AI', batch_id=attempt['id'],
            surface='ai_team', actor_id=run['actor_id'], source_locale=run['snapshot']['context']['source_locale'],
            target_locale=run['snapshot']['context']['target_locale'], attempt=attempt['number'] - 1,
            timeout=run['snapshot']['provider_plan']['timeout'], max_output_tokens=OUTPUT_TOKENS,
            images=tuple(prepared['images']))
        payload = {key: deepcopy(prepared[key]) for key in ('system', 'user', 'evidence', 'cache_key',
                    'version_id', 'source_analysis', 'comparison_evidence')}
        payload.update(graphic_id=claimed['workflow']['item']['graphic_id'], stage=claimed['workflow']['stage'])
        if len(request.system.encode('utf-8')) + len(request.user.encode('utf-8')) > MAX_REQUEST_BYTES:
            raise PluginError('Graphics analysis request exceeds its boundary', code='input')
        on_request(payload)
        response = self.manager.generate(roleplan['provider'], request, config)
        if not isinstance(response.text, str) or len(response.text.encode('utf-8')) > MAX_RESPONSE_BYTES:
            raise PluginError('Graphics analysis response exceeds its boundary', code='response_too_large')
        try:
            on_response(response.text, response.tokens)
        except Exception:
            raise PluginError('Graphics response capture could not be confirmed', code='uncertain', uncertain=True) from None
        self._role_configuration(roleplan)
        return parse_analysis_response(response.text, prepared['evidence'],
            mode='detect' if claimed['workflow']['stage'] == 'detect' else 'qa',
            comparison_evidence=prepared['comparison_evidence'])

    def parse_saved(self, claimed):
        request, attempt = claimed['attempt']['request'], claimed['attempt']
        self._role_configuration(claimed['roleplan'])
        return parse_analysis_response(attempt['response'], request['evidence'],
            mode='detect' if request['stage'] == 'detect' else 'qa',
            comparison_evidence=request['comparison_evidence'])

    @staticmethod
    def validate_result(result, request, stage):
        normalized = validate_normalized_analysis(result)
        evidence = request['evidence']
        if (normalized['mode'] != ('detect' if stage == 'detect' else 'qa')
                or normalized['width'] != evidence['width'] or normalized['height'] != evidence['height']
                or normalized['truncated'] != evidence['truncated']
                or abs(normalized['scope_coverage'] - evidence['scope_coverage']) > 1e-9):
            raise EditError('invalid', 'Analysis result does not match its dispatched evidence')
        if stage == 'quality' and normalized['qa_passed']:
            comparison = request['comparison_evidence']
            if comparison is None or comparison['truncated'] or comparison['scope_coverage'] < 1:
                raise EditError('invalid', 'Quality result requires complete original comparison evidence')
        return deepcopy(normalized)
