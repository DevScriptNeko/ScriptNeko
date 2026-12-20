# SPDX-License-Identifier: GPL-3.0-only
from .archive import KyotoGame2Archive
from .tables import CATALOGUE

def setup(context):
    context.register_archive_codec(KyotoGame2Archive(CATALOGUE, 'b7aa24c61eb4b96c925087ff91ddeb690a3dfa1d8775b10b621edf167c0657f9'))
