"""Private bounded PNG/JPEG staging, never remote URLs or client paths.

Chunks are deliberately small enough for MCP JSON messages. Image decoding is
outside the writer; consuming verified bytes shares the canonical mutation's
transaction and removes staging bytes in that same transaction.
"""
from base64 import b64decode
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from time import time
from uuid import uuid4

from scriptneko.domain.project_graphics import MAX_FILE_BYTES, digest, fields, identity, revision, text
from scriptneko.services.edits import EditError

CHUNK_BYTES = 48 * 1024
SESSION_SECONDS = 15 * 60
COMPLETED_SECONDS = 24 * 60 * 60
USER_BYTES = 128 * 1024 * 1024
INSTALL_BYTES = 512 * 1024 * 1024
USER_SESSIONS = 8
INSTALL_SESSIONS = 128
PIN_STATES = ('queued','running','paused','uncertain')
PIN_QUERY = """EXISTS(SELECT 1 FROM ai_team_graphic_uploads p JOIN ai_team_runs r ON r.id=p.run_id
    WHERE p.upload_id=s.id AND r.kind='graphics' AND r.actor_id=s.actor_id AND r.project_id=s.project_id
    AND r.state IN ('queued','running','paused','uncertain'))"""


@dataclass(frozen=True)
class PreparedGraphicUpload:
    upload_id: str
    actor_id: int
    project_id: str
    filename: str
    sha256: str
    mime: str
    width: int
    height: int
    size: int
    content: bytes | None

    def image(self):
        return {key:getattr(self,key) for key in ('filename','sha256','mime','width','height','size','content')}


