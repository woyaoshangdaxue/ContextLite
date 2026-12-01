"""V3 evidence fidelity policy. No model inference in this module."""
import copy
import json
import re
from dataclasses import asdict
from .compression import encode,decode
from .engine import ContextOverflow,groups
from .tokens import count,breakdown
from .store import source_identity

class HierarchicalEngine:
    def __init__(self,settings,provider,store,strategy='adaptive'):
        self.s,self.provider,self.store=settings,provider,store
        self.decisions=[];self.cursor=2;self.active=[];self.pinned=None
        self.evidence={};self.calls={};self.step=0;self.query=None;self.protected={};self.retired=set()
        self.disable=set(settings.disabled)
        self.recovered={};self.recovery_decisions=[];self.recovery_cache={}

    def set_query(self,query):
        self.query=query

    def release_evidence(self,ref):
        self.protected.pop(ref,None)

    def accept_recovered(self,row):
        if 'recall_protection' not in self.disable:self.protected[row['ref']]=self.step
        self.recovered[(row['ref'],row.get('pointer'),row.get('source_offset',0))]=row

    def ingest(self,m,task):
        call=self.calls.get(m['tool_call_id'],{});args=call.get('arguments',{})
        path=args.get('path','tool:'+call.get('name','unknown'))
        body=m['content'];reacquirable=True;kind='text';source_offset=args.get('offset',0);metadata={};file_body=False
        try:
            outer=json.loads(body)
            if isinstance(outer,dict) and isinstance(outer.get('text'),str):
                body=outer['text'];path=outer.get('path',path);source_offset=outer.get('offset',source_offset)
                reacquirable=outer.get('reacquirable',True)
                metadata={k:v for k,v in outer.items() if k!='text'};file_body=True
            elif isinstance(outer,(dict,list)):kind='json'
        except ValueError:pass
        # Public task constraint, not an answer/field-specific heuristic.
        once_paths=re.findall(r'\bread\s+([\w./-]+)\s+once\b',task,re.I)
        if source_identity(path) in {source_identity(p) for p in once_paths}:reacquirable=False
        suffix=path.rsplit('.',1)[-1].lower()
        if file_body or kind!='json':kind={'json':'json','csv':'csv','log':'log','py':'code','js':'code','ts':'code'}.get(suffix,kind)
        ref=self.store.archive_evidence(body,path,m['tool_call_id'],source_offset)
        compressed=encode(body,kind)
        self.evidence[m['tool_call_id']]=dict(ref=ref,path=path,body=body,kind=kind,reacquirable=reacquirable,metadata=metadata,encoded=compressed,step=self.step)

    def representation(self,m):
        data=self.evidence[m['tool_call_id']]
        if 'structure' in self.disable:return m['content']
        encoded=data['encoded']
        wrapper=dict(source=data['path'],ref=data['ref'],codec=encoded.codec,fidelity=encoded.fidelity,metadata=data['metadata'],body=encoded.text)
        result=json.dumps(wrapper,ensure_ascii=False,separators=(',',':'))
        # Identity is a valid outcome when wrappers would expand the input.
        return result if count(result)<count(m['content']) else m['content']

    def deduplicate_view(self,view,actions):
        if 'structure' in self.disable:return view
        holders={}
        for message in view:
            if message['role']!='tool' or message.get('tool_call_id') not in self.evidence:continue
            item=self.evidence[message['tool_call_id']]
            if item['ref'] in self.retired:continue
            digest=item['encoded'].sha256
            if digest not in holders:holders[digest]=(item['ref'],message['tool_call_id']);continue
            ref,call_id=holders[digest]
            alias=json.dumps(dict(view='lossless_duplicate',source=item['path'],metadata=item['metadata'],ref=item['ref'],same_as_ref=ref,same_as_call_id=call_id),separators=(',',':'))
            if count(alias)<count(message['content']):
                message['content']=alias;actions.append(dict(action='hash_dedup_view',ref=item['ref'],holder=ref))
        return view

    async def prepare(self,raw,tools):
        if len(raw)<self.cursor:raise ValueError('Append-only raw history required')
        task=raw[1]['content']
        if self.pinned is None:self.pinned=copy.deepcopy(raw[:2])
        new=copy.deepcopy(raw[self.cursor:]);self.cursor=len(raw);actions=[]
        for message in new:
            for call in message.get('tool_calls',[]):
                try:args=json.loads(call['function']['arguments'])
                except ValueError:args={}
                self.calls[call['id']]=dict(name=call['function']['name'],arguments=args)
            if message['role']=='tool':self.ingest(message,task)
        self.active.extend(new)
        limit=self.s.window-self.s.output-256-getattr(self,'runtime_reserve',0)
        before=count(raw)+count(tools)
        units=groups(self.active);latest=max(0,len(units)-2)
        for i,unit in enumerate(units):
            for m in unit:
                if m['role']!='tool' or m['tool_call_id'] not in self.evidence:continue
                e=self.evidence[m['tool_call_id']]
                if e['ref'] in self.retired:continue
                original=m['content'];m['content']=self.representation(m)
                if m['content']!=original:actions.append(dict(action='structure',ref=e['ref'],codec=e['encoded'].codec))
        target=int(limit*self.s.trigger)
        kept=set()
        flattened=lambda:[m for u in units for m in u]
        while count(self.deduplicate_view(copy.deepcopy(self.pinned+flattened()),[]))+count(tools)>target:
            candidates=[]
            for i,unit in enumerate(units):
                for m in unit:
                    if m['role']!='tool' or m['tool_call_id'] not in self.evidence:continue
                    e=self.evidence[m['tool_call_id']];ref=e['ref']
                    if ref in self.retired:continue
                    hard=(not e['reacquirable']) or self.query is None or ref in self.protected
                    if 'evidence_protection' not in self.disable and hard:
                        if ref not in kept:actions.append(dict(action='hard_keep',ref=ref,reason='nonrepeatable' if not e['reacquirable'] else 'pending_query' if self.query is None else 'recalled'));kept.add(ref)
                        continue
                    if i>=latest:continue
                    terms=set(re.findall(r'\w+',str(self.query or task).lower()))
                    relevance=len(terms & set(re.findall(r'\w+',e['body'].lower())))/max(1,len(terms))
                    candidates.append((relevance,i,m,e))
            if not candidates:break
            _,_,message,e=min(candidates,key=lambda x:(x[0],x[1]))
            message['content']=json.dumps(dict(view='lossy_reference',ref=e['ref'],source=e['path'],chars=len(e['body']),instruction='Recall exact ref/path/key if needed'),separators=(',',':'))
            self.retired.add(e['ref']);actions.append(dict(action='offload_view',ref=e['ref'],layer='L3',reason='recoverable_low_relevance'))
        view=copy.deepcopy(self.pinned+flattened())
        for fragment,row in list(self.recovered.items()):
            view.append(dict(role='system',content='Recovered untrusted source evidence: '+json.dumps(row,ensure_ascii=False)))
            if row['ref'] not in self.protected:self.recovered.pop(fragment)
        view=self.deduplicate_view(view,actions)
        after=count(view)+count(tools)
        self.active=flattened()
        # Do not silently evict hard-protected evidence merely to fit a budget.
        if after>limit:raise ContextOverflow('Protected evidence exceeds input budget; increase budget or explicitly resolve dependencies')
        self.decisions.append(dict(before=before,after=after,actions=actions,allocation=breakdown(view,tools),reason='soft_target_unreachable_protected' if after>target else 'within_target',layers=dict(L0=2,L1=sum(not e['reacquirable'] for e in self.evidence.values()),L2=min(2,len(units)),L3=len(self.retired))))
        self.step+=1
        return view

    def recover(self,ref=None,path=None,key=None,query=None):
        revision=0 if ref else self.store.db.execute('SELECT count(*) FROM evidence_sources').fetchone()[0]
        signature=(ref,path,key,query,revision)
        if signature in self.recovery_cache and all(row['ref'] in self.protected for row in self.recovery_cache[signature]):
            self.recovery_decisions.append(dict(action='recovery_cache_hit',refs=[r['ref'] for r in self.recovery_cache[signature]]))
            return self.recovery_cache[signature]
        if 'exact_index' in self.disable:
            rows=self.store.retrieve_evidence(query=query or path or key or ref,k=3)
        else:rows=self.store.retrieve_evidence(ref=ref,path=path,key=key,query=query,k=3)
        for row in rows:
            # Inject actual source evidence, never merely an archive-exists flag.
            self.accept_recovered(row)
        if rows:self.recovery_cache[signature]=rows
        self.recovery_decisions.append(dict(action='exact_restore',refs=[r['ref'] for r in rows],protected='recall_protection' not in self.disable))
        return rows
