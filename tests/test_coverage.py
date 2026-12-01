import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from openai.types.chat import ChatCompletion
from benchmarks.coverage_tasks import Case,build_cases,materialize,Environment,Contract,solve,js
from contextlite.config import Settings
from contextlite.provider import Provider
from contextlite.store import Store
from contextlite.tools import ToolExecutionError
from scripts.coverage_offline import NoAPI,text_request,dependency_witness


def test_dataset_is_reproducible_and_has_four_distinct_families():
    cases=build_cases();again=build_cases()
    assert len(cases)==12 and len({c.scenario for c in cases})==12
    assert {kind:sum(c.kind==kind for c in cases) for kind in ['json','csv','logs','history']}==dict(json=3,csv=3,logs=3,history=3)
    assert all(a.files==b.files for a,b in zip(cases,again))
    assert all(len(t)<10000 for c in cases for t in c.files.values())
    assert all(set(solve(c,c.files))==set(c.output_keys) for c in cases)


@pytest.mark.parametrize('case',build_cases(),ids=lambda c:c.id)
def test_counterfactual_changes_actual_result_without_changing_fixture(case):
    before=copy.deepcopy(case.files);witness=dependency_witness(case)
    assert witness['changed_answer'] and case.files==before


def test_inventory_evaluator_hand_calculated():
    c=next(c for c in build_cases() if c.id=='json_01')
    data={'catalog.json':js([dict(sku='a',units_per_pack=2)]),'stock.json':js([dict(warehouse='x',sku='a',packs=3)]),'movements.json':js([dict(warehouse='x',sku='a',direction='in',units=4),dict(warehouse='x',sku='a',direction='out',units=1)]),'reservations.json':js([dict(warehouse='x',sku='a',units=2,state='active'),dict(warehouse='x',sku='a',units=99,state='cancelled')]),'query.json':js(dict(warehouses=['x']))}
    assert solve(c,data)==dict(available_units=dict(x=7))


def test_csv_evaluator_hand_calculated():
    c=next(c for c in build_cases() if c.id=='csv_01')
    data={'invoices.csv':'invoice,customer,currency,state\ni,c,A,paid\n','lines.csv':'invoice,qty,unit_cents\ni,2,100\n','refunds.csv':'invoice,cents,state\ni,20,settled\ni,999,pending\n','rates.csv':'currency,base_units\nA,3\n','query.json':js(dict(customers=['c']))}
    assert solve(c,data)==dict(by_customer=dict(c=540),net_base_cents=540)


def test_log_evaluator_dedup_and_retry_hand_calculated():
    c=next(c for c in build_cases() if c.id=='logs_01')
    line='event=b request=r service=api attempt=2 kind=ok at=200\n'
    data={'slo.json':js(dict(api=55)),'events_0.log':'event=a request=r service=api attempt=2 kind=start at=100\n'+line+line,'events_1.log':'event=c request=r service=api attempt=1 kind=error at=80\n','events_2.log':'event=d request=r service=api attempt=1 kind=start at=30\n','query.json':js(dict(services=['api']))}
    assert solve(c,data)==dict(slow_successes=1,failed_requests=0,successful_duration_sum=dict(api=100))


async def test_actual_recall_provenance_and_no_ground_truth_in_workspace(tmp_path):
    case=next(c for c in build_cases() if c.id=='history_01');workspace=materialize(case,tmp_path/'workspace');store=Store(tmp_path/'s.sqlite',NoAPI());env=Environment(case,workspace,store);contract=Contract(env)
    assert not any('reference' in p or 'expected' in p for p in workspace.glob())
    with pytest.raises(ToolExecutionError):await env.registry.call('read',dict(path='query.json'))
    for path in ['brief.json']+case.sources:await env.registry.call('read',dict(path=path,limit=10000))
    with pytest.raises(ToolExecutionError):await env.registry.call('read',dict(path='original.json'))
    with pytest.raises(ToolExecutionError):await env.registry.call('recall',dict(ref=env.refs['original.json'],pointer='/entries'))
    assert await env.registry.call('grep',dict(pattern='entity_',glob='original.json'))==[]
    query=(await env.registry.call('read',dict(path='query.json')))['text']
    answer=solve(case,case.files);await env.registry.call('write',dict(path='answer.json',content=json.dumps(answer)))
    writes=[dict(name='write',ok=True,arguments=dict(path='answer.json',content=json.dumps(answer)))]
    assert contract.check(writes)['complete'] is False
    for pointer in json.loads(query)['pointers']:
        row=await env.registry.call('recall',dict(ref=env.refs['original.json'],pointer=pointer,limit=10000))
        assert row['text'] and hashlib.sha256(row['text'].encode()).hexdigest()==row['fragment_hash']
        assert json.loads(row['text'])==json.loads(case.files['original.json'])['entries'][pointer.split('/')[-1]]
    assert contract.check(writes)['complete'] and len(env.restore_records)==4
    assert set(env.registry.entries)=={'read','write','glob','grep','csv_analysis','recall','load_skill'}
    store.close()


