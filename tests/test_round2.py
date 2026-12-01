import json
from pathlib import Path
import pytest
from contextlite.protocol import decode,ProtocolError
from contextlite.config import Settings,ROOT
from contextlite.provider import Provider
from contextlite.store import Store
from contextlite.tools import Workspace,builtins
from contextlite.completion import ArtifactContract
from contextlite.engine import ContextEngine
from contextlite.runtime import Agent

def definitions(tmp_path):
    p=Provider(Settings(),mock=True); store=Store(tmp_path/'m.sqlite',p)
    return builtins(Workspace(tmp_path/'w'),store).definitions()

def test_actual_task3(tmp_path):
    d=json.loads((ROOT/'tests/fixtures/task_03.json').read_text(encoding='utf-8'))
    content=next(e['protocol_response'] for e in d['usage'] if e.get('protocol_response') and e['status']=='error')
    assert decode(content,definitions(tmp_path))['tool_calls']

def test_multiple_mixed_and_schema(tmp_path):
    tools=definitions(tmp_path)
    text='{"tool_calls":[{"name":"glob","arguments":{}}]}\n{"tool_calls":[{"name":"read","arguments":{"path":"x"}}]}'
    assert len(decode(text,tools)['tool_calls'])==2
    with pytest.raises(ProtocolError): decode('{"tool_calls":[{"name":"read","arguments":{"path":"x","offset":-1}}]}',tools)
    with pytest.raises(ProtocolError): decode('{"tool_calls":[{"name":"delete","arguments":{}}]}',tools)

async def test_false_completion_and_real_write(tmp_path):
    s=Settings(max_steps=4); p=Provider(s,mock=True); store=Store(tmp_path/'m.sqlite',p);w=Workspace(tmp_path/'w');r=builtins(w,store)
    messages=[dict(role='assistant',content='File written and verified!'),dict(role='assistant',tool_calls=[dict(id='a',type='function',function=dict(name='write',arguments=json.dumps(dict(path='answer.json',content='{"x":999}'))))])]
    async def chat(*a,**k):return messages.pop(0)
    p.chat=chat
    agent=Agent(p,ContextEngine(s,p,store,'full'),r,s,tmp_path/'run',ArtifactContract(w,'answer.json',['x']))
    result=await agent.run('write answer.json with key x')
    assert result['status']=='completed' and len(result['operations'])==1
    # Contract checks execution and shape, not the numerical ground truth.
    assert json.loads(w.path('answer.json').read_text())=={'x':999}

async def test_repeated_false_completion_bounded(tmp_path):
    s=Settings(max_steps=10);p=Provider(s,mock=True);store=Store(tmp_path/'m.sqlite',p);w=Workspace(tmp_path/'w')
    agent=Agent(p,ContextEngine(s,p,store,'full'),builtins(w,store),s,tmp_path/'run',ArtifactContract(w,'answer.json',['x']))
    result=await agent.run('write answer')
    assert result['status']=='incomplete' and len(result['trace'])==3

async def test_real_task8_final_is_not_proof(tmp_path):
    data=json.loads((ROOT/'tests/fixtures/task_08.json').read_text(encoding='utf-8'))
    s=Settings();p=Provider(s,mock=True);store=Store(tmp_path/'m.sqlite',p);w=Workspace(tmp_path/'w')
    async def replay(*a,**k):return data['history'][-1]
    p.chat=replay
    result=await Agent(p,ContextEngine(s,p,store,'full'),builtins(w,store),s,tmp_path/'run',ArtifactContract(w,'answer.json',['first','last'])).run('Write answer.json')
    assert result['status']=='incomplete'
    assert not result['completion']['complete']

async def test_timeout_retry_keeps_unknown_charge(monkeypatch):
    from types import SimpleNamespace
    import httpx
    from openai import APITimeoutError
    from openai.types.chat import ChatCompletion
    p=Provider(Settings());p.env={'OPENAI_MODEL':'test'};calls=0
    async def sleep(*args):pass
    monkeypatch.setattr('contextlite.provider.asyncio.sleep',sleep)
    async def create(**kwargs):
        nonlocal calls
        calls+=1
        if calls==1:raise APITimeoutError(request=httpx.Request('POST','http://localhost/test'))
        return ChatCompletion.model_validate(dict(id='x',object='chat.completion',created=0,model='test',qoder_credits=.1,choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant',content='OK'))]))
    p.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    await p.chat([dict(role='user',content='test')])
    assert calls==2 and len(p.events)==2
    assert p.events[0]['unreported_charge'] and p.events[0].get('credits') is None
    assert p.events[1]['credits']==.1

async def test_observed_read_progress_and_actual_prompt_recorded(tmp_path):
    s=Settings(max_steps=3);p=Provider(s,mock=True);store=Store(tmp_path/'m.sqlite',p);w=Workspace(tmp_path/'w');w.write('input.txt','observed')
    calls=0
    async def chat(messages,*args,**kwargs):
        nonlocal calls
        calls+=1
        state=json.loads(messages[-1]['content'].split('Trusted execution state: ',1)[1])
        if calls==1:
            assert state['successful_reads']==[]
            return dict(role='assistant',tool_calls=[dict(id='r',type='function',function=dict(name='read',arguments='{"path":"input.txt"}'))])
        assert state['successful_reads']==['input.txt']
        return dict(role='assistant',tool_calls=[dict(id='w',type='function',function=dict(name='write',arguments=json.dumps(dict(path='answer.json',content='{"x":4}'))))])
    p.chat=chat
    result=await Agent(p,ContextEngine(s,p,store,'full'),builtins(w,store),s,tmp_path/'run',ArtifactContract(w,'answer.json',['x'])).run('Write x')
    assert result['status']=='completed'
    assert 'successful_reads' in result['trace'][1]['view'][-1]['content']
    assert (tmp_path/'run/step_01_request.json').exists()

def test_recovery_uses_public_precondition_not_answers():
    from contextlite.completion import recovery_instruction
    message=recovery_instruction(dict(reason='late_selector_not_observed'))
    assert 'selector' in message and 'before that observation' in message
    assert 'no successful output write' in recovery_instruction(dict(reason='required_artifact_not_written_by_tool'))

def test_public_schema_only_after_actual_selector_observation(tmp_path):
    from contextlite.completion import SelectorContract
    p=Provider(Settings(),mock=True);store=Store(tmp_path/'m.sqlite',p);w=Workspace(tmp_path/'w')
    agent=Agent(p,ContextEngine(Settings(),p,store,'full'),builtins(w,store),Settings(),tmp_path/'run',SelectorContract(w))
    assert agent.execution_state()['public_output_keys']==[]
    agent.operations.append(dict(name='read',ok=True,arguments={'path':'selector.json'},result={'text':'{"required_keys":["published_key"]}','total_chars':34,'offset':0}))
    assert agent.execution_state()['public_output_keys']==['published_key']

def test_quoted_markup_is_data_and_mixed_protocol_is_ordered(tmp_path):
    tools=definitions(tmp_path)
    dsml='<｜DSML｜ invoke name="glob"></｜DSML｜ invoke>'
    payload=json.dumps({'tool_calls':[{'name':'write','arguments':{'path':'example.txt','content':dsml}}]})
    calls=decode(payload,tools)['tool_calls']
    assert len(calls)==1 and calls[0]['function']['name']=='write'
    assert json.loads(calls[0]['function']['arguments'])['content']==dsml
    mixed=decode(dsml+'\n'+payload,tools)['tool_calls']
    assert [c['function']['name'] for c in mixed]==['glob','write']
    assert decode(json.dumps({'answer':dsml}),tools)['content']==dsml
