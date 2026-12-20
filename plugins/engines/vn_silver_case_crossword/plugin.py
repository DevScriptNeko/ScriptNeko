# SPDX-License-Identifier: GPL-3.0-only

from .silver_case_managed_crossword import SilverCaseManagedFormat, SilverCaseManagedPackage


def setup(context):
    context.register_format(SilverCaseManagedFormat())
    context.register_package_codec(SilverCaseManagedPackage())
