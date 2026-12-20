"""V45: keyset notification pages use the account/date/ID order directly."""


def notification_feed_index(connection, projects_file):
    connection.execute(
        "CREATE INDEX notifications_feed ON translator_editor_notifications(user_id,created_at DESC,id DESC)"
    )
