"""Independent V3 coverage fixtures and public environment contracts.

No model client, compression policy, or evaluation answers in the workspace.
"""
import csv
import hashlib
import io
import json
import random
from dataclasses import dataclass
from pathlib import Path
from contextlite.tools import Workspace,builtins,ToolExecutionError
from contextlite.completion import ArtifactContract


def js(value):return json.dumps(value,ensure_ascii=False,indent=2)
def csv_text(rows):
    out=io.StringIO(newline='');writer=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n');writer.writeheader();writer.writerows(rows);return out.getvalue()
def table(text):return list(csv.DictReader(io.StringIO(text,newline='')))
def events(text):return [dict(part.split('=',1) for part in line.split()) for line in text.splitlines() if line]
def digest(text):return hashlib.sha256(text.encode()).hexdigest()


@dataclass
class Case:
    id:str
    kind:str
    scenario:str
    files:dict
    sources:list
    rule:str
    output_keys:list
    history_source:str|None=None

    @property
    def task(self):
        return ('Analyze the listed upstream extracts using the exact public rules. Sources are immutable. '
                'Read brief.json first. Read every listed source before query.json is released; its selection is unavailable earlier. '
                'Use the original evidence, never infer values from identifiers. Write answer.json and verify its public schema. '
                'Only answer.json may be written. Every read returns an archive_ref; recall can restore an actual observed source by that ref. '
                +self.rule+' Required JSON keys: '+json.dumps(self.output_keys)+'.')

    @property
    def brief(self):return dict(task_id=self.id,sources=self.sources,query='query.json',rules=self.rule,output_keys=self.output_keys,history_source=self.history_source)


def build_cases():
    result=[]
    for i in range(3):result.append(json_case(i));result.append(csv_case(i));result.append(log_case(i));result.append(history_case(i))
    return result


def json_case(i):
    rng=random.Random(983741+1009*i);files={}
    if i==0:
        skus=[f'item_{rng.getrandbits(32):08x}' for _ in range(6)];warehouses=['north','east','west']
        files['catalog.json']=js([dict(sku=s,units_per_pack=rng.randint(2,8)) for s in skus])
        files['stock.json']=js([dict(warehouse=w,sku=s,packs=rng.randint(8,30)) for w in warehouses for s in skus])
        files['movements.json']=js([dict(warehouse=rng.choice(warehouses),sku=rng.choice(skus),direction=rng.choice(['in','out']),units=rng.randint(1,17)) for _ in range(30)])
        files['reservations.json']=js([dict(warehouse=rng.choice(warehouses),sku=rng.choice(skus),units=rng.randint(1,9),state=rng.choice(['active','cancelled'])) for _ in range(24)])
        query=dict(warehouses=warehouses)
        rule='Convert stock packs using catalog units_per_pack, add inbound and subtract outbound movement units, then subtract active reservations. Cancelled reservations have no effect. Return available_units per requested warehouse (all SKUs combined).'
        keys=['available_units'];scenario='inventory_reconciliation'
    elif i==1:
        users=[f'user_{rng.getrandbits(32):08x}' for _ in range(12)];resources=['ledger','deploy','support']
        files['principals.json']=js([dict(user=u,level=rng.randint(1,4)) for u in users])
        files['policies.json']=js([dict(resource=r,min_level=j+1) for j,r in enumerate(resources)])
        files['revocations.json']=js([dict(user=u,at=45+j*7) for j,u in enumerate(users[:4])])
        for part in range(2):files[f'requests_{part}.json']=js([dict(user=rng.choice(users),resource=rng.choice(resources),at=20+part*40+j) for j in range(24)])
        query=dict(resources=resources,cutoff=100)
        rule='For requests at or before query cutoff, allow only when principal level meets the resource minimum and no user revocation has occurred by the request time (at >= revocation time means revoked). Return allowed_by_resource for every requested resource and denied_count.'
        keys=['allowed_by_resource','denied_count'];scenario='temporal_access_audit'
    else:
        components=[f'component_{rng.getrandbits(32):08x}' for _ in range(15)]
        files['components.json']=js([dict(component=c,min_runtime=rng.randint(1,4),risk_weight=rng.randint(1,9)) for c in components])
        files['environment.json']=js(dict(runtime=3))
        for part in range(3):files[f'releases_{part}.json']=js([dict(component=c,at=10+part*30+j,status=rng.choice(['ready','blocked'])) for j,c in enumerate(components)])
        query=dict(cutoffs=[25,55,90])
        rule='For each announced cutoff and each component choose its latest release at or before that cutoff. It is deployable when that release status is ready and min_runtime <= environment runtime. Return snapshots keyed by cutoff string; each contains sorted deployable component IDs and the sum of their risk_weight as risk_total.'
        keys=['snapshots'];scenario='release_snapshot'
    sources=list(files);files['query.json']=js(query)
    return Case(f'json_{i+1:02}', 'json',scenario,files,sources,rule,keys)


