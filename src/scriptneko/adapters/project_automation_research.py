"""Two fixed-host, bounded read-only requests; no game scripts leave the host.

API contract: https://www.mediawiki.org/wiki/API:REST_API/Reference
Summary: https://www.mediawiki.org/wiki/Page_Content_Service
"""
from datetime import datetime, timezone
from hashlib import sha256
import ipaddress
import json
import re
import socket
from urllib.parse import quote, urlsplit
import requests
from scriptneko.services.edits import EditError

HOST='en.wikipedia.org'
MAX_BYTES=256*1024

def normalized(title):
    value=re.sub(r"\s*\((?:(?:[0-9]{4} )?video game|visual novel)\)\s*$",'',title,flags=re.I)
    return re.sub(r'[^\w]+',' ',value,flags=re.UNICODE).strip().casefold()

class GameResearch:
    def __init__(self, transport=None): self.transport=transport
    def _get(self,path,params=None):
        if not path.startswith(('/w/rest.php/v1/search/page','/api/rest_v1/page/summary/')):
            raise EditError('invalid','Unsupported research endpoint')
        if self.transport is not None:return self.transport(path,params)
        addresses=socket.getaddrinfo(HOST,443,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise EditError('unavailable','Research endpoint did not resolve to public addresses')
        session=requests.Session();session.trust_env=False
        try:
            with session.get('https://'+HOST+path,params=params,headers={'Accept':'application/json','User-Agent':'ScriptNeko/0.1 (local game-localization research)'},timeout=(5,15),allow_redirects=False,stream=True)as response:
                if response.status_code!=200 or 'application/json'not in response.headers.get('Content-Type',''):
                    raise EditError('unavailable','Research source is unavailable or requires a redirect')
                raw=bytearray()
                for chunk in response.iter_content(16384):
                    raw.extend(chunk)
                    if len(raw)>MAX_BYTES:raise EditError('too_large','Research source exceeds its byte cap')
                return json.loads(raw.decode('utf8'))
        except (requests.RequestException,UnicodeError,ValueError,socket.gaierror):
            raise EditError('unavailable','Research source could not be read safely')from None
        finally:session.close()
    def lookup(self,title):
        if type(title)is not str or not 1<=len(title)<=200:raise EditError('input','A game title is required for research')
        search=self._get('/w/rest.php/v1/search/page',{'q':title+' video game','limit':3})
        pages=search.get('pages')if type(search)is dict else None
        if type(pages)is not list or len(pages)>3:raise EditError('response_invalid','Research search returned an invalid result')
        candidates=[row for row in pages if type(row)is dict and type(row.get('title'))is str and normalized(row['title'])==normalized(title)]
        if len(candidates)!=1:raise EditError('confirmation','Research game match is absent or ambiguous; supply verified metadata or disable online enrichment')
        selected=candidates[0];key=selected.get('key')or selected['title'];summary=self._get('/api/rest_v1/page/summary/'+quote(key,safe=''))
        if type(summary)is not dict or summary.get('type')!='standard' or normalized(summary.get('title',''))!=normalized(title):raise EditError('confirmation','Research page is not an unambiguous game article')
        extract=summary.get('extract');url=summary.get('content_urls',{}).get('desktop',{}).get('page')
        if type(extract)is not str or not extract.strip()or type(url)is not str:raise EditError('response_invalid','Research source lacks a usable summary')
        parsed=urlsplit(url)
        if parsed.scheme!='https'or parsed.hostname!=HOST or parsed.username or parsed.password or parsed.port not in(None,443):raise EditError('response_invalid','Research source URL is invalid')
        return dict(source='Wikipedia',url=url,title=summary['title'],retrieved_at=datetime.now(timezone.utc).isoformat(),
            facts=extract[:2400],snapshot_sha256=sha256(json.dumps(summary,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            license='Wikipedia contributor text: CC BY-SA 4.0; source attribution retained',requests=2)
