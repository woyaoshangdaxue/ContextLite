import json
from contextlite.benchmark import run_suite
from contextlite.config import Settings

async def test_global_budget_and_artifacts(tmp_path):
    rows=await run_suite(tmp_path,tasks=3,settings=Settings(max_calls=2),strategies=['full'])
    assert len(rows)==1
    assert rows[-1]['status']=='BudgetExceeded'
    assert sum(r['api_calls'] for r in rows)==2
    assert (tmp_path/'REPORT.md').exists()
    data=json.loads((tmp_path/'results.json').read_text())
    assert data['mode']=='mock'
    for i in range(1):
        trace=json.loads((tmp_path/f'dev_{i:02}_full/trace.json').read_text())
        assert len(trace['usage'])==2

async def test_eval_disjoint(tmp_path):
    from contextlite.benchmark import fixture
    a,expected_a,_=fixture(tmp_path/'a',0,'short')
    b,expected_b,_=fixture(tmp_path/'b',100,'short')
    assert expected_a!=expected_b
    assert 'Required JSON keys' in a
    c,expected_c,_=fixture(tmp_path/'c',1,'short')
    assert 'east_sum' in c and 'west_sum' in c

async def test_resume_keeps_previous_call_budget(tmp_path):
    from contextlite.provider import Provider
    first=await run_suite(tmp_path,tasks=1,settings=Settings(max_calls=1),strategies=['full','sliding'])
    assert first[-1]['status']=='BudgetExceeded'
    settings=Settings(max_calls=2)
    provider=Provider(settings,mock=True)
    resumed=await run_suite(tmp_path,tasks=1,settings=settings,strategies=['full','sliding'],provider=provider,resume=True)
    assert len(resumed)==1
    assert len(provider.events)==2
    assert resumed[0]['status']=='BudgetExceeded'
    assert resumed[0]['api_calls']==2
    assert (tmp_path/'dev_00_full/budget-stop-trace.json').exists()
