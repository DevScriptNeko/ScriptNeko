"""Registered image editing plugin adapter; frozen public plan/current secrets."""
from copy import deepcopy

from scriptneko.sdk import PluginError,ImageEditRequest
from scriptneko.sdk.contracts import _invoke


class GraphicImageEditProvider:
    def __init__(self,snapshots):
        self.snapshots=snapshots

    def describe(self):
        return self.snapshots.describe_image_editors()

    def prepare(self,provider,model):
        config=self.snapshots.config.get_all()
        plan=self.snapshots.snapshot(provider,config,model,capability='image_edit')
        declared=self.snapshots.manager.load(provider)
        current=self.snapshots.manager.settings(provider,config)
        current[declared.image_edit_model_setting]=plan['model']
        _invoke(declared.image_edit_settings_validator,current)
        capability=self.snapshots.image_edit_capability(provider,plan['model'])
        if capability is None:
            raise PluginError('Select a registered image editing model',code='image_unsupported')
        try:
            timeout=float(config.get('TIMEOUT_SECONDS',120))
        except (ValueError,TypeError,OverflowError):
            raise PluginError('Invalid image editing timeout',code='input') from None
        if not 1<=timeout<=600:
            raise PluginError('Image editing timeout must be1–600 seconds',code='input')
        return plan|dict(image_edit=capability,timeout=timeout)

    def check(self,plan):
        config=self.snapshots.configuration({key:deepcopy(value) for key,value in plan.items() if key not in {'timeout','image_edit'}})
        if self.snapshots.image_edit_capability(plan['provider'],plan['model'])!=plan['image_edit']:
            raise PluginError('Image editor capability changed',code='provider_changed')
        config.update(MAX_RETRIES=0,TIMEOUT_SECONDS=plan['timeout'])
        return config

    def execute(self,row,image):
        config=self.check(row['plan'])
        request=ImageEditRequest(image=image,prompt=row['request'],model=row['plan']['model'],
            project_id=row['project_id'],batch_id=row['id'],actor_id=row['actor_id'],
            timeout=row['plan']['timeout'],preserve_dimensions=row['body']['preserve_dimensions'])
        result=self.snapshots.manager.edit_image(row['plan']['provider'],request,config)
        return result
