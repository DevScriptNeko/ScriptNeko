from .labels import Label, LegacyLabelsArchive


def setup(context):
    context.register_format(Label())
    context.register_archive_codec(LegacyLabelsArchive())