def csv_case(i):
    rng=random.Random(287119+1093*i);files={}
    if i==0:
        invoices=[dict(invoice=f'inv_{rng.getrandbits(32):08x}',customer=f'customer_{j%4}',currency=['A','B','C'][j%3],state='paid' if j%5 else 'void') for j in range(18)]
        files['invoices.csv']=csv_text(invoices)
        files['lines.csv']=csv_text([dict(invoice=x['invoice'],qty=rng.randint(1,4),unit_cents=rng.randint(101,950)) for x in invoices for _ in range(2)])
        files['refunds.csv']=csv_text([dict(invoice=x['invoice'],cents=rng.randint(20,80),state='settled' if j%3 else 'pending') for j,x in enumerate(invoices)])
        files['rates.csv']=csv_text([dict(currency=c,base_units=m) for c,m in zip('ABC',[1,2,3])])
        query=dict(customers=[f'customer_{j}' for j in range(4)])
        rule='Use paid invoices only. Net original-currency cents = sum(qty * unit_cents) minus settled refunds; pending refunds do not count. Multiply by rates.base_units, an integer exact conversion. Return by_customer in base cents for every requested customer and net_base_cents total.'
        keys=['by_customer','net_base_cents'];scenario='invoice_refund_fx'
    elif i==1:
        routes=[dict(route=f'route_{j}',carrier=f'carrier_{j%3}',zone=f'zone_{j%2}') for j in range(6)]
        parcels=[dict(parcel=f'parcel_{rng.getrandbits(32):08x}',route=rng.choice(routes)['route'],kg=rng.randint(1,12),state='delivered' if j%4 else 'pending') for j in range(30)]
        files['parcels.csv']=csv_text(parcels);files['routes.csv']=csv_text(routes)
        files['tariffs.csv']=csv_text([dict(zone=f'zone_{j}',base_cents=101+j*70,per_kg_cents=17+j*8) for j in range(2)])
        files['returns.csv']=csv_text([dict(parcel=p['parcel'],restock_cents=rng.randint(30,80)) for p in parcels[1::5]])
        query=dict(carriers=[f'carrier_{j}' for j in range(3)])
        rule='For delivered parcels compute base_cents + kg * per_kg_cents via route zone. If a parcel appears in returns, replace its shipping charge with restock_cents. Ignore pending parcels even if returned. Return charge_by_carrier for requested carriers.'
        keys=['charge_by_carrier'];scenario='carrier_tariff_join'
    else:
        subjects=[dict(subject=f'subject_{rng.getrandbits(32):08x}',group=f'arm_{j%3}') for j in range(24)]
        files['subjects.csv']=csv_text(subjects)
        files['baseline.csv']=csv_text([dict(subject=s['subject'],score=rng.randint(30,75)) for s in subjects])
        files['followup.csv']=csv_text([dict(subject=s['subject'],score='NA' if j%7==0 else rng.randint(40,90)) for j,s in enumerate(subjects)])
        files['exclusions.csv']=csv_text([dict(subject=s['subject'],reason='withdrawn') for s in subjects[2::8]])
        query=dict(groups=[f'arm_{j}' for j in range(3)])
        rule='Join scores by subject, exclude listed exclusions and missing followup (NA). For each requested group return n and delta_sum = sum(followup - baseline), using integer scores. Do not calculate a floating mean.'
        keys=['by_group'];scenario='cohort_change_analysis'
    sources=list(files);files['query.json']=js(query)
    return Case(f'csv_{i+1:02}','csv',scenario,files,sources,rule,keys)


