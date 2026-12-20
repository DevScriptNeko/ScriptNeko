from .wee3_startup_quotes import Wee3StartupQuotes
from .wee3_scene_ui import Wee3SceneLabels
from .source_text import WeeHdNativeDisplayText
from .percent_rows import WeeHdNumericPercentRows
from .scene_ui import WeeOptionsLabel
from .route_rows import WeeHdLocaleRows
from .format import WeeXmlFormat

def setup(context):
    context.register_format(WeeXmlFormat())
    context.register_format(WeeHdLocaleRows())
    context.register_format(WeeHdNumericPercentRows())
    context.register_format(WeeOptionsLabel())
    context.register_format(Wee3SceneLabels())
    context.register_format(Wee3StartupQuotes())
    context.register_format(WeeHdNativeDisplayText())
