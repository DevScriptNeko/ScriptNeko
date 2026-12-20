from .tunnel import TunnelManager
from scriptneko.sdk import PluginError

def setup(context):
    tunnel_manager = TunnelManager(context.data_dir)
    def start(action_context, payload, settings):
        if type(action_context.server_port) is not int or not 1 <= action_context.server_port <= 65535:
            raise PluginError('The running server port could not be determined.')
        return tunnel_manager.start(action_context.server_port)

    context.register_action('start', start)
    context.register_action('status', lambda action_context, payload, settings: tunnel_manager.get_status())
    context.register_action('stop', lambda action_context, payload, settings: tunnel_manager.stop())
    context.on_shutdown(tunnel_manager.stop)
