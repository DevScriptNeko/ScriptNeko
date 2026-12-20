"""Runtime-owned invalidations; events carry versions, never dialogue text."""
from threading import Condition


class NativeEvents:
    def __init__(self, closing):
        self.condition, self.versions, self.closing = Condition(), {}, closing
        self.accounts, self.global_version = {}, 0

    def changed(self, project_id):
        with self.condition:
            self.versions[project_id] = self.versions.get(project_id, 0) + 1
            self.condition.notify_all()

    def wake(self):
        with self.condition:
            self.condition.notify_all()

    def changed_account(self, actor_id):
        """Preferences affect every project of one account; dictionaries affect all."""
        with self.condition:
            if actor_id is None:
                self.global_version += 1
            else:
                self.accounts[actor_id] = self.accounts.get(actor_id, 0) + 1
            self.condition.notify_all()

    def version(self, project_id, actor_id=None):
        with self.condition:
            return self.versions.get(project_id, 0) + self.accounts.get(actor_id, 0) + self.global_version

    def wait(self, project_id, previous, actor_id=None):
        with self.condition:
            changed = self.condition.wait_for(
                lambda: self.closing.is_set() or self.version(project_id, actor_id) != previous, timeout=12)
            return changed, self.version(project_id, actor_id)
