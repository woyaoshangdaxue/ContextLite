import json
import time
from collections import Counter
from pathlib import Path
from .config import Settings
from .provider import Provider
from .store import Store
from .tools import Workspace,builtins
from .engine import ContextEngine,STRATEGIES,build_engine
from .runtime import Agent
from .completion import ArtifactContract

def fixture(root,index,pressure='medium'):
    """Public deterministic task generator; split controls disjoint data seeds."""
    w=Workspace(root)
    scale={'short':4,'medium':12,'long':30}[pressure]
    expected={}
    for i in range(scale):
        value=(index+3)*(i+7)
        w.write(f'records/part_{i:02}.txt',f'Batch {i}. Approved value: {value}.\n'+''.join(f'Audit event {j}: record {i}, stage {j%5}, disposition reviewed.\n' for j in range(20)))
        expected[str(i)]=value
    w.write('data.csv','region,amount\n'+''.join(f'{"east" if i%2 else "west"},{i+index}\n' for i in range(30)))
    w.write('src/config.py',f'FACTOR = {index+2}\n')
    w.write('src/service.py','from config import FACTOR\ndef score(x):\n    return x * FACTOR\n')
    categories=['files','csv','code','document','reuse']
    category=categories[index%5]
    if category=='csv':
        expected={'east_sum':sum(i+index for i in range(30) if i%2),'west_sum':sum(i+index for i in range(30) if not i%2)}
        request='Read every records file to audit batches, then compute east and west amount sums in data.csv.'
    elif category=='code':
        expected={'score_7':7*(index+2),'factor':index+2}
        request='Audit every records file, inspect src files and calculate score(7) and FACTOR.'
    elif category=='document':
        expected={'first':expected['0'],'last':expected[str(scale-1)]}
        request='Read every records file and extract Approved value of first and last batch.'
    elif category=='reuse':
        expected={'first':expected['0'],'difference':expected[str(scale-1)]-expected['0']}
        request='Read batches in order, preserve first approved value, audit all batches, then subtract first from last.'
    else:
        request='Read every records file and collect the approved values as a JSON object with batch number string keys.'
    task=request+' Write ONLY the requested JSON object to answer.json. Required JSON keys: '+json.dumps(list(expected))+'. Do not include audit text in answer.json. After writing and verifying the output, return a final answer immediately; do not repeat completed operations.'
    return task,expected,category

def metrics(result,settings):
    events=result['usage']
    llm=[e for e in events if e['kind']!='embedding']
    emb=[e for e in events if e['kind']=='embedding']
    inp=sum(e['input'] for e in llm); out=sum(e['output'] for e in llm); et=sum(e['input'] for e in emb)
    prices=[settings.input_price,settings.output_price,settings.embedding_price]
    cost=None if any(p is None for p in prices) else (inp*prices[0]+out*prices[1]+et*prices[2])/1e6
    # Unsupported native tools are rejected before model execution. Other missing
    # charges remain unknown, including historical traces; never fill them with 0.
    billable=[e for e in llm if e['status']!='unsupported_native_tools' and ('credits_source' in e or e['status']=='ok' or e.get('credits') is not None)]
    unknown_http=sum(e['status']=='error' and 'credits_source' not in e for e in llm)
    known=[e['credits'] for e in billable if e.get('credits') is not None]
    credits=sum(known) if billable and len(known)==len(billable) else None
    activations=dict(Counter(a['action'] for d in result.get('decisions',[]) for a in d['actions']))
    validated_summaries=sum(e.get('summary_valid') is True for e in llm)+sum(a['action']=='summary' and a.get('reason')=='validated_extracts' for d in result.get('decisions',[]) for a in d['actions'])
    exact_recalls=sum(o['name']=='recall' and bool(o.get('arguments',{}).get('ref')) and o.get('ok',False) for o in result.get('operations',[]))
    true_tokens=sum(e['input']+e['output'] for e in llm if e['source']=='api')
    estimated_tokens=sum(e['input']+e['output'] for e in llm if e['source']!='api')
    return dict(llm_api_calls=len(llm),embedding_api_calls=len(emb),embedding_http_failures_unreported=sum(e["status"]=="error" and e["source"]!="api" for e in emb),validated_summaries=validated_summaries,exact_recall_tools=exact_recalls,embedding_api_tokens=sum(e["input"] for e in emb if e["source"]=="api"),embedding_estimated_tokens=sum(e["input"] for e in emb if e["source"]!="api"),component_activations=activations,compression_activated=any(activations.get(k,0)>0 for k in ['prune','dedup','offload','summary']),api_llm_tokens=true_tokens,estimated_llm_tokens=estimated_tokens,summary_api_calls=sum(e['kind']=='summary' for e in llm),credits_total=credits,credits_reported_subtotal=sum(known) if known else None,credits_reported_calls=len(known),credits_expected_calls=len(billable),credits_http_failures_unreported=unknown_http,input_tokens=inp,output_tokens=out,total_llm_tokens=inp+out,embedding_tokens=et,api_calls=len(events),peak_context=max([t['context_tokens'] for t in result['trace']] or [0]),latency=result['latency'],estimated_cost=cost,usage_sources=sorted(set(e['source'] for e in events)))

