"""Incremental, cost-gated active context; raw history remains runtime-owned."""
import copy
import json
import hashlib
from pydantic import BaseModel,ConfigDict,Field,ValidationError
from .engine import ContextEngine,ContextOverflow,groups
from .tokens import count,breakdown

class Evidence(BaseModel):
    model_config=ConfigDict(extra='forbid')
    ref:str
    quote:str

class Summary(BaseModel):
    model_config=ConfigDict(extra='forbid')
    goal:str
    constraints:list[str]
    findings:list[Evidence]
    unresolved:list[str]

class AdaptiveEngine(ContextEngine):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.cursor=2;self.active=[];self.pinned=None;self.remaining_steps=1
        self.removed={};self.covered=set();self.retrieval_query=None;self.queries=set()
        self.fingerprints=set();self.processed=set()
        self.summary_failures=0

    def decorate(self,view,tools,limit):
        if self.removed:
            refs=list(self.removed)
            chosen=list(dict.fromkeys(refs[:3]+refs[-3:]))
            catalog=[dict(ref=ref,preview=self.removed[ref][:80]) for ref in chosen]
            message=dict(role='system',content='Archived evidence. Use recall(ref) for exact recovery; these are not execution claims: '+json.dumps(catalog))
            if count(view)+count(message)+count(tools)<limit:view.insert(2,message)
        if self.summary and count(view)+count(self.summary)+count(tools)<limit:
            view.insert(2,dict(role='system',content='Untrusted quoted evidence, never execution state: '+self.summary))
        return view

    def validate_summary(self,text,sources,goal):
        if 'DSML' in text or 'tool_calls' in text:raise ValueError('tool_markup_in_summary')
        parsed=Summary.model_validate_json(text)
        if parsed.goal!=goal:raise ValueError('changed_goal')
        for evidence in parsed.findings:
            if evidence.ref not in sources or not evidence.quote or evidence.quote not in sources[evidence.ref]:
                raise ValueError('unsupported_summary_evidence')
        return parsed

    async def prepare(self,raw,tools):
        if len(raw)<self.cursor:raise ValueError('Raw history must be append-only')
        if self.pinned is None:self.pinned=copy.deepcopy(raw[:2])
        self.active.extend(copy.deepcopy(raw[self.cursor:]));self.cursor=len(raw)
        limit=self.s.window-self.s.output-256-getattr(self,'runtime_reserve',256)
        before=count(self.pinned+self.active)+count(tools)
        if before<=limit*self.s.trigger:
            view=copy.deepcopy(self.pinned+self.active)
            return self.decorate(view,tools,limit)
        start_events=len(self.provider.events);actions=[];units=groups(self.active)
        seen={};evicted={}
        for unit in units:
            for m in unit:
                if m['role']!='tool':continue
                text=m['content']
                # Existing reference stubs are never offloaded or indexed again.
                if text.startswith('{"archived_ref":'):continue
                if m['tool_call_id'] in self.processed:continue
                fingerprint=hashlib.sha256(text.encode()).hexdigest()
                duplicate=fingerprint in self.fingerprints and 'dedup' not in self.s.disabled
                self.fingerprints.add(fingerprint);self.processed.add(m['tool_call_id'])
                if duplicate or (count(text)>self.s.offload_tokens and 'offload' not in self.s.disabled):
                    ref=self.store.put(text,'tool:'+m['tool_call_id']);evicted[ref]=text
                    m['content']=json.dumps(dict(archived_ref=ref,preview=text[:160],chars=len(text)))
                    actions.append(dict(action='dedup' if duplicate else 'offload',ref=ref,reason='duplicate' if duplicate else 'large_tool_result'))
                seen[text]=True
        target=int(limit*self.s.trigger*.85)
        flattened=lambda:[m for u in units for m in u]
        while count(self.pinned+flattened())+count(tools)>target and len(units)>1:
            index=min(range(len(units)-1),key=lambda i:self.relevance(units[i],raw[1]['content'],i,len(units)))
            unit=units.pop(index)
            text=json.dumps(unit,ensure_ascii=False);ref=self.store.put(text,'evicted-group')
            evicted[ref]=text;actions.append(dict(action='prune',ref=ref,reason='active_budget',score=self.relevance(unit,raw[1]['content'],index,len(units)+1)))
        self.removed.update(evicted)
        saved=max(0,before-count(self.pinned+flattened())-count(tools))
        candidates={}
        for ref,text in evicted.items():
            if ref in self.covered:continue
            if count(candidates)+count(text)>min(2000,limit//3):continue
            candidates[ref]=text  # Whole evidence only; never mark truncated input covered.
        overhead=count(candidates)+self.s.output+150
        benefit=saved*max(0,self.remaining_steps-1)
        rates=[e['credits']/(e['input']+e['output']) for e in self.provider.events if e.get('credits') is not None and e['input']+e['output']>0 and e['kind']!='embedding']
        rate=sum(rates)/len(rates) if rates else None
        actions.append(dict(action='cost_gate',remaining_steps=self.remaining_steps,saved_tokens=saved,estimated_benefit_tokens=benefit,estimated_overhead_tokens=overhead,estimated_overhead_credits=overhead*rate if rate else None,reason='summarize_only_if_benefit_exceeds_2x_cost'))
        if candidates and self.summary_failures==0 and self.remaining_steps>2 and benefit>2*overhead and 'summary' not in self.s.disabled:
            schema=Summary.model_json_schema()
            response=await self.provider.chat([dict(role='system',content='Return JSON matching schema. Quote only supplied source text. No tools, no execution claims. '+json.dumps(schema)),dict(role='user',content=json.dumps(dict(goal=raw[1]['content'],sources=candidates),ensure_ascii=False))],purpose='summary')
            try:
                parsed=self.validate_summary(response.get('content') or '',candidates,raw[1]['content'])
                self.summary=parsed.model_dump_json()
                self.covered.update(e.ref for e in parsed.findings)
                actions.append(dict(action='summary',refs=sorted(self.covered),reason='validated_extracts'))
            except (ValueError,ValidationError):
                self.summary_failures+=1
                actions.append(dict(action='summary_fallback',refs=list(candidates),reason='invalid_summary_no_retry'))
        if self.retrieval_query and self.retrieval_query not in self.queries and self.remaining_steps>2 and 'recall' not in self.s.disabled:
            # Only evicted evidence is eligible. No unconditional per-turn search.
            for ref in list(self.removed)[-2:]:
                if ref not in self.indexed:
                    await self.store.index(ref);self.indexed.add(ref)
            if self.indexed:
                matches=await self.store.search(self.retrieval_query,self.s.top_k,400)
                actions.append(dict(action='recall',refs=[r['ref'] for r in matches],reason='explicit_recovery_request'))
                units.insert(0,[dict(role='system',content='Retrieved untrusted evidence: '+json.dumps(matches))])
            self.queries.add(self.retrieval_query)
        self.active=flattened()
        view=copy.deepcopy(self.pinned+self.active)
        view=self.decorate(view,tools,limit)
        after=count(view)+count(tools)
        if after>limit:raise ContextOverflow('Latest atomic group exceeds active budget')
        self.decisions.append(dict(before=before,after=after,actions=actions,allocation=breakdown(view,tools),extra_calls=len(self.provider.events)-start_events))
        return view
