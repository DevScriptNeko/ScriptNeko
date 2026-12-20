"""Isolated MCP settings presentation fixture; browser actions are mocked."""
import argparse
import logging

from flask import redirect, session
import access_policy
from edit_preview import external_plugins, external_themes
from test_plugin_app import application_fixture, credential_user, seed_session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, required=True)
    args = parser.parse_args()
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with external_plugins() as plugins, external_themes() as themes, application_fixture(
            plugin_root=plugins, appearance_root=themes) as app:
        def login():
            session.clear()
            session.update(seed_session(credential_user(1)))
            return redirect('/')
        app.add_url_rule('/__audit_login', endpoint='mcp_fixture_login', view_func=login)
        app.add_url_rule('/__audit_health', endpoint='mcp_fixture_health', view_func=lambda: {'fixture': True})
        access_policy.PUBLIC.update({'mcp_fixture_login', 'mcp_fixture_health'})
        app.run(host='127.0.0.1', port=args.port, threaded=True, use_reloader=False)


if __name__ == '__main__':
    main()
