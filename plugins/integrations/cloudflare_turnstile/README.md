# Cloudflare Turnstile

This API 2 plugin provides a CAPTCHA widget and token verification through Cloudflare Siteverify. It protects application login and the editor guest-password gate. It replaces neither passwords, permissions nor Cloudflare/WAF network protection.

## Configuration and migration

Global Settings → Plugins → Cloudflare Turnstile: Site Key and Secret Key. The one-time [configuration migration](../../../docs/development/CONFIGURATION_SCHEMA.md) moves CLOUDFLARE_SITE_KEY/CLOUDFLARE_SECRET_KEY into PLUGINS.cloudflare_turnstile.settings and removes old fields. Explicit plugin values take precedence. An empty secret field preserves its value; the removal button deletes it after saving. Configure both keys or remove both. Without either key the feature is inactive. Incomplete existing configuration blocks verification instead of skipping it.

Enabling/disabling works without restart. Disabling removes the extra CAPTCHA check but retains password/access checks. Deleting the directory also removes protection after restart. The widget domain must be allowed in the Cloudflare account, including a changing Quick Tunnel address.

## Implementation

setup registers register_challenge(render, verify) and a settings validator. Render returns trusted HTML with the public site key. The host collects challenge_<plugin_id> fields and calls all active verifiers before checking passwords. verify accepts only HTTP 200 and success=true; it rejects missing/invalid tokens, incomplete keys, timeout and errors. Failure to load an enabled plugin does not allow login through.

The browser loads its widget from challenges.cloudflare.com. The server sends the secret, token and IP to Siteverify (10 s timeout). Secrets reach neither HTML nor settings reads. Tokens are not logged. Like other Python plugins, this requires administrator trust.

Dependencies: python -m pip install -r plugins/integrations/cloudflare_turnstile/requirements.txt in the application environment. Code changes require restart.

Offline tests: python tests/test_cloudflare_plugins.py and python tests/test_plugin_app.py. They do not contact Cloudflare.

[Host API](../../../docs/PLUGINS.md) · [Siteverify](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/)
