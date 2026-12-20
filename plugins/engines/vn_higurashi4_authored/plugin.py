# SPDX-License-Identifier: GPL-3.0-only
from .authored import AuthoredSpeakers


def setup(context):
    context.register_format(AuthoredSpeakers())
