# SPDX-License-Identifier: GPL-3.0-only
from .ng_exf1 import NgExf1Archive


def setup(context):
    context.register_archive_codec(NgExf1Archive())
