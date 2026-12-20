# SPDX-License-Identifier: GPL-3.0-only
from .native_rgb import OpaqueBgraPreview

def setup(context):
    context.register_image_codec(OpaqueBgraPreview())
