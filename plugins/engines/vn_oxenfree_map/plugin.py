# SPDX-License-Identifier: GPL-3.0-only
from .map_coordinated_package import MapDocument, MapPackage
from scriptneko.sdk import Cancellation


def setup(context):
    host = context.host
    cancellation = Cancellation(lambda: host.invocation.cancellation.requested) if host is not None else None
    context.register_format(MapDocument())
    context.register_package_codec(MapPackage(cancellation))