def credits_comparison(rows):
    """Compare matched successful, normally completed runs with complete charges."""
    comparison=[]
    for strategy in STRATEGIES[1:]:
        pairs=[]
        for row in rows:
            if row['strategy']!=strategy or not row['success'] or row['status']!='completed' or row.get('credits_total') is None:
                continue
            full=next((r for r in rows if r['strategy']=='full' and all(r.get(k)==row.get(k) for k in ('task','split','pressure')) and r['success'] and r['status']=='completed' and r.get('credits_total') is not None),None)
            if full is not None: pairs.append((full,row))
        baseline=sum(a['credits_total'] for a,b in pairs)
        current=sum(b['credits_total'] for a,b in pairs)
        reduction=100*(baseline-current)/baseline if baseline>0 else None
        comparison.append(dict(strategy=strategy,matched_tasks=len(pairs),credits_reduction_percent=reduction))
    return comparison

def credits_report(rows):
    lines=['','## Credits 降低百分比','','以 Full Context 为基线，按同任务成功配对汇总后计算 `(Full − 策略) / Full × 100%`；负值表示开销增加。仅使用正常结束且 Credits 记录完整的运行。','', '|策略|有效配对数|Credits 降低率|','|---|---:|---:|']
    for r in credits_comparison(rows):
        value='不可计算' if r['credits_reduction_percent'] is None else f"{r['credits_reduction_percent']:.2f}%"
        lines.append(f"|{r['strategy']}|{r['matched_tasks']}|{value}|")
    lines+=['','Credits 来自每次 LLM 响应的 qoder_credits，包含摘要及已返回响应但本地解析失败的调用。Embedding 单独统计。历史响应未保存 Credits 时不补零、不反推。HTTP失败未取得模型响应的请求另计 credits_http_failures_unreported，不填造扣费；本指标仅比较已报告的调用消耗，不代表账户全部扣费。取得模型响应但缺失 Credits 时不可比较。Credits 百分比不等于 Token 降低率或含 Embedding 的总费用降低率。']
    return lines

