"""Offline owner recovery; deliberately has no browser/plugin adapter."""
from .accounts import AccountError, AccountsService


class AdministratorRecovery:
    def __init__(self, work, hash_password):
        self.work, self.hash_password = work, hash_password

    def reset(self, username, password, *, reactivate=False):
        if not isinstance(username, str) or not 3 <= len(username.strip()) <= 100:
            raise AccountError('invalid', 'Administrator username is required')
        try:
            username.encode('utf8')
        except UnicodeError as error:
            raise AccountError('invalid', 'Username must contain valid Unicode') from error
        AccountsService.validate_password(password)
        encoded = self.hash_password(password)
        with self.work(write=True) as work:
            user = work.recovery.named(username.strip())
            if not user or user['role'] != 'admin':
                raise AccountError('not_found', 'No administrator with that username exists')
            if not user['is_active'] and not reactivate:
                raise AccountError('invalid', 'Administrator is inactive; explicitly use --reactivate to restore access')
            work.recovery.replace(user['id'], encoded, reactivate)
            work.commit()
            return user['id']
