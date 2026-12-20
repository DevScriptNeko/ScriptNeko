"""One supervised parent worker; child queues retain their own ownership."""
from threading import Lock
from uuid import uuid4

class ProjectAutomationRunner:
    def __init__(self,runtime,service):
        self.runtime,self.service=runtime,service
        self.lock=Lock();self.executor=None;self.future=None
    def tick(self):
        with self.lock:
            if self.future is not None:
                if not self.future.done():return
                if not self.future.cancelled()and self.future.exception()is not None:
                    self.runtime.error_logger.error('{"event":"project_automation_worker_error"}')
                self.future=None
            if self.runtime.closing.is_set():return
            if self.executor is None:self.executor=self.runtime.executor(1)
            self.future=self.executor.submit(self.service.run_once,uuid4().hex)
