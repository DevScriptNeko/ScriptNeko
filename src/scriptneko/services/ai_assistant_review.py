"""Bind canonical review mutations to current AI-chat authority, per transaction."""
from copy import copy
import sys


class AssistantReviewWork:
    def __init__(self, work, authorize):
        self._work,self._authorize=work,authorize

    def __getattr__(self,name):
        return getattr(self._work,name)

    def __enter__(self):
        self._work.__enter__()
        try:
            self._authorize(self._work)
            return self
        except BaseException:
            self._work.__exit__(*sys.exc_info())
            raise

    def commit(self):
        self._authorize(self._work)
        self._work.commit()

    def __exit__(self,*args):
        return self._work.__exit__(*args)


def guarded_service(service,authorize):
    """Clone dependency bindings, never mutate the shared application service."""
    bound=copy(service)
    factory=service.work
    bound.work=lambda **kwargs:AssistantReviewWork(factory(**kwargs),authorize)
    return bound