async def run_suite(output,tasks=10,real=False,pressure='medium',settings=None,strategies=None,split='dev',provider=None,task_indices=None,resume=False,retry_rate_limits=False):
    settings=settings or Settings()
    output=Path(output); output.mkdir(parents=True,exist_ok=True)
    rows=[]
    prior_usage={}
    prior_latency={}
    # One global provider makes call/token caps apply to the ENTIRE experiment.
    provider=provider or Provider(settings,mock=not real)
    if resume and (output/'results.json').exists():
        previous=json.loads((output/'results.json').read_text(encoding='utf-8'))
        for key in ('window','output','trigger','max_steps','offload_tokens','top_k','disabled'):
            if previous['settings'].get(key)!=settings.model_dump(mode='json').get(key):
                raise ValueError(f'Resume changes experimental setting: {key}')
        rows=previous['rows']
        for row in rows:
            trace_path=output/f"{row['split']}_{row['task']:02}_{row['strategy']}"/'trace.json'
            provider.events.extend(json.loads(trace_path.read_text(encoding='utf-8'))['usage'])
        # Preserve charged failed work, but permit re-running the last budget stop.
        if rows and rows[-1]['status']=='BudgetExceeded':
            stopped=rows.pop()
            old=output/f"{stopped['split']}_{stopped['task']:02}_{stopped['strategy']}"/'trace.json'
            prior_usage[(stopped['task'],stopped['strategy'])]=json.loads(old.read_text(encoding='utf-8'))['usage']
            prior_latency[(stopped['task'],stopped['strategy'])]=sum((lambda d:d.get('attempt_latency',d['latency']))(json.loads(p.read_text(encoding='utf-8'))) for p in old.parent.glob('*trace*.json'))
            archive=old.with_name('budget-stop-trace.json')
            if archive.exists(): archive=old.with_name(f'budget-stop-trace-{time.time_ns()}.json')
            old.rename(archive)
        provider.text_tools=any(e['status']=='unsupported_native_tools' for e in provider.events)
        if retry_rate_limits:
            remaining=[]
            for row in rows:
                if row['status']!='error:RateLimitError': remaining.append(row); continue
                old=output/f"{row['split']}_{row['task']:02}_{row['strategy']}"/'trace.json'
                usage=json.loads(old.read_text(encoding='utf-8'))['usage']
                prior_usage[(row['task'],row['strategy'])]=usage
                prior_latency[(row['task'],row['strategy'])]=sum((lambda d:d.get('attempt_latency',d['latency']))(json.loads(p.read_text(encoding='utf-8'))) for p in old.parent.glob('*trace*.json'))
                archive=old.with_name('rate-limit-trace.json')
                if archive.exists(): archive=old.with_name(f'rate-limit-trace-{time.time_ns()}.json')
                old.rename(archive)
            rows=remaining
    for index in (task_indices if task_indices is not None else range(tasks)):
        for strategy in strategies or STRATEGIES:
            if any(r['task']==index and r['strategy']==strategy and r['split']==split for r in rows): continue
            run=output/f'{split}_{index:02}_{strategy}'; run.mkdir(parents=True,exist_ok=True)
            task,expected,category=fixture(run/'workspace',index+(100 if split=='eval' else 0),pressure)
            w=Workspace(run/'workspace')
            if (index,strategy) in prior_usage:
                w.path('answer.json').unlink(missing_ok=True)
            store=Store(run/'memory.sqlite',provider)
            engine=build_engine(settings,provider,store,strategy)
            agent=Agent(provider,engine,builtins(w,store),settings,run,completion=ArtifactContract.from_task(w,task))
            begin=len(provider.events)
            result=await agent.run(task)
            result['attempt_latency']=result['latency']
            result['latency']+=prior_latency.get((index,strategy),0)
            result['usage']=prior_usage.get((index,strategy),[])+provider.events[begin:]
            (run/'trace.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            success=False; retention=0
            try:
                actual=json.loads(w.path('answer.json').read_text())
                success=actual==expected
                retention=sum(actual.get(k)==v for k,v in expected.items())/len(expected)
            except (OSError,ValueError,AttributeError): pass
            row=dict(task=index,split=split,category=category,strategy=strategy,pressure=pressure,success=success,key_information_retention=retention,status=result['status'],**metrics(result,settings))
            rows.append(row)
            (output/'results.json').write_text(json.dumps(dict(mode='real' if real else 'mock',settings=settings.model_dump(mode='json'),rows=rows),ensure_ascii=False,indent=2),encoding='utf-8')
            store.close()
            if result['status']=='BudgetExceeded': break
        if rows[-1]['status']=='BudgetExceeded': break
    report(output,rows,real)
    return rows

def report(output,rows,real):
    lines=['# 实际运行报告','',f'模式：{"真实 API" if real else "Mock 管线测试（不能用于性能结论）"}。','', '|策略|任务数|成功率|累计LLM Token|成功任务Token均值|Embedding Token|调用数|','|---|---:|---:|---:|---:|---:|---:|']
    for strategy in STRATEGIES:
        subset=[r for r in rows if r['strategy']==strategy]
        if not subset: continue
        successes=[r for r in subset if r['success']]
        avg=sum(r['total_llm_tokens'] for r in successes)/len(successes) if successes else None
        lines.append(f"|{strategy}|{len(subset)}|{sum(r['success'] for r in subset)/len(subset):.1%}|{sum(r['total_llm_tokens'] for r in subset)}|{avg}|{sum(r['embedding_tokens'] for r in subset)}|{sum(r['api_calls'] for r in subset)}|")
    lines+=['','失败案例见 results.json 与逐任务 trace.json。Key Information Retention 是最终产物字段正确率代理指标，不等价于逐轮记忆保留率。', '价格未提供时成本为 null；所有本地 token 估算使用 cl100k_base，不代表供应商 tokenizer。']
    lines+=credits_report(rows)
    (Path(output)/'REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
