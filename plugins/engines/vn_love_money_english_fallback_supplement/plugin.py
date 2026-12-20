from .english_csv_supplement import EnglishCsvSupplementArchive, EnglishCsvSupplementText

def setup(context):
    context.register_package_codec(EnglishCsvSupplementArchive())
    context.register_format(EnglishCsvSupplementText())
