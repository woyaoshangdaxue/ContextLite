import copy
import json
import pytest
from contextlite.config import Settings
from contextlite.store import Store
from contextlite.hierarchy import HierarchicalEngine
from contextlite.engine import ContextOverflow

class NoAPI:
    env={};events=[];text_tools=False
    async def chat(self,*args,**kwargs):raise AssertionError('No model calls permitted')
    async def embed(self,*args,**kwargs):raise AssertionError('No embedding calls permitted')

def message(i,path,text):
    return [dict(role='assistant',tool_calls=[dict(id=str(i),type='function',function=dict(name='read',arguments=json.dumps(dict(path=path))))]),dict(role='tool',tool_call_id=str(i),content=json.dumps(dict(path=path,text=text)))]

def test_index_provenance_fragments_and_dedup(tmp_path):
    store=Store(tmp_path/'s.sqlite',NoAPI());text=' {"a/b":[1.234567890123456789,"x"],"nonce":42}'
    a=store.archive_evidence(text,'a.json','call_a',10);b=store.archive_evidence(text,'b.json','call_b')
    assert a!=b and store.db.execute('SELECT count(*) FROM evidence_blobs').fetchone()[0]==1
    assert store.restore_evidence(a)['text']==text
    assert store.restore_evidence(a,pointer='/a~1b/0')['text']=='1.234567890123456789'
    assert store.retrieve_evidence(path='a.json')[0]['ref']==a
    assert store.retrieve_evidence(path='./a.json')[0]['ref']==a
    assert store.retrieve_evidence(key='nonce')[0]['text']=='42'
    assert store.retrieve_evidence(query='nonce')
    assert store.restore_evidence(a,2,4)['text']==text[2:6]
    assert store.retrieve_evidence(key='a/b')

def test_csv_header_and_exact_multiline_record(tmp_path):
    store=Store(tmp_path/'s.sqlite',NoAPI());text='id,amount\r\n"a\nb",3\r\nx,4\r\n'
    ref=store.archive_evidence(text,'data.csv','c',20)
    assert store.retrieve_evidence(key='amount')[0]['ref']==ref
    row=store.restore_evidence(ref,pointer='/rows/1')
    assert row['text']=='"a\nb",3\r\n' and row['source_offset']==31

async def test_recovery_cache_respects_new_source_versions(tmp_path):
    store=Store(tmp_path/'s.sqlite',NoAPI());s=Settings();e=HierarchicalEngine(s,NoAPI(),store)
    store.archive_evidence('old','p.txt','1')
    assert len(e.recover(path='p.txt'))==1
    e.recover(path='p.txt');assert e.recovery_decisions[-1]['action']=='recovery_cache_hit'
    store.archive_evidence('new','p.txt','2')
    assert len(e.recover(path='p.txt'))==2

async def test_fragment_recovery_keeps_both_keys_and_accurate_slices(tmp_path):
    from contextlite.tools import builtins,Workspace
    store=Store(tmp_path/'s.sqlite',NoAPI());engine=HierarchicalEngine(Settings(),NoAPI(),store)
    store.archive_evidence('{"first":"abcdef","second":123}', 'p.json','a')
    engine.recover(key='first');engine.recover(key='second')
    assert len(engine.recovered)==2
    registry=builtins(Workspace(tmp_path/'workspace'),store)
    row=(await registry.call('recall',dict(path='p.json',key='first',offset=1,limit=3)))[0]
    assert row['text']=='abc' and row['length']==3 and row['source_offset']==10 and row['truncated']

async def test_no_models_and_nonrepeatable_protection(tmp_path):
    s=Settings(window=5000,trigger=.25);store=Store(tmp_path/'s.sqlite',NoAPI());e=HierarchicalEngine(s,NoAPI(),store)
    raw=[dict(role='system',content='system'),dict(role='user',content='Read mapping.json ONCE. Wait for later query.')]
    raw+=message(0,'mapping.json','{"opaque":"001234"}')
    for i in range(1,8):raw+=message(i,f'{i}.json',json.dumps([{'repeated_field':'same','n':j} for j in range(20)]))
    frozen=copy.deepcopy(raw);view=await e.prepare(raw,[])
    assert raw==frozen and not e.retired
    e.set_query('n');view=await e.prepare(raw,[])
    protected=e.evidence['0']['ref'];assert protected not in e.retired
    assert store.restore_evidence(protected)['text']=='{"opaque":"001234"}'
    assert e.retired
    ref=next(iter(e.retired));e.recover(ref=ref)
    assert e.protected[ref]>=0
    for _ in range(2):
        view=await e.prepare(raw,[]);assert any(ref in m.get('content','') and 'Recovered untrusted' in m.get('content','') for m in view)

async def test_overflow_does_not_silently_drop_evidence(tmp_path):
    s=Settings(window=2000);store=Store(tmp_path/'s.sqlite',NoAPI());e=HierarchicalEngine(s,NoAPI(),store)
    raw=[dict(role='system',content='rules'),dict(role='user',content='Read x.txt ONCE.')]+message(0,'x.txt',' '.join(str(i) for i in range(5000)))
    with pytest.raises(ContextOverflow):await e.prepare(raw,[])

async def test_duplicate_alias_has_live_holder(tmp_path):
    store=Store(tmp_path/'s.sqlite',NoAPI());e=HierarchicalEngine(Settings(window=12000),NoAPI(),store)
    text='A distinct source line '+('x '*400)
    raw=[dict(role='system',content='rules'),dict(role='user',content='Later query.')]+message(0,'a.txt',text)+message(1,'b.txt',text)
    view=await e.prepare(raw,[])
    aliases=[json.loads(m['content']) for m in view if m['role']=='tool' and 'lossless_duplicate' in m['content']]
    assert aliases and any(m.get('tool_call_id')==aliases[0]['same_as_call_id'] for m in view)
    assert store.restore_evidence(aliases[0]['ref'])['text']==text
