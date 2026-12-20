"""Register the source-authored Christmas Tina name projection."""
from .complete_actor_projection import TinaActorLabels


def setup(context):
    context.register_format(TinaActorLabels())
