from .managed_backlog import BacklogFormat, BacklogPackage
from .wee2_backlog import Wee2BacklogFormat, Wee2BacklogPackage
from .shifted_backlog import BacklogAssembly, BacklogFields
from .wee3_backlog_routes import WEE3


def setup(context):
    context.register_format(BacklogFormat())
    context.register_package_codec(BacklogPackage())
    context.register_format(Wee2BacklogFormat())
    context.register_package_codec(Wee2BacklogPackage())
    context.register_format(BacklogFields(WEE3))
    context.register_package_codec(BacklogAssembly(WEE3))
