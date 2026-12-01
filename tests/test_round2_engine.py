import copy
import json
import pytest
from contextlite.adaptive import AdaptiveEngine
from contextlite.config import Settings
from contextlite.provider import Provider
from contextlite.store import Store
from test_core import history

async def test_incremental_no_repeat_cost(tmp_path):
    s=Settings(window=3000,output=400);p=Provider(s,mock=True);store=Store(tmp_path/'s.sqlite',p)
    e=AdaptiveEngine(s,p,store,'adaptive');e.remaining_steps=1
    raw=history();original=copy.deepcopy(raw)
    first=await e.prepare(raw,[]);calls=len(p.events)
    second=await e.prepare(raw,[])
    assert raw==original and first==second
    assert len(p.events)==calls==0
    assert e.cursor==len(raw) and e.removed
    assert not e.indexed
    assert any('Archived evidence' in m.get('content','') for m in first)

async def test_invalid_summary_circuit_breaker(tmp_path):
    s=Settings(window=3000,output=400);p=Provider(s,mock=True);store=Store(tmp_path/'s.sqlite',p)
    e=AdaptiveEngine(s,p,store,'adaptive');e.remaining_steps=30
    raw=history();await e.prepare(raw,[])
    count=sum(x['kind']=='summary' for x in p.events)
    raw.extend(history()[2:]);await e.prepare(raw,[])
    assert sum(x['kind']=='summary' for x in p.events)<=1
    assert count==1 and e.summary_failures==1

def test_actual_dsml_summary_rejected(tmp_path):
    from contextlite.config import ROOT
    data=json.loads((ROOT/'tests/fixtures/task_08.json').read_text(encoding='utf-8'))
    candidates=[m['content'] for event in data['trace'] for m in event['view'] if m.get('content') and 'Historical summary' in m['content'] and 'DSML' in m['content']]
    assert candidates
    p=Provider(Settings(),mock=True);e=AdaptiveEngine(Settings(),p,Store(tmp_path/'m.sqlite',p),'adaptive')
    for text in candidates:
        with pytest.raises(ValueError):e.validate_summary(text,{},'task')

async def test_partial_summary_source_not_marked_covered(tmp_path):
    from contextlite.guarded import SummaryGuard
    p=Provider(Settings(),mock=True);store=Store(tmp_path/'s.sqlite',p)
    text=json.dumps(dict(role='tool',content='critical evidence '*100))
    store.put(text,'pruned-message');guard=SummaryGuard(p,store)
    result=await guard.chat([dict(role='user',content=json.dumps(dict(goal='task',history_excerpt=text[:30])))],purpose='summary')
    assert not result['content'] and not guard.covered and not p.events

async def test_guard_invalid_summary_is_not_repeated(tmp_path):
    from contextlite.guarded import SummaryGuard
    p=Provider(Settings(),mock=True);store=Store(tmp_path/'s.sqlite',p)
    text=json.dumps(dict(role='tool',content='value 42'))
    store.put(text,'pruned-message');guard=SummaryGuard(p,store)
    messages=[dict(role='user',content=json.dumps(dict(goal='task',history_excerpt=text)))]
    await guard.chat(messages,purpose='summary');await guard.chat(messages,purpose='summary')
    assert guard.failed and len(p.events)==1

async def test_empty_index_search_has_no_embedding_cost(tmp_path):
    p=Provider(Settings(),mock=True);store=Store(tmp_path/'s.sqlite',p)
    assert await store.search('query')==[] and not p.events

def test_summary_rejects_markup_and_fabrication(tmp_path):
    s=Settings();p=Provider(s,mock=True);e=AdaptiveEngine(s,p,Store(tmp_path/'s.sqlite',p),'adaptive')
    with pytest.raises(ValueError):e.validate_summary('<DSML>tool_calls</DSML>',{},'task')
    summary=dict(goal='task',constraints=[],findings=[dict(ref='a',quote='File already written')],unresolved=[])
    with pytest.raises(ValueError):e.validate_summary(json.dumps(summary),{'a':'value=3'},'task')
    summary['findings'][0]['quote']='value=3'
    assert e.validate_summary(json.dumps(summary),{'a':'value=3'},'task').findings