def log_case(i):
    rng=random.Random(619337+1151*i);files={};records=[]
    if i==0:
        files['slo.json']=js(dict(api=55,worker=80));services=['api','worker']
        for j in range(24):
            request=f'req_{rng.getrandbits(32):08x}';service=services[j%2];start=100+j*100
            records.append(dict(event=f'e{j}_s',request=request,service=service,attempt=1,kind='start',at=start))
            records.append(dict(event=f'e{j}_f',request=request,service=service,attempt=1,kind='ok' if j%4 else 'error',at=start+rng.randint(15,120)))
            if j%4==0:
                records.append(dict(event=f'e{j}_s2',request=request,service=service,attempt=2,kind='start',at=start+130))
                records.append(dict(event=f'e{j}_f2',request=request,service=service,attempt=2,kind='ok' if j%8 else 'error',at=start+130+rng.randint(20,100)))
        query=dict(services=services)
        rule='Deduplicate log events by event ID. For each request use its highest attempt and match start and terminal (ok/error) on request+attempt. Return slow_successes (ok duration strictly greater than service SLO), failed_requests (terminal error), and successful_duration_sum per requested service.'
        keys=['slow_successes','failed_requests','successful_duration_sum'];scenario='request_retry_slo'
    elif i==1:
        users=[f'actor_{rng.getrandbits(32):08x}' for _ in range(6)]
        files['access_policy.json']=js([dict(user=u,zone=['internal','edge'][j%2],expires_at=1500+j*200) for j,u in enumerate(users)])
        for j in range(48):records.append(dict(event=f'auth_{rng.getrandbits(32):08x}',user=rng.choice(users),zone=rng.choice(['internal','edge']),result=rng.choice(['accepted','rejected']),at=100+j*60))
        query=dict(users=users,start=100,end=3000)
        rule='Deduplicate by event ID. Within the inclusive query time window, count accepted events as alerts if their zone differs from the user policy or at >= expires_at. Rejected events never count. Return alerts_by_user for every requested user.'
        keys=['alerts_by_user'];scenario='accepted_access_violation'
    else:
        runs=[f'run_{rng.getrandbits(32):08x}' for _ in range(8)];files['manifest.json']=js(dict(partitions=['p0','p1','p2']))
        for j,run in enumerate(runs):
            for attempt in [1,2]:
                for part in range(3 if (j+attempt)%4 else 2):records.append(dict(event=f'{run}_{attempt}_{part}',run=run,attempt=attempt,kind='write',partition=f'p{part}',rows=rng.randint(30,120)))
                records.append(dict(event=f'{run}_{attempt}_end',run=run,attempt=attempt,kind='commit' if (j+attempt)%3 else 'abort',partition='none',rows=0))
        query=dict(runs=runs)
        rule='Deduplicate by event ID. For each run select the highest attempt that has commit, no abort, and writes for every manifest partition. Sum rows across its partition writes. Return sorted committed_runs, rows_total, and sorted incomplete_runs. A later failed attempt does not erase an earlier valid commit.'
        keys=['committed_runs','rows_total','incomplete_runs'];scenario='etl_commit_reconciliation'
    # Retransmissions are meaningful duplicate observations, not filler padding.
    records.extend([dict(records[j]) for j in [1,5,9]]);rng.shuffle(records)
    parts=[records[j::3] for j in range(3)]
    for j,part in enumerate(parts):files[f'events_{j}.log']=''.join(' '.join(f'{k}={v}' for k,v in e.items())+'\n' for e in part)
    sources=list(files);files['query.json']=js(query)
    return Case(f'logs_{i+1:02}','logs',scenario,files,sources,rule,keys)


