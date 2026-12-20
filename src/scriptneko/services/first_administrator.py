"""Host-owned installation bootstrap; browser access requires the launcher setup capability."""
from typing import Callable
from .accounts import AccountError, AccountsWork, AccountsService


class FirstAdministrator:
    def __init__(self, work: Callable[..., AccountsWork], hash_password: Callable[[str], str]):
        self.work = work
        self.hash_password = hash_password

    def exists(self) -> bool:
        with self.work() as work:
            return work.accounts.has_admin()

    def create(self, username: str, password: str) -> int:
        if not isinstance(username, str) or not 3 <= len(username.strip()) <= 100:
            raise AccountError('invalid', 'Username must contain 3–100 characters')
        try:
            username.encode('utf-8')
        except UnicodeError as error:
            raise AccountError('invalid', 'Username must contain valid Unicode') from error
        AccountsService.validate_password(password)
        encoded = self.hash_password(password)
        with self.work(write=True) as work:
            if work.accounts.has_admin():
                raise AccountError('conflict', 'An administrator already exists; use account management')
            user_id = work.accounts.create(username.strip(), encoded, 'admin', None)
            work.commit()
            return user_id
