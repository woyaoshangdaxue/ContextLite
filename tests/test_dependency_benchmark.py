import pytest
from contextlite.dependency_benchmark import fixture,registry
from contextlite.tools import Workspace
from contextlite.config import Settings
from contextlite.provider import Provider
from contextlite.store import Store

async def test_one_time_source_and_late_selector(tmp_path):
    task,expected,meta=fixture(tmp_path/'workspace',0)
    w=Workspace(tmp_path/'workspace');p=Provider(Settings(),mock=True);store=Store(tmp_path/'m.sqlite',p);r=registry(w,store,meta['packet_paths'])
    with pytest.raises(ValueError):await r.call('read',dict(path='selector.json'))
    await r.call('read',dict(path='seed.json'))
    with pytest.raises(ValueError):await r.call('read',dict(path='seed.json'))
    for path in meta['packet_paths']:await r.call('read',dict(path=path))
    assert (await r.call('read',dict(path='selector.json')))['text']
    assert len(expected)==4

async def test_runtime_reports_safe_domain_error(tmp_path):
    import json
    from contextlite.runtime import Agent
    from contextlite.engine import ContextEngine
    from contextlite.completion import SelectorContract
    task,_,meta=fixture(tmp_path/'workspace',0);w=Workspace(tmp_path/'workspace')
    s=Settings(max_steps=1);p=Provider(s,mock=True);store=Store(tmp_path/'m.sqlite',p);r=registry(w,store,meta['packet_paths'])
    async def chat(*args,**kwargs):
        return dict(role='assistant',tool_calls=[dict(id='x',type='function',function=dict(name='read',arguments='{"path":"selector.json"}'))])
    p.chat=chat
    result=await Agent(p,ContextEngine(s,p,store,'full'),r,s,tmp_path/'run',SelectorContract(w)).run(task)
    assert result['operations'][0]['result']['code']=='packets_required'
    assert not result['operations'][0]['ok']
