# SPDX-License-Identifier: GPL-3.0-only
"""Only an explicit-map scenario format. Archive/image providers stay separate."""
from .scenario import Sc3Adapter


def setup(context):
    context.register_format(Sc3Adapter())
