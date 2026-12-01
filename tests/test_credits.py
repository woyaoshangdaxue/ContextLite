from types import SimpleNamespace
import pytest
from contextlite.provider import response_credits
from contextlite.benchmark import credits_comparison, metrics
from contextlite.config import Settings

@pytest.mark.parametrize('value,expected',[(0,0),(.25,.25),('0.25',None),(None,None),(-1,None),(True,None),(float('nan'),None),(float('inf'),None),('bad',None)])
def test_credit_validation(value,expected):
    assert response_credits(SimpleNamespace(model_extra={'qoder_credits':value}))==expected

def row(strategy,credits,**kwargs):
    return dict(task=1,split='dev',pressure='short',strategy=strategy,success=True,status='completed',credits_total=credits,**kwargs)

def test_percentage_pairing():
    rows=[row('full',10),row('adaptive',6)]
    adaptive=credits_comparison(rows)[-1]
    assert adaptive['matched_tasks']==1
    assert adaptive['credits_reduction_percent']==40
    rows[1]['credits_total']=12
    assert credits_comparison(rows)[-1]['credits_reduction_percent']==-20
    rows[0]['status']='ContextOverflow'
    assert credits_comparison(rows)[-1]['credits_reduction_percent'] is None

def test_missing_or_zero_baseline_not_savings():
    assert credits_comparison([row('full',None),row('adaptive',0)])[-1]['matched_tasks']==0
    assert credits_comparison([row('full',0),row('adaptive',0)])[-1]['credits_reduction_percent'] is None

def test_summary_included_embedding_separate():
    events=[dict(kind='agent',input=100,output=20,source='api',status='ok',credits=.5),dict(kind='summary',input=80,output=10,source='api',status='ok',credits=.2),dict(kind='embedding',input=90,output=0,source='api',status='ok')]
    result=dict(usage=events,trace=[],latency=1)
    assert metrics(result,Settings())['credits_total']==pytest.approx(.7)
    events.append(dict(kind='agent',input=100,output=0,source='local_estimate',status='error'))
    assert metrics(result,Settings())['credits_total']==pytest.approx(.7)
    assert metrics(result,Settings())['credits_http_failures_unreported']==1
    events.append(dict(kind='agent',input=100,output=10,source='local_estimate',status='ok',credits=None,credits_source='unavailable'))
    assert metrics(result,Settings())['credits_total'] is None