class GraphicsUploads:
    def __init__(self, graphics, *, clock=time):
        self.graphics, self.clock = graphics, clock

    def _cleanup(self,work):
        now=self.clock()
        work.connection.execute("UPDATE graphic_upload_sessions AS s SET expires_at=max(expires_at,?) WHERE state='ready' AND "+PIN_QUERY,(now+COMPLETED_SECONDS,))
        work.connection.execute('DELETE FROM graphic_upload_sessions AS s WHERE expires_at<=? AND NOT (state=\'ready\' AND '+PIN_QUERY+')',(now,))

    def _row(self,work,actor,pid,upload_id):
        self.graphics.authorize_in_work(work,actor,pid,'edit')
        row=work.connection.execute('SELECT * FROM graphic_upload_sessions WHERE id=? AND actor_id=? AND project_id=?',
            (identity(upload_id),actor.user_id,pid)).fetchone()
        if row is None:
            raise EditError('not_found','Private graphic upload expired or was not found')
        row=dict(row)
        pinned=row['state']=='ready' and work.connection.execute('SELECT 1 FROM graphic_upload_sessions s WHERE s.id=? AND '+PIN_QUERY,(upload_id,)).fetchone() is not None
        if row['expires_at']<=self.clock() and not pinned:
            raise EditError('not_found','Private graphic upload expired or was not found')
        row['pinned']=pinned
        if pinned:
            row['expires_at']=max(row['expires_at'],self.clock()+COMPLETED_SECONDS)
        return row

    @staticmethod
    def _public(row):
        return dict(success=True,upload_id=row['id'],state=row['state'],received_bytes=row['received_bytes'],
            total_bytes=row['total_bytes'],sha256=row['sha256'],expires_at=row['expires_at'],chunk_bytes=CHUNK_BYTES,
            pinned=bool(row.get('pinned',False)) if isinstance(row,dict) else False)

    def release_run_in_work(self,work,pid,run_id):
        """Host-only retention after a terminal run, including revoked owners.

        This housekeeping method never grants access or reads image bytes. It
        must also work while a revoked actor's leased run is marked failed.
        """
        identity(pid);identity(run_id)
        row=work.connection.execute('SELECT actor_id,state FROM ai_team_runs WHERE id=? AND project_id=?',(run_id,pid)).fetchone()
        if row is None or row['state'] in PIN_STATES:
            return
        work.connection.execute("""UPDATE graphic_upload_sessions SET expires_at=max(expires_at,?)
            WHERE project_id=? AND actor_id=? AND state='ready' AND id IN
            (SELECT upload_id FROM ai_team_graphic_uploads WHERE run_id=?)""",(self.clock()+COMPLETED_SECONDS,pid,row['actor_id'],run_id))

    def begin(self,actor,pid,body):
        fields(body,{'operation_id','filename','total_bytes','sha256'},{'operation_id','filename','total_bytes','sha256'})
        operation=identity(body['operation_id'])
        filename=text(body['filename'],'filename',255,required=True)
        if ('/' in filename or '\\' in filename or '\r' in filename or '\n' in filename
                or not filename.lower().endswith(('.png','.jpg','.jpeg'))):
            raise EditError('invalid','Supply a PNG/JPEG filename without a path')
        size=body['total_bytes'];hash_value=body['sha256']
        if type(size) is not int or not 1<=size<=MAX_FILE_BYTES:
            raise EditError('too_large','A graphic upload contains at most 32 MiB')
        if type(hash_value) is not str or len(hash_value)!=64 or any(c not in '0123456789abcdef' for c in hash_value):
            raise EditError('invalid','A lowercase SHA-256 image digest is required')
        fingerprint=digest(['graphic_upload',pid,body])
        with self.graphics.work(write=True) as work:
            self.graphics.authorize_in_work(work,actor,pid,'edit')
            self._cleanup(work)
            existing=work.connection.execute('SELECT * FROM graphic_upload_sessions WHERE actor_id=? AND operation_id=?',
                (actor.user_id,operation)).fetchone()
            if existing:
                if existing['fingerprint']!=fingerprint:
                    raise EditError('operation_conflict','Graphic upload operation identity was reused')
                result=self._public(self._row(work,actor,pid,existing['id']));work.commit();return result
            usage=work.connection.execute("SELECT count(*) AS sessions,coalesce(sum(total_bytes),0) AS bytes FROM graphic_upload_sessions WHERE state IN ('receiving','ready')").fetchone()
            own=work.connection.execute("SELECT count(*) AS sessions,coalesce(sum(total_bytes),0) AS bytes FROM graphic_upload_sessions WHERE actor_id=? AND state IN ('receiving','ready')",(actor.user_id,)).fetchone()
            all_sessions=work.connection.execute('SELECT count(*) FROM graphic_upload_sessions').fetchone()[0]
            own_sessions=work.connection.execute('SELECT count(*) FROM graphic_upload_sessions WHERE actor_id=?',(actor.user_id,)).fetchone()[0]
            if (usage['sessions']>=INSTALL_SESSIONS or usage['bytes']+size>INSTALL_BYTES or own['sessions']>=USER_SESSIONS or own['bytes']+size>USER_BYTES
                    or all_sessions>=4096 or own_sessions>=256):
                raise EditError('too_large','Private graphic upload staging capacity is reached')
            uid=uuid4().hex;now=self.clock()
            work.connection.execute('''INSERT INTO graphic_upload_sessions(id,actor_id,project_id,operation_id,fingerprint,filename,sha256,total_bytes,created_at,expires_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)''',(uid,actor.user_id,pid,operation,fingerprint,filename,hash_value,size,now,now+SESSION_SECONDS))
            result=self._public(self._row(work,actor,pid,uid));work.commit();return result

    def chunk(self,actor,pid,upload_id,body):
        fields(body,{'offset','data'},{'offset','data'})
        offset=revision(body['offset']);encoded=body['data']
        if type(encoded) is not str or not 4<=len(encoded)<=65536:
            raise EditError('too_large','An upload chunk contains at most 48 KiB')
        try:
            content=b64decode(encoded,validate=True)
        except (ValueError,TypeError):
            raise EditError('invalid','Supply canonical base64 image bytes') from None
        if not 1<=len(content)<=CHUNK_BYTES:
            raise EditError('too_large','An upload chunk contains 1 byte to 48 KiB')
        chunk_hash=sha256(content).hexdigest()
        with self.graphics.work(write=True) as work:
            row=self._row(work,actor,pid,upload_id)
            if row['state'] not in ('receiving','ready'):
                raise EditError('state','Graphic upload is already consumed or cancelled')
            existing=work.connection.execute('SELECT content,sha256 FROM graphic_upload_chunks WHERE upload_id=? AND chunk_offset=?',(upload_id,offset)).fetchone()
            if existing:
                if existing['sha256']!=chunk_hash or existing['content']!=content:
                    raise EditError('operation_conflict','A chunk offset cannot be reused with different bytes')
            else:
                if row['state']!='receiving' or offset!=row['received_bytes'] or offset+len(content)>row['total_bytes']:
                    raise EditError('conflict','Append exactly at received_bytes without gaps or overlaps')
                if len(content)!=CHUNK_BYTES and offset+len(content)!=row['total_bytes']:
                    raise EditError('invalid','Only the final chunk may be shorter than 48 KiB')
                work.connection.execute('INSERT INTO graphic_upload_chunks(upload_id,chunk_offset,sha256,content) VALUES (?,?,?,?)',(upload_id,offset,chunk_hash,content))
                work.connection.execute('UPDATE graphic_upload_sessions SET received_bytes=received_bytes+? WHERE id=?',(len(content),upload_id))
            result=self._public(self._row(work,actor,pid,upload_id));work.commit();return result

    def status(self,actor,pid,upload_id):
        with self.graphics.work(write=True) as work:
            row=self._row(work,actor,pid,upload_id)
            result=self._public(row);work.commit();return result

    def cancel(self,actor,pid,upload_id):
        with self.graphics.work(write=True) as work:
            row=self._row(work,actor,pid,upload_id)
            if row['state']=='consumed':
                raise EditError('state','A consumed image version cannot be cancelled through staging')
            work.connection.execute("UPDATE graphic_upload_sessions SET state='cancelled',expires_at=max(expires_at,?) WHERE id=?",(self.clock()+COMPLETED_SECONDS,upload_id))
            work.connection.execute('DELETE FROM graphic_upload_chunks WHERE upload_id=?',(upload_id,))
            result=self._public(self._row(work,actor,pid,upload_id));work.commit();return result

    @staticmethod
    def _content(work,row):
        chunks=work.connection.execute('SELECT chunk_offset,sha256,content FROM graphic_upload_chunks WHERE upload_id=? ORDER BY chunk_offset',(row['id'],)).fetchall()
        data=bytearray()
        for chunk in chunks:
            if chunk['chunk_offset']!=len(data) or sha256(chunk['content']).hexdigest()!=chunk['sha256']:
                raise EditError('unavailable','Private graphic upload evidence is corrupt')
            data.extend(chunk['content'])
        if len(data)!=row['total_bytes'] or sha256(data).hexdigest()!=row['sha256']:
            raise EditError('invalid','Graphic upload bytes do not match the announced SHA-256 digest')
        return bytes(data)

    def preview(self,actor,pid,upload_id):
        with self.graphics.work() as work:
            row=self._row(work,actor,pid,upload_id)
            if row['state']!='ready':
                raise EditError('state','Only a verified ready private image can be previewed')
            data=self._content(work,row)
        result=self.graphics.images.render(data,'preview')
        with self.graphics.work() as work:
            current=self._row(work,actor,pid,upload_id)
            if current['state']!='ready' or current['fingerprint']!=row['fingerprint']:
                raise EditError('conflict','Private upload changed while preparing its preview')
        return result

    def _team_row(self,work,actor,pid,run_id,graphic_id):
        """Authorize read-only access to an immutable run's private image input.

        This binding never delegates upload ownership or authorizes consumption.
        Terminal runs may retain a preview until their private input expires.
        """
        self.graphics.authorize_in_work(work,actor,pid,'read')
        identity(run_id);identity(graphic_id)
        run=work.connection.execute("SELECT actor_id,state,snapshot FROM ai_team_runs WHERE id=? AND project_id=? AND kind='graphics'",(run_id,pid)).fetchone()
        if run is None or run['state'] not in (*PIN_STATES,'failed','completed','cancelled','imported'):
            raise EditError('state','Prepared image belongs to an unavailable graphics workflow')
        row=work.connection.execute('''SELECT s.* FROM ai_team_graphic_uploads p JOIN graphic_upload_sessions s ON s.id=p.upload_id
            JOIN translator_users u ON u.id=s.actor_id AND u.is_active=1
            WHERE p.run_id=? AND p.graphic_id=? AND s.project_id=? AND s.actor_id=?
            AND (u.role='admin' OR EXISTS(SELECT 1 FROM translator_project_access a WHERE a.user_id=u.id AND a.project_id=s.project_id))''',
            (run_id,graphic_id,pid,run['actor_id'])).fetchone()
        if row is None or row['state']!='ready':
            raise EditError('conflict','Prepared graphics workflow input is unavailable or was cancelled')
        row=dict(row)
        if row['expires_at']<=self.clock() and run['state'] not in PIN_STATES:
            raise EditError('not_found','Prepared workflow input expired')
        snapshot=json.loads(run['snapshot'])
        evidence=next((value for value in snapshot.get('prepared_uploads',[]) if value['graphic_id']==graphic_id and value['upload_id']==row['id']),None)
        if (evidence is None or any(evidence.get(key)!=row[key] for key in ('filename','sha256','mime','width','height'))
                or evidence.get('size')!=row['total_bytes']):
            raise EditError('conflict','Prepared workflow image differs from its immutable input evidence')
        return row

    def preview_for_team_run(self,actor,pid,run_id,graphic_id):
        with self.graphics.work() as work:
            row=self._team_row(work,actor,pid,run_id,graphic_id)
            data=self._content(work,row)
        result=self.graphics.images.render(data,'preview')
        with self.graphics.work() as work:
            current=self._team_row(work,actor,pid,run_id,graphic_id)
            if current['id']!=row['id'] or current['fingerprint']!=row['fingerprint']:
                raise EditError('conflict','Prepared workflow input changed during preview processing')
        return result

    def prepare(self,actor,pid,upload_id):
        with self.graphics.work(write=True) as work:
            row=self._row(work,actor,pid,upload_id)
            if row['state']=='consumed':
                result=PreparedGraphicUpload(upload_id,actor.user_id,pid,row['filename'],row['sha256'],row['mime'],row['width'],row['height'],row['total_bytes'],None)
                work.commit();return result
            if row['state']=='cancelled' or row['received_bytes']!=row['total_bytes']:
                raise EditError('state','Complete the private graphic upload before applying it')
            data=self._content(work,row)
            work.commit()
        verified=self.graphics.images.prepare(BytesIO(bytes(data)),row['filename'])
        with self.graphics.work(write=True) as work:
            current=self._row(work,actor,pid,upload_id)
            if current['state'] not in ('receiving','ready') or current['fingerprint']!=row['fingerprint']:
                raise EditError('conflict','Private graphic upload changed during decoding')
            expiry=self.clock()+COMPLETED_SECONDS if current['state']=='receiving' else current['expires_at']
            work.connection.execute("UPDATE graphic_upload_sessions SET state='ready',mime=?,width=?,height=?,expires_at=? WHERE id=?",(verified['mime'],verified['width'],verified['height'],expiry,upload_id))
            work.commit()
        return PreparedGraphicUpload(upload_id,actor.user_id,pid,verified['filename'],verified['sha256'],verified['mime'],verified['width'],verified['height'],verified['size'],verified['content'])

    def consume_in_work(self,work,actor,pid,prepared,operation):
        if isinstance(prepared,PreparedGraphicUpload) and prepared.actor_id==actor.user_id and prepared.project_id==pid:
            row=self._row(work,actor,pid,prepared.upload_id)
        else:
            raise EditError('forbidden','Graphic image evidence belongs to another actor or project')
        if row['state']!='ready' or prepared.content is None or row['sha256']!=prepared.sha256 or len(prepared.content)!=row['total_bytes']:
            raise EditError('state','A verified ready graphic upload is required')
        work.connection.execute("UPDATE graphic_upload_sessions SET state='consumed',consumed_operation_id=? WHERE id=?",(identity(operation),prepared.upload_id))
        work.connection.execute('DELETE FROM graphic_upload_chunks WHERE upload_id=?',(prepared.upload_id,))

    def stage(self,actor,pid,body,stream,filename):
        """Application multipart intake into the same private staging contract."""
        fields(body,{'operation_id'},{'operation_id'})
        self.graphics.authorize(actor,pid,'edit')
        prepared=self.graphics.images.prepare(stream,filename)
        created=self.begin(actor,pid,dict(operation_id=body['operation_id'],filename=prepared['filename'],total_bytes=prepared['size'],sha256=prepared['sha256']))
        upload_id=created['upload_id']
        if created['state'] in ('ready','consumed'):
            return created
        from base64 import b64encode
        for offset in range(created['received_bytes'],prepared['size'],CHUNK_BYTES):
            self.chunk(actor,pid,upload_id,dict(offset=offset,data=b64encode(prepared['content'][offset:offset+CHUNK_BYTES]).decode('ascii')))
        self.prepare(actor,pid,upload_id)
        return self.status(actor,pid,upload_id)
