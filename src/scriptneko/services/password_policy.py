"""One policy for newly created or replaced account and guest passwords.

Authentication deliberately accepts existing credentials without applying this
creation policy. Passwords are Unicode text and are never stripped or truncated.
"""

MIN_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 1024


def validate_new_password(password):
    if (
        not isinstance(password, str)
        or not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH
    ):
        raise ValueError(
            f"Password must contain {MIN_PASSWORD_LENGTH}–{MAX_PASSWORD_LENGTH} characters"
        )
    try:
        password.encode("utf-8")
    except UnicodeError as error:
        raise ValueError("Password must contain valid Unicode") from error
