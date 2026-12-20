"""Purpose-bound signatures prevent forging a later mark-all boundary."""

from hashlib import sha256
from itsdangerous import URLSafeSerializer, BadData
from scriptneko.services.projects import ProjectError


class NotificationTokens:
    def __init__(self, secret):
        self.secret = secret

    def serializer(self):
        return URLSafeSerializer(
            self.secret(),
            salt="notifications-read-v1",
            signer_kwargs={"digest_method": sha256},
        )

    def seal(self, value):
        return self.serializer().dumps(value)

    def open(self, token):
        try:
            return self.serializer().loads(token)
        except (BadData, UnicodeError) as error:
            raise ProjectError(
                "invalid", "Invalid notification snapshot; reload notifications"
            ) from error
