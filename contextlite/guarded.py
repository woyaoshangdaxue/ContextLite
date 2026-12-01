"""Original compression decisions with summary validation at the boundary."""
import json
from .engine import ContextEngine
from .adaptive import Summary
from .tokens import count

class SummaryGuard:
    def __init__(self,provider,store):self.provider,self.store=provider,store;self.covered=set();self.failed=False
    def __getattr__(self,name):return getattr(self.provider,name)
    async def chat(self,messages,tools=None,purpose='agent'):
        if purpose!='summary':return await self.provider.chat(messages,tools,purpose)
        if self.failed:return dict(role='assistant',content='')
        payload=json.loads(messages[-1]['content']);goal=payload['goal'];excerpt=payload.get('history_excerpt','')
        sources={}
        for ref,text in self.store.db.execute("SELECT id,text FROM chunks WHERE source='pruned-message'"):
            if text in excerpt and count(sources)+count(text)<1800:sources[ref]=text
        if not sources:return dict(role='assistant',content='')
        result=await self.provider.chat([dict(role='system',content='Return ONLY JSON matching schema; quote exact source spans; no tools. '+json.dumps(Summary.model_json_schema())),dict(role='user',content=json.dumps(dict(goal=goal,sources=sources),ensure_ascii=False))],purpose='summary')
        try:
            text=result.get('content') or ''
            if 'DSML' in text or 'tool_calls' in text:raise ValueError('tool markup')
            parsed=Summary.model_validate_json(text)
            if parsed.goal!=goal:raise ValueError('goal changed')
            for item in parsed.findings:
                if item.ref not in sources or not item.quote or item.quote not in sources[item.ref]:raise ValueError('unsupported evidence')
            self.covered.update(item.ref for item in parsed.findings)
            self.provider.events[-1]['summary_valid']=True
            return dict(role='assistant',content=parsed.model_dump_json())
        except ValueError:
            self.failed=True
            self.provider.events[-1]['summary_valid']=False
            return dict(role='assistant',content='')

class GuardedLegacy(ContextEngine):
    def __init__(self,settings,provider,store,strategy='adaptive'):
        self.guard=SummaryGuard(provider,store)
        super().__init__(settings,self.guard,store,strategy)
    async def prepare(self,raw,tools):
        result=await super().prepare(raw,tools)
        self.summarized_refs.intersection_update(self.guard.covered)
        return result
