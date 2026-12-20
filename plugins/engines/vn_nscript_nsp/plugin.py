from .rose2_shared_text import Rose2SharedText
from .rose2_mission_text import Rose2MissionText
from .dialogue import NspDialogue
from .package import NspScriptSet
from .rose2_website_prompt import WebsitePromptPackage, WebsitePromptText


def setup(context):
    context.register_format(Rose2SharedText())
    context.register_format(Rose2MissionText())
    context.register_format(NspDialogue())
    context.register_package_codec(NspScriptSet())
    context.register_format(WebsitePromptText())
    context.register_package_codec(WebsitePromptPackage())
