"""Hard admission limits for private assistant calls, never billing estimates."""
from datetime import datetime, timezone

from scriptneko.services.edits import EditError

DEFAULT_ACCOUNT_LIMITS = dict(daily_tokens=1000000, daily_calls=200, monthly_tokens=10000000)
DEFAULT_INSTALLATION_LIMITS = dict(daily_tokens=10000000, daily_calls=2000,
                                  monthly_tokens=100000000, max_output_tokens=2048,
                                  account_daily_tokens=1000000,account_daily_calls=200,
                                  account_monthly_tokens=10000000)
MAX_MEMBER_LIMITS = dict(daily_tokens=1000000, daily_calls=200, monthly_tokens=10000000)
PROVIDER_FRAMING_RESERVE = 4096


def limits(value, *, installation=False):
    required = set(DEFAULT_INSTALLATION_LIMITS if installation else DEFAULT_ACCOUNT_LIMITS)
    if type(value) is not dict or set(value) != required:
        raise EditError('invalid', 'Complete assistant limits are required')
    maxima = dict(daily_tokens=1000000000, daily_calls=1000000,
                  monthly_tokens=10000000000, max_output_tokens=8192,
                  account_daily_tokens=1000000000,account_daily_calls=1000000,
                  account_monthly_tokens=10000000000) if installation else MAX_MEMBER_LIMITS
    for key, number in value.items():
        minimum = 256 if key == 'max_output_tokens' else 1
        if type(number) is not int or not minimum <= number <= maxima[key]:
            raise EditError('invalid', 'Assistant limits must be positive bounded integers')
    if installation and any(value['account_'+key] > value[key] for key in DEFAULT_ACCOUNT_LIMITS):
        raise EditError('invalid','Account assistant limits cannot exceed installation limits')
    return dict(value)


def validate_installation(value):
    return limits(value,installation=True)


def account_limits(installation):
    return {key:installation['account_'+key] for key in DEFAULT_ACCOUNT_LIMITS}


def periods(now):
    value = datetime.fromtimestamp(now, timezone.utc)
    return value.strftime('%Y-%m-%d'), value.strftime('%Y-%m')


def effective(account, member=None):
    return {key: min(value, member[key]) if member is not None else value for key, value in account.items()}


def request_reservation(system, user, max_output_tokens, *, image_tokens=0):
    # These providers use byte-backed tokenization. One token per UTF-8 byte is
    # deliberately conservative; JSON/chat envelope reserve is additional.
    if type(image_tokens) is not int or not 0<=image_tokens<=65536:
        raise EditError('invalid','Invalid image input token reservation')
    return len(system.encode('utf-8')) + len(user.encode('utf-8')) + PROVIDER_FRAMING_RESERVE + max_output_tokens + image_tokens
