"""ScriptNeko application API. Importing this package performs no initialization."""


def create_app(*args, **kwargs):
    from .platform_requirements import require_supported_runtime
    require_supported_runtime()
    from .bootstrap.factory import create_app as factory
    return factory(*args, **kwargs)
