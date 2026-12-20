"""Scalar Unicode validation shared by use cases; never rewrites valid text."""


def unicode_text(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return True
