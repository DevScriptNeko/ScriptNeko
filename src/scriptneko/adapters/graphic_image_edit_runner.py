"""Application-owned image worker: a received image never repeats a paid call."""
from threading import Lock
from uuid import uuid4

from scriptneko.sdk import EditableImage,PluginError
from scriptneko.services.edits import EditError


class GraphicImageEditRunner:
    def __init__(self,runtime,service,provider):
        self.runtime,self.service,self.provider=runtime,service,provider
        self.lock,self.executor,self.future=Lock(),None,None

    def tick(self):
        with self.lock:
            if self.future is not None:
                if not self.future.done():
                    return
                if not self.future.cancelled() and self.future.exception() is not None:
                    self.runtime.error_logger.error('{"event":"graphic_image_edit_worker_error"}')
                self.future=None
            if self.runtime.closing.is_set() or not self.service.has_work():
                return
            if self.executor is None:
                self.executor=self.runtime.executor(1)
            self.future=self.executor.submit(self.run_once)

    def run_once(self):
        owner=uuid4().hex
        row=self.service.claim(owner)
        if row is None:
            return
        try:
            if row['state']=='running':
                if self.runtime.closing.is_set():
                    raise PluginError('Worker is stopping',code='cancelled')
                data=bytes(row['input_image'])
                image=EditableImage(data,'image/png',row['input_width'],row['input_height'],row['input_sha256'])
                self.service.begin_dispatch(row['id'],owner)
                response=self.provider.execute(row,image)
                self.service.capture(row['id'],owner,response)
            self.service.complete(row['id'])
        except (EditError,PluginError) as error:
            self.service.fail(row['id'],owner,error.code,uncertain=getattr(error,'uncertain',False))
        except Exception:
            self.service.fail(row['id'],owner,'uncertain',uncertain=True)
        return row['id']