def history_case(i):
    rng=random.Random(815573+1237*i);ids=[f'entity_{rng.getrandbits(40):010x}' for _ in range(24)]
    original={k:(dict(gain=rng.randint(2,5),offset=rng.randint(-9,9),service=f'service_{j%3}') if i==2 else dict(value=rng.randint(20,90),service=f'service_{j%3}')) for j,k in enumerate(ids)}
    files={'original.json':js(dict(entries=original))}
    current=[dict(entity=k,reading=rng.randint(90,140),**(dict(quantity=rng.randint(1,4)) if i==1 else {})) for k in ids]
    for part in range(3):files[f'current_{part}.json']=js(current[part::3])
    policy={f'service_{j}':dict(team=f'team_{rng.getrandbits(24):06x}',fee_cents=11+j*13) for j in range(3)};files['policy.json']=js(policy)
    chosen=rng.sample(ids,4);files['query.json']=js(dict(requested=chosen,pointers=['/entries/'+k for k in chosen]))
    scenarios=['incident_handover','expired_supplier_quote','calibration_snapshot']
    rules=[
        'For each requested entity return reading - original.value as delta and current service policy team. The original observation is a one-time incident handover snapshot.',
        'For each requested entity return original.value * quantity + service policy fee_cents as total_cents. The current reading is a replacement market price and must not replace the expired supplier quote.',
        'For each requested entity return original.gain * reading + original.offset as calibrated and service policy team. Use the original calibration snapshot, not a formula guessed from IDs.'
    ]
    rule=rules[i]+' After query release, actually call recall(ref=the original archive_ref,pointer=each announced pointer,limit=10000) to produce provenance-backed historical evidence. Return results keyed by entity plus snapshot_hash from the actual Recall response. This is an explicit snapshot audit requirement for all strategies; retaining old bytes alone does not satisfy the audit.'
    return Case(f'history_{i+1:02}','history',scenarios[i],files,[p for p in files if p!='query.json'],rule,['results','snapshot_hash'],'original.json')


