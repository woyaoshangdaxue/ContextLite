import json
import pytest
from contextlite.config import Settings
from contextlite.provider import Provider,BudgetExceeded
from contextlite.store import Store
from contextlite.tools import Workspace,builtins
from contextlite.engine import ContextEngine,ContextOverflow,groups
from contextlite.runtime import Agent

def setup(tmp_path,**kw):
    s=Settings(**kw); p=Provider(s,mock=True); store=Store(tmp_path/'store.sqlite',p)
    return s,p,store

def test_sandbox(tmp_path):
    w=Workspace(tmp_path)
    for path in ['../secret','.env','.git/config','a/../../outside','.env::$DATA','file.txt:stream','NUL','.env ']:
        with pytest.raises(ValueError): w.read(path)
    w.write('nested/a','hello'); assert w.read('nested/a')['text']=='hello'
    assert w.grep('hell')[0]['line']==1

async def test_tools(tmp_path):
    s,p,store=setup(tmp_path); w=Workspace(tmp_path); r=builtins(w,store)
    with pytest.raises(Exception): await r.call('read',dict(path='x',offset=-1))
    w.write('a.csv','region,value\neast,2\nwest,5\neast,4\n')
    assert (await r.call('csv_analysis',dict(path='a.csv',column='value',filter_column='region',filter_value='east')))['value']==6

async def test_storage(tmp_path):
    s,p,store=setup(tmp_path)
    ref=store.put('alpha evidence value 79 '*100,'source')
    assert store.read(ref,6,8)['text']=='evidence'
    await store.index(ref); calls=len(p.events)
    await store.index(ref); assert len(p.events)==calls
    assert (await store.search('alpha evidence'))[0]['score']>0

def history():
    result=[dict(role='system',content='rules'),dict(role='user',content='find alpha')]
    for i in range(12):
        result.extend([dict(role='assistant',tool_calls=[dict(id=str(i),type='function',function=dict(name='read',arguments='{}'))]),dict(role='tool',tool_call_id=str(i),content='alpha audit event '+str(i)+' data '*180)])
    return result

@pytest.mark.parametrize('strategy',['sliding','summary','retrieval','adaptive'])
async def test_budget_structure(tmp_path,strategy):
    s,p,store=setup(tmp_path,window=3000,output=400,max_calls=100)
    raw=history(); e=ContextEngine(s,p,store,strategy); view=await e.prepare(raw,[])
    from contextlite.tokens import count
    assert count(view)+count([])<=2600
    assert view[:2]==raw[:2]
    ids=set()
    for m in view:
        if m.get('tool_calls'): ids.update(c['id'] for c in m['tool_calls'])
        if m['role']=='tool': assert m['tool_call_id'] in ids
    assert raw==history()
    assert e.decisions

async def test_full_overflow(tmp_path):
    s,p,store=setup(tmp_path,window=2000)
    with pytest.raises(ContextOverflow): await ContextEngine(s,p,store,'full').prepare(history(),[])

async def test_cap(tmp_path):
    s,p,store=setup(tmp_path,max_calls=1)
    await p.chat([dict(role='user',content='hi')])
    with pytest.raises(BudgetExceeded): await p.embed(['text'])

async def test_runtime_tool_loop(tmp_path):
    s,p,store=setup(tmp_path)
    answers=[dict(role='assistant',tool_calls=[dict(id='1',type='function',function=dict(name='write',arguments=json.dumps(dict(path='answer.json',content='{"ok":true}'))))]),dict(role='assistant',content='done')]
    async def scripted(*args,**kwargs): return answers.pop(0)
    p.chat=scripted
    w=Workspace(tmp_path/'workspace'); agent=Agent(p,ContextEngine(s,p,store),builtins(w,store),s,tmp_path/'run')
    result=await agent.run('Write answer')
    assert result['status']=='answered_unverified'
    assert json.loads(w.path('answer.json').read_text())=={'ok':True}
