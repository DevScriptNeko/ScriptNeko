"""One application-owned assistant worker; at most two calls per human turn."""
from threading import Lock
from uuid import uuid4

from scriptneko.sdk import Cancellation, Invocation
from scriptneko.sdk._scope import invocation_scope


class AiAssistantRunner:
    def __init__(self, runtime, assistant, provider):
        self.runtime, self.assistant, self.provider = runtime, assistant, provider
        self.lock, self.executor, self.future = Lock(), None, None

    def tick(self):
        with self.lock:
            if self.future is not None:
                if not self.future.done():
                    return
                if not self.future.cancelled() and self.future.exception() is not None:
                    self.runtime.error_logger.error('{"event":"ai_assistant_worker_error"}')
                self.future = None
            if self.runtime.closing.is_set():
                return
            if not self.assistant.has_work():
                return
            if self.executor is None:
                self.executor = self.runtime.executor(1)
            self.future = self.executor.submit(self.run_once)

    def run_once(self):
        owner = uuid4().hex
        claimed = self.assistant.claim(owner)
        if claimed is None:
            return None
        row, exchanges = claimed['turn'], claimed['exchanges']
        turn_id = row['id']
        cancellation = Cancellation(lambda:self.runtime.closing.is_set() or self.assistant.should_cancel(turn_id,owner))
        try:
            row['available_tools'] = self.available_tools(row)
            row['supports_tags'] = 'tag_catalog' in row['available_tools']
            with invocation_scope(Invocation(project_id=row['project_id'],actor_id=row['actor_id'],request_id=turn_id,
                surface='ai_assistant',readonly=True,cancellation=cancellation)):
                cancellation.check()
                self.provider.check(row['provider_plan'])
                if exchanges and exchanges[-1]['state'] == 'received':
                    # Persisted replies are parsed locally; no repeated generation.
                    raw = exchanges[-1]['response']
                    final = exchanges[-1]['number'] == 2
                else:
                    exchange = self.assistant.reserve(turn_id,owner)
                    final = exchange['number'] == 2
                    raw = self.provider.execute(row,exchange,final=final,
                        on_request=lambda system,user:self.assistant.capture_request(turn_id,owner,exchange,system,user),
                        on_response=lambda response,tokens:self.assistant.capture_response(turn_id,owner,exchange,response,tokens))
                decoded = self.assistant.parse(row,raw,final=final)
                if decoded['type'] == 'tools':
                    cancellation.check()
                    row = self.assistant.tool_round(turn_id,owner,decoded)
                    row['available_tools'] = self.available_tools(row)
                    row['supports_tags'] = 'tag_catalog' in row['available_tools']
                    cancellation.check()
                    exchange = self.assistant.reserve(turn_id,owner)
                    raw = self.provider.execute(row,exchange,final=True,
                        on_request=lambda system,user:self.assistant.capture_request(turn_id,owner,exchange,system,user),
                        on_response=lambda response,tokens:self.assistant.capture_response(turn_id,owner,exchange,response,tokens))
                    decoded = self.assistant.parse(row,raw,final=True)
                cancellation.check()
                self.provider.check(row['provider_plan'])
                self.assistant.complete(turn_id,owner,decoded)
        except Exception as error:
            code = getattr(error,'code','')
            uncertain = isinstance(error,(TimeoutError,ConnectionError)) or getattr(error,'uncertain',False) or code in {'network','timeout','uncertain'}
            safe = {'invalid','input','disabled','forbidden','not_found','cancelled','budget','budget_calls','budget_tokens','budget_request','call_limit','history_limit','context_too_large','output_limit_changed','budget_unreconciled','provider_changed','response_invalid','response_too_large','too_large'}
            self.assistant.fail(turn_id,owner,code if code in safe else 'uncertain' if uncertain else 'provider',uncertain=uncertain)
        return turn_id

    def available_tools(self,row=None):
        names = ['recent_dialogues','weekly_progress','project_summary','glossary']
        if self.assistant.tags is not None:
            names += ['tag_catalog','query_tagged_entries']
        if self.assistant.read_tools is not None:
            names += list(self.assistant.read_tools.names)
        if row is not None and self.assistant.graphics is not None and self.assistant.graphics.available(row['actor_id'],row['project_id']):
            names += list(self.assistant.graphics.names)
        return self.assistant.allowed_tools(row,names) if row is not None else names