def solve(case,observed,snapshot_hash=None):
    """Reference evaluator consumes only source observations, never expected.json."""
    read=lambda p:json.loads(observed[p]);q=read('query.json')
    if case.id=='json_01':
        unit={r['sku']:r['units_per_pack'] for r in read('catalog.json')};out={w:0 for w in q['warehouses']}
        for r in read('stock.json'):out[r['warehouse']]+=r['packs']*unit[r['sku']]
        for r in read('movements.json'):out[r['warehouse']]+=r['units']*(1 if r['direction']=='in' else -1)
        for r in read('reservations.json'):
            if r['state']=='active':out[r['warehouse']]-=r['units']
        return dict(available_units=out)
    if case.id=='json_02':
        levels={r['user']:r['level'] for r in read('principals.json')};policy={r['resource']:r['min_level'] for r in read('policies.json')};revoked={r['user']:r['at'] for r in read('revocations.json')};allowed={r:0 for r in q['resources']};denied=0
        for r in read('requests_0.json')+read('requests_1.json'):
            if r['at']>q['cutoff']:continue
            if levels[r['user']]>=policy[r['resource']] and r['at']<revoked.get(r['user'],10**9):allowed[r['resource']]+=1
            else:denied+=1
        return dict(allowed_by_resource=allowed,denied_count=denied)
    if case.id=='json_03':
        snapshots={}
        for cutoff in q['cutoffs']:
            latest={}
            for p in case.sources:
                if p.startswith('releases_'):
                    for r in read(p):
                        if r['at']<=cutoff and r['at']>latest.get(r['component'],dict(at=-1))['at']:latest[r['component']]=r
            selected=[r for r in read('components.json') if r['min_runtime']<=read('environment.json')['runtime'] and latest[r['component']]['status']=='ready']
            snapshots[str(cutoff)]=dict(deployable=sorted(r['component'] for r in selected),risk_total=sum(r['risk_weight'] for r in selected))
        return dict(snapshots=snapshots)
    if case.id=='csv_01':
        invoices={r['invoice']:r for r in table(observed['invoices.csv'])};rates={r['currency']:int(r['base_units']) for r in table(observed['rates.csv'])};totals={k:0 for k in invoices};out={k:0 for k in q['customers']}
        for r in table(observed['lines.csv']):totals[r['invoice']]+=int(r['qty'])*int(r['unit_cents'])
        for r in table(observed['refunds.csv']):
            if r['state']=='settled':totals[r['invoice']]-=int(r['cents'])
        for k,r in invoices.items():
            if r['state']=='paid':out[r['customer']]+=totals[k]*rates[r['currency']]
        return dict(by_customer=out,net_base_cents=sum(out.values()))
    if case.id=='csv_02':
        routes={r['route']:r for r in table(observed['routes.csv'])};tariffs={r['zone']:r for r in table(observed['tariffs.csv'])};returns={r['parcel']:int(r['restock_cents']) for r in table(observed['returns.csv'])};out={k:0 for k in q['carriers']}
        for r in table(observed['parcels.csv']):
            if r['state']!='delivered':continue
            route=routes[r['route']];tariff=tariffs[route['zone']];out[route['carrier']]+=returns.get(r['parcel'],int(tariff['base_cents'])+int(r['kg'])*int(tariff['per_kg_cents']))
        return dict(charge_by_carrier=out)
    if case.id=='csv_03':
        baseline={r['subject']:int(r['score']) for r in table(observed['baseline.csv'])};follow={r['subject']:r['score'] for r in table(observed['followup.csv'])};exclude={r['subject'] for r in table(observed['exclusions.csv'])};out={g:dict(n=0,delta_sum=0) for g in q['groups']}
        for r in table(observed['subjects.csv']):
            k=r['subject']
            if k not in exclude and follow[k]!='NA':out[r['group']]['n']+=1;out[r['group']]['delta_sum']+=int(follow[k])-baseline[k]
        return dict(by_group=out)
    if case.kind=='logs':
        unique={r['event']:r for p in case.sources if p.endswith('.log') for r in events(observed[p])};rows=list(unique.values())
        if case.id=='logs_01':
            slo=read('slo.json');out={s:0 for s in q['services']};failed=0;slow=0
            for request in {r['request'] for r in rows}:
                attempt=max(int(r['attempt']) for r in rows if r['request']==request);group=[r for r in rows if r['request']==request and int(r['attempt'])==attempt];start=next(r for r in group if r['kind']=='start');end=next(r for r in group if r['kind']!='start')
                if end['kind']=='error':failed+=1
                else:
                    duration=int(end['at'])-int(start['at']);out[end['service']]+=duration;slow+=duration>slo[end['service']]
            return dict(slow_successes=slow,failed_requests=failed,successful_duration_sum=out)
        if case.id=='logs_02':
            policy={r['user']:r for r in read('access_policy.json')};out={u:0 for u in q['users']}
            for r in rows:
                p=policy[r['user']]
                if q['start']<=int(r['at'])<=q['end'] and r['result']=='accepted' and (r['zone']!=p['zone'] or int(r['at'])>=p['expires_at']):out[r['user']]+=1
            return dict(alerts_by_user=out)
        parts=set(read('manifest.json')['partitions']);committed=[];total=0
        for run in q['runs']:
            for attempt in sorted({int(r['attempt']) for r in rows if r['run']==run},reverse=True):
                group=[r for r in rows if r['run']==run and int(r['attempt'])==attempt];writes=[r for r in group if r['kind']=='write'];kinds={r['kind'] for r in group}
                if 'commit' in kinds and 'abort' not in kinds and {r['partition'] for r in writes}==parts:
                    committed.append(run);total+=sum(int(r['rows']) for r in writes);break
        return dict(committed_runs=sorted(committed),rows_total=total,incomplete_runs=sorted(set(q['runs'])-set(committed)))
    original=read('original.json')['entries'];current={r['entity']:r for p in case.sources if p.startswith('current_') for r in read(p)};policy=read('policy.json');out={}
    for entity in q['requested']:
        o=original[entity];c=current[entity];p=policy[o['service']]
        if case.id=='history_01':out[entity]=dict(delta=c['reading']-o['value'],team=p['team'])
        elif case.id=='history_02':out[entity]=dict(total_cents=o['value']*c['quantity']+p['fee_cents'])
        else:out[entity]=dict(calibrated=o['gain']*c['reading']+o['offset'],team=p['team'])
    return dict(results=out,snapshot_hash=snapshot_hash or digest(observed['original.json']))


