"""V46: durable size accounting for files, reservations and pending cleanup.

No filesystem reads during schema migration. Historical sizes are explicitly
unknown and consume the maximum allowed file budget until removed or exported
and reimported with a verified manifest size; missing files never create credit.
"""


def attachment_capacity(conn, _):
    for table in ('translator_editor_attachments', 'attachment_operations', 'attachment_cleanup'):
        conn.execute(f'ALTER TABLE {table} ADD COLUMN size INTEGER CHECK(size IS NULL OR size BETWEEN 1 AND 8388608)')
    conn.execute("""CREATE INDEX attachment_capacity_pending ON attachment_operations(project_id,entry_id)
        WHERE state='pending' AND kind='upload'""")
    conn.execute('CREATE INDEX attachment_capacity_cleanup ON attachment_cleanup(project_id,entry_id)')
    conn.execute('DROP TRIGGER attachment_file_cleanup')
    conn.execute('''CREATE TRIGGER attachment_file_cleanup AFTER DELETE ON translator_editor_attachments
        BEGIN INSERT OR IGNORE INTO attachment_cleanup(project_id,storage_folder,entry_id,filename,size)
        SELECT d.project_id,p.folder,OLD.entry_id,OLD.filename,OLD.size
        FROM documents d JOIN projects p ON p.id=d.project_id WHERE d.id=OLD.document_id; END''')
