"""Best-effort account feed invalidation after a committed notification change."""

import logging


def notification_changed(changed, user_id):
    if changed is None:
        return
    try:
        changed(user_id)
    except Exception:
        # A transport outage cannot turn a committed mutation into a failure.
        logging.getLogger(__name__).warning("Notification saved; live delivery unavailable", exc_info=True)