def materialize(case,path):
    workspace=Workspace(path)
    for name,text in case.files.items():workspace.write(name,text)
    workspace.write('brief.json',js(case.brief))
    return workspace


class Environment:
    """Uniform source observation service; no strategy or ground-truth access."""
    def __init__(self,case,workspace,store):
        self.case,self.workspace,self.store=case,workspace,store;self.seen=set();self.refs={};self.query_seen=False;self.restored_pointers=set();self.restore_records=[]
        self.registry=builtins(workspace,store);read=self.registry.entries['read'];old_recall=self.registry.entries['recall']
        def allowed(path):
            name=workspace.path(path).relative_to(workspace.root).as_posix()
            if name=='query.json' and not set(case.sources)<=self.seen:raise ToolExecutionError('upstream_not_observed','Observe all brief.json source extracts before query release.')
            if name==case.history_source and name in self.seen:raise ToolExecutionError('snapshot_expired','Original live observation expired; restore its archive_ref via recall.')
            return name
        def read_source(path,offset=0,limit=10000):
            name=allowed(path);result=workspace.read(name,offset,limit)
            full=offset==0 and len(result['text'])==result['total_chars']
            if full:
                ref=store.archive_evidence(result['text'],f'observation://{case.id}/{name}',f'env_{name}')
                self.refs[name]=ref;self.seen.add(name);result['archive_ref']=ref
                if name==case.history_source:result['reacquirable']=False
                if name=='query.json':self.query_seen=True;result['is_query']=True
            return result
        async def recall(**kwargs):
            if case.history_source and not self.query_seen:raise ToolExecutionError('query_required','Restore historical snapshot fragments after public query release.')
            result=await old_recall[3](**kwargs);rows=result if isinstance(result,list) else [result]
            for row in rows:
                if not isinstance(row,dict) or not row.get('text'):continue
                if row.get('fragment_hash')!=digest(row['text']):raise ValueError('Invalid restored fragment hash')
                if case.history_source and row.get('hash')==digest(case.files[case.history_source]) and row.get('pointer'):
                    self.restored_pointers.add(row['pointer'])
                self.restore_records.append(dict(ref=row.get('ref'),pointer=row.get('pointer'),source_offset=row.get('source_offset'),length=len(row['text']),hash=row.get('hash'),fragment_hash=row.get('fragment_hash')))
            return result
        self.registry.entries['read']=(*read[:3],read_source);self.registry.entries['recall']=(*old_recall[:3],recall)
        grep=self.registry.entries['grep']
        def safe_grep(pattern,glob='**/*'):
            names=[name for name in workspace.glob(glob) if name!='query.json' and name!=case.history_source]
            return [hit for name in names for hit in workspace.grep(pattern,name)]
        self.registry.entries['grep']=(*grep[:3],safe_grep)
        analysis=self.registry.entries['csv_analysis']
        def csv_analysis(**kwargs):
            allowed(kwargs['path']);return workspace.csv_analysis(**kwargs)
        self.registry.entries['csv_analysis']=(*analysis[:3],csv_analysis)
        write=self.registry.entries['write']
        def write_answer(path,content):
            if workspace.path(path)!=workspace.path('answer.json'):raise ValueError('Sources are immutable')
            return workspace.write(path,content)
        self.registry.entries['write']=(*write[:3],write_answer)
        skill=self.registry.entries['load_skill']
        def no_skills(name):raise ValueError('No task skills installed')
        self.registry.entries['load_skill']=(*skill[:3],no_skills)


class Contract(ArtifactContract):
    """Execution provenance and public shape only, never numeric answers."""
    def __init__(self,environment):
        self.environment=environment;super().__init__(environment.workspace,'answer.json',environment.case.output_keys)
    def check(self,operations):
        env=self.environment
        if not env.query_seen:return dict(complete=False,reason='late_query_not_observed')
        if env.case.history_source:
            pointers=set(json.loads(env.case.files['query.json'])['pointers'])
            if not pointers<=env.restored_pointers:return dict(complete=False,reason='historical_snapshot_audit_pending')
        return super().check(operations)