async def test_offline_transport_estimate_matches_actual_provider_serialization():
    captured={};p=Provider(Settings());p.env={'OPENAI_MODEL':'test'};p.text_tools=True
    async def create(**kwargs):
        captured.update(kwargs)
        return ChatCompletion.model_validate(dict(id='x',created=0,object='chat.completion',model='test',choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant',content='{"answer":"ok"}'))]))
    p.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    view=[dict(role='system',content='rules'),dict(role='user',content='task'),dict(role='assistant',tool_calls=[dict(id='a',type='function',function=dict(name='read',arguments='{"path":"x"}'))]),dict(role='tool',tool_call_id='a',content='observation')];tools=[dict(type='function',function=dict(name='read',parameters={}))]
    await p.chat(view,tools)
    assert captured['messages']==text_request(view,tools)


def test_revocation_boundary_hand_calculated():
    c=next(c for c in build_cases() if c.id=='json_02')
    data={'principals.json':js([dict(user='u',level=2)]),'policies.json':js([dict(resource='r',min_level=2)]),'revocations.json':js([dict(user='u',at=10)]),'requests_0.json':js([dict(user='u',resource='r',at=9)]),'requests_1.json':js([dict(user='u',resource='r',at=10)]),'query.json':js(dict(resources=['r'],cutoff=10))}
    assert solve(c,data)==dict(allowed_by_resource=dict(r=1),denied_count=1)


def test_release_cutoffs_use_all_versions():
    c=next(c for c in build_cases() if c.id=='json_03')
    data={'components.json':js([dict(component='a',min_runtime=2,risk_weight=5)]),'environment.json':js(dict(runtime=3)),'query.json':js(dict(cutoffs=[15,25,35]))}
    for i,state in enumerate(['ready','blocked','ready']):data[f'releases_{i}.json']=js([dict(component='a',at=(i+1)*10,status=state)])
    assert solve(c,data)==dict(snapshots={'15':dict(deployable=['a'],risk_total=5),'25':dict(deployable=[],risk_total=0),'35':dict(deployable=['a'],risk_total=5)})


def test_accepted_auth_expiry_boundary():
    c=next(c for c in build_cases() if c.id=='logs_02')
    data={'access_policy.json':js([dict(user='u',zone='internal',expires_at=100)]),'query.json':js(dict(users=['u'],start=0,end=200)),'events_0.log':'event=1 user=u zone=internal result=accepted at=99\nevent=2 user=u zone=internal result=accepted at=100\n','events_1.log':'event=3 user=u zone=edge result=rejected at=150\n','events_2.log':'event=2 user=u zone=internal result=accepted at=100\n'}
    assert solve(c,data)==dict(alerts_by_user=dict(u=1))


def test_etl_keeps_earlier_complete_commit():
    c=next(c for c in build_cases() if c.id=='logs_03')
    data={'manifest.json':js(dict(partitions=['p0','p1'])),'query.json':js(dict(runs=['r','s'])),'events_0.log':'event=1 run=r attempt=1 kind=write partition=p0 rows=4\nevent=2 run=r attempt=1 kind=write partition=p1 rows=6\nevent=3 run=r attempt=1 kind=commit partition=none rows=0\n','events_1.log':'event=4 run=r attempt=2 kind=abort partition=none rows=0\n','events_2.log':'event=5 run=s attempt=1 kind=commit partition=none rows=0\n'}
    assert solve(c,data)==dict(committed_runs=['r'],rows_total=10,incomplete_runs=['s'])


def test_history_calibration_uses_original_parameters():
    c=next(c for c in build_cases() if c.id=='history_03')
    original=js(dict(entries={'a':dict(gain=2,offset=-3,service='s')}))
    data={'original.json':original,'current_0.json':js([dict(entity='a',reading=10)]),'current_1.json':'[]','current_2.json':'[]','policy.json':js(dict(s=dict(team='t'))),'query.json':js(dict(requested=['a']))}
    assert solve(c,data)==dict(results=dict(a=dict(calibrated=17,team='t')),snapshot_hash=hashlib.sha256(original.encode()).hexdigest())
