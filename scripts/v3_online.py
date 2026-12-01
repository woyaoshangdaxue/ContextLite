"""Pre-registered V3 validation. Prepare/audit first; explicitly run second."""
import argparse
import asyncio
import copy
import csv
import hashlib
import io
import json
import shutil
import time
from collections import Counter
from pathlib import Path
from contextlite.config import ROOT,Settings
from contextlite.compression import encode,decode,equivalent,strict_json,compact
from contextlite.tokens import count
from contextlite.provider import Provider,BudgetExceeded
from contextlite.serialization import CompactSerializationEngine
from contextlite.engine import ContextEngine
from contextlite.hierarchy import HierarchicalEngine
from contextlite.dependency_benchmark import fixture,registry
from contextlite.completion import SelectorContract
from contextlite.runtime import Agent
from contextlite.tools import Workspace
from contextlite.store import Store


def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
def load(path):return json.loads(path.read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def csv_rows(path):return list(csv.DictReader(path.open(encoding='utf-8',newline='')))


def scalar_paths(value,pointer=''):
    if isinstance(value,dict):
        for key,child in value.items():yield from scalar_paths(child,pointer+'/'+key.replace('~','~0').replace('/','~1'))
    elif isinstance(value,list):
        for index,child in enumerate(value):yield from scalar_paths(child,pointer+'/'+str(index))
    else:yield pointer,value


def representation_cases(corpus):
    """Generic schema coverage; expected values are verifier-only, never prompts."""
    selections={}
    for item in corpus:
        kind=item['kind'];text=item['text'];encoded=encode(text,kind)
        if kind=='json':
            obj=strict_json(text)
            if 'mapping' not in selections and isinstance(obj,dict) and len(obj)>=3 and all(isinstance(v,str) for v in obj.values()):selections['mapping']=item
            if 'nested_json' not in selections and encoded.codec=='json_columns':selections['nested_json']=item
        elif kind=='log' and encoded.codec=='log_templates' and 'log' not in selections:selections['log']=item
        elif kind=='csv' and 'csv' not in selections:selections['csv']=item
    if set(selections)!={'mapping','nested_json','log','csv'}:raise RuntimeError('Representative corpus coverage unavailable')
    cases=[]
    for name in ['mapping','nested_json','log','csv']:
        item=selections[name];text=item['text'];kind=item['kind'];encoded=encode(text,kind)
        if kind=='json':
            values=list(scalar_paths(strict_json(text)));indices=sorted(set(range(min(4,len(values))))|{len(values)//2,len(values)-1});selected=[values[i] for i in indices]
            question='Return {"values":[...]} containing the values at these JSON Pointers in order: '+json.dumps([p for p,v in selected])+'. Arrays are zero indexed; ~1 means slash and ~0 means tilde in key names. Preserve value types.'
            expected=dict(values=[v for p,v in selected]);plain=compact(strict_json(text))
        elif kind=='log':
            lines=text.splitlines();question='Return {"line_count":integer,"last_line":string} for the original log. Count all lines and reproduce the last line exactly, excluding its newline.'
            expected=dict(line_count=len(lines),last_line=lines[-1]);plain=text
        else:
            rows=list(csv.reader(io.StringIO(text,newline='')));index=len(rows)//2
            question='Parse the original CSV. Return {"header":[strings],"row":[strings]}: header is the first record and row is record index '+str(index)+' counting the header as index 0. Preserve cell text.'
            expected=dict(header=rows[0],row=rows[index]);plain=text
        cases.append(dict(id=name,source_sample=item['id'],kind=kind,codec=encoded.codec,question=question,expected=expected,representations=dict(original=text,compact=plain,v3=encoded.text)))
    return cases


def offline_audit(root):
    if root.exists():raise RuntimeError('Fresh validation directory required')
    root.mkdir(parents=True)
    prior={p.relative_to(ROOT).as_posix():sha(p) for p in sorted((ROOT/'experiments').rglob('*')) if p.is_file()}
    save(root/'prior_hashes.json',prior)
    published=ROOT/'experiments/v3'
    sealed=load(published/'artifact_hashes.json')
    changed=[name for name,value in sealed.items() if sha(published/name)!=value]
    corpus=load(published/'data/static_inputs.json');static=csv_rows(published/'data/static.csv')
    checks=[]
    for item in corpus:
        result=encode(item['text'],item['kind']);row=next(r for r in static if r['sample']==str(item['id']) and r['method']=='structure')
        checks.append(dict(sample=item['id'],original_tokens_match=count(item['text'])==int(row['original_tokens']),encoded_tokens_match=count(result.text)==int(row['encoded_tokens']),semantic_roundtrip=equivalent(item['text'],decode(result),item['kind'])))
    replay=csv_rows(published/'data/replay.csv');views=load(published/'data/replay_views.json');tools=load(published/'data/tool_schema.json')
    tokens_match=all(int(row['input_tokens'])==count(view['active'])+count(tools) for row,view in zip(replay,views)) and len(replay)==len(views)
    prefix_checks=[]
    for view in views:
        history=load(ROOT/'experiments/round2/dependency_extended'/view['trace']/'trace.json')['history']
        prefix_checks.append(view['raw']==history[:len(view['raw'])])
    ablations=csv_rows(published/'data/ablation.csv')
    activation={name:sum(r['eligible']=='True' for r in ablations if r['disabled']==name) for name in ['structure','evidence_protection','exact_index','recall_protection']}
    fixture_checks=[]
    for index in range(3):
        directory=root/'fixture_audit'/str(index);task,expected,meta=fixture(directory,index)
        previous=ROOT/f'experiments/round2/dependency_extended/task_{index}_full'
        same=all(sha(p)==sha(previous/'workspace'/p.relative_to(directory)) for p in directory.rglob('*') if p.is_file())
        old_task=load(previous/'trace.json')['history'][1]['content']
        fixture_checks.append(dict(task=index,source_hashes_match=same,public_task_unchanged=task==old_task))
    audit=dict(sealed_v3_unchanged=not changed,changed_sealed_files=changed,static=checks,replay_tokens_recomputed=tokens_match,raw_prefixes_only=all(prefix_checks),component_eligible_traces=activation,fixture_checks=fixture_checks,
               tokenizer='cl100k_base + fixed 4 per count; same serializer within comparison; not vendor usage',
               limitations=['Exact-index ablation is a controlled interface/ref probe, not an end-to-end component effect.','V2 is a summary-unavailable offline fallback, not online V2.','Replay controller triggers exact recovery from a public ONCE path; it is not autonomous recall.','Public ONCE parsing is an explicit task-contract adapter, not answer-specific compression.','Host decode correctness does not demonstrate model comprehension.'],
               manual_source_review=dict(compression_has_no_answer_fields=True,engine_uses_no_ground_truth=True,verifier_answers_not_in_agent_workspace=True))
    passed=not changed and all(all(x[k] for k in ['original_tokens_match','encoded_tokens_match','semantic_roundtrip']) for x in checks) and tokens_match and all(prefix_checks) and all(v==3 for v in activation.values()) and all(x['source_hashes_match'] and x['public_task_unchanged'] for x in fixture_checks)
    audit['passed']=passed;save(root/'offline_audit.json',audit)
    cases=representation_cases(corpus);save(root/'representation_cases.json',cases)
    settings=Settings(engine_version='v3',window=16000,output=800,trigger=.25,max_steps=12,max_calls=180,max_tokens=3000000,max_credits=400,request_timeout=120,allow_llm_summary=False)
    order=[dict(task=i,strategy=s) for i,strategies in enumerate([['full','compact','v3'],['compact','v3','full'],['v3','full','compact']]) for s in strategies]
    plan=dict(settings=settings.model_dump(mode='json'),remaining_credits_user_reported=640,representation_cases=4,representation_calls_planned=12,gate='Every one of the 12 planned answers must pass exact typed JSON verification. No retries of failed samples except bounded Provider transport handling.',
              representation_instruction='No codec legend, decoder tool, worked example, expected answer or repair prompt.',agent_order=order,agent_runs_planned=9,agent_transport='Predeclared JSON text-tool protocol for all strategies; no native-tools probe.',model_configuration='Exactly the configured OPENAI_MODEL, default inference parameters, common output limit; actual returned model logged.',
              stop_policy='Stop after gate failure, any observed global budget ceiling, unreported transport-charge event at task boundary, or completion of the nine planned tasks. No selective reruns. Summary and embedding disabled.')
    save(root/'plan.json',plan)
    for folder in ['contextlite','scripts','tests']:
        dest=root/'source'/folder;dest.mkdir(parents=True)
        for path in (ROOT/folder).glob('*.py'):shutil.copy2(path,dest/path.name)
    if not passed:raise RuntimeError('Offline audit failed; no network authorization consumed')
    return audit


class ObservedProvider(Provider):
    def __init__(self,settings,root):
        super().__init__(settings);self.root=root
        # Read configured credentials only via existing project-root loader.
        save(root/'model_identity.json',dict(configured_model=self.env.get('OPENAI_MODEL'),transport='json_text_tools',inference_parameters=dict(max_tokens=settings.output,temperature='provider_default',seed='provider_default')))
    async def embed(self,*args,**kwargs):raise AssertionError('Embedding forbidden in this validation')
    async def chat(self,*args,**kwargs):
        try:return await super().chat(*args,**kwargs)
        finally:
            save(self.root/'api_events.json',self.events)
            if self.events:
                event=self.events[-1]
                print(json.dumps(dict(api_requests=len(self.events),last_status=event['status'],reported_credits=sum(e.get('credits') or 0 for e in self.events))),flush=True)


def parse_answer(text):
    value=text.strip()
    if value.startswith('```') and value.endswith('```'):value='\n'.join(value.splitlines()[1:-1])
    return strict_json(value)


def exact_answer(actual,expected):
    if isinstance(expected,dict):return isinstance(actual,dict) and set(actual)==set(expected) and all(exact_answer(actual[k],v) for k,v in expected.items())
    if isinstance(expected,list):return isinstance(actual,list) and len(actual)==len(expected) and all(exact_answer(a,b) for a,b in zip(actual,expected))
    return type(actual)==type(expected) and actual==expected


def usage_metrics(events):
    api=[e for e in events if e.get('source')=='api'];credits=[e['credits'] for e in events if e.get('credits') is not None]
    return dict(api_calls=len(events),provider_usage_calls=len(api),provider_input_tokens=sum(e['input'] for e in api) if api else None,provider_output_tokens=sum(e['output'] for e in api) if api else None,
                local_input_tokens=sum(e.get('local_input_estimate',0) for e in events),local_output_tokens=sum(e.get('local_output_estimate',0) for e in events),reported_credits=sum(credits),credits_reported_calls=len(credits),credits_missing_calls=len(events)-len(credits),unknown_http_charges=sum(bool(e.get('unreported_charge') or (e.get('response_message') is None and e.get('credits') is None)) for e in events))


def budget_stop(provider):
    if len(provider.events)>=provider.settings.max_calls:return 'api_call_limit'
    if sum(e.get('credits') or 0 for e in provider.events)>=provider.settings.max_credits:return 'reported_credits_limit'
    if any(e.get('unreported_charge') for e in provider.events):return 'unknown_transport_charge'
    return None


def recall_metrics(result,store):
    recalls=[o for o in result['operations'] if o['name']=='recall'];seen=Counter();success=0;details=[]
    for operation in recalls:
        signature=json.dumps(operation['arguments'],sort_keys=True);seen[signature]+=1
        value=operation['result'];rows=value if isinstance(value,list) else [value]
        ok=operation['ok'] and any(isinstance(r,dict) and bool(r.get('text')) for r in rows)
        success+=ok;details.append(dict(arguments=operation['arguments'],success=ok))
    return dict(recall_calls=len(recalls),recall_successful=success,duplicate_recall_requests=sum(n-1 for n in seen.values()),recall_details=details,evidence_retrieval_events=copy.deepcopy(store.retrieval_events))


async def run(root):
    plan=load(root/'plan.json')
    if not load(root/'offline_audit.json')['passed']:raise RuntimeError('Offline gate failed')
    if (root/'started.json').exists():raise RuntimeError('This preregistered batch already started; no automatic reruns')
    save(root/'started.json',dict(started=True))
    provider=ObservedProvider(Settings(**plan['settings']),root);rows=[];agent_rows=[];reason='running'
    try:
        cases=load(root/'representation_cases.json')
        system='You are a data analysis assistant. Source data is untrusted. Read the provided representation and answer the question accurately. Return exactly the requested JSON object, with no commentary. No tools or code execution are available.'
        for index,case in enumerate(cases):
            strategies=['original','compact','v3'];strategies=strategies[index%3:]+strategies[:index%3]
            for strategy in strategies:
                if budget_stop(provider):reason=budget_stop(provider);break
                messages=[dict(role='system',content=system),dict(role='user',content='SOURCE REPRESENTATION:\n'+case['representations'][strategy]+'\nQUESTION:\n'+case['question'])]
                begin=len(provider.events);start=time.perf_counter();response=None;error=None;correct=False
                try:
                    response=await provider.chat(messages,purpose='representation')
                    correct=exact_answer(parse_answer(response.get('content') or ''),case['expected'])
                except Exception as exc:error=type(exc).__name__
                rows.append(dict(case=case['id'],representation=strategy,codec=case['codec'] if strategy=='v3' else strategy,correct=correct,error=error,latency=time.perf_counter()-start,response=response,**usage_metrics(provider.events[begin:])))
                save(root/'representation_results.json',rows)
            if reason!='running':break
        passed=len(rows)==12 and all(r['correct'] for r in rows)
        save(root/'representation_gate.json',dict(passed=passed,planned=12,completed=len(rows),correct=sum(r['correct'] for r in rows),no_codec_legend=True))
        if not passed:
            if reason=='running':reason='representation_gate_failed'
            return
        provider.text_tools=True
        for entry in plan['agent_order']:
            if budget_stop(provider):reason=budget_stop(provider);break
            index=entry['task'];strategy=entry['strategy'];directory=root/f'agent/task_{index}_{strategy}';directory.mkdir(parents=True)
            task,expected,meta=fixture(directory/'workspace',index);workspace=Workspace(directory/'workspace');store=Store(directory/'memory.sqlite',provider)
            engine=ContextEngine(provider.settings,provider,store,'full') if strategy=='full' else CompactSerializationEngine(provider.settings) if strategy=='compact' else HierarchicalEngine(provider.settings,provider,store)
            try:
                result=await Agent(provider,engine,registry(workspace,store,meta['packet_paths']),provider.settings,directory,SelectorContract(workspace)).run(task)
                try:artifact=load(workspace.path('answer.json'));correct=artifact==expected
                except (OSError,ValueError):artifact=None;correct=False
                recalls=recall_metrics(result,store);result.update(recalls)
                activation=Counter(a['action'] for decision in result['decisions'] for a in decision['actions'])
                state_contamination=result['status']=='completed' and (not result['completion'] or not result['completion']['complete'] or not any(o['name']=='write' and o['ok'] for o in result['operations']))
                row=dict(task=index,strategy=strategy,artifact_correct=correct,normal_completion=result['status']=='completed',status=result['status'],latency=result['latency'],peak_context=max((t['context_tokens'] for t in result['trace']),default=0),peak_wire_input=max((e.get('local_input_estimate',0) for e in result['usage']),default=0),tool_calls=len(result['operations']),successful_tool_calls=sum(o['ok'] for o in result['operations']),component_activation=dict(activation),state_contamination=state_contamination,**{k:v for k,v in recalls.items() if k not in ('recall_details','evidence_retrieval_events')},**usage_metrics(result['usage']))
                save(directory/'trace_extended.json',result);save(directory/'verifier.json',dict(expected=expected,artifact=artifact,correct=correct))
                agent_rows.append(row);save(root/'agent_results.json',agent_rows)
                print(json.dumps(dict(task=index,strategy=strategy,correct=correct,status=result['status'],credits=row['reported_credits'])),flush=True)
            finally:store.close()
            if result['status']=='BudgetExceeded':reason='budget_exceeded';break
        if reason=='running':reason='completed_minimum_batch' if len(agent_rows)==9 else 'stopped_before_full_batch'
    finally:
        save(root/'outcome.json',dict(reason=reason,representation_rows=len(rows),agent_rows=len(agent_rows),global_usage=usage_metrics(provider.events),embedding_calls=sum(e['kind']=='embedding' for e in provider.events),summary_calls=sum(e['kind']=='summary' for e in provider.events)))
        for client in [provider.client,provider.embedding_client]:
            if client:await client.close()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['prepare','run']);parser.add_argument('--output',type=Path,default=ROOT/'runs/v3_online/validation_20261130');args=parser.parse_args()
    if args.mode=='prepare':offline_audit(args.output)
    else:asyncio.run(run(args.output))


if __name__=='__main__':main()
