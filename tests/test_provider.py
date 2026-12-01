from types import SimpleNamespace
import pytest
from openai.types.chat import ChatCompletion
from contextlite.provider import Provider
from contextlite.config import Settings

async def test_text_protocol_and_zero_usage():
    p=Provider(Settings(),mock=False)
    p.env={'OPENAI_MODEL':'test'}
    p.text_tools=True
    received={}
    async def create(**kwargs):
        received.update(kwargs)
        return ChatCompletion.model_validate(dict(id='x',object='chat.completion',created=0,model='test',qoder_credits=.125,choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant',content='{"tool_calls":[{"name":"glob","arguments":{}}]}'))],usage=dict(prompt_tokens=0,completion_tokens=0,total_tokens=0)))
    p.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    result=await p.chat([dict(role='system',content='rules'),dict(role='user',content='list files')],[dict(type='function',function=dict(name='glob',parameters={}))])
    assert result['tool_calls'][0]['function']['name']=='glob'
    assert sum(m['role']=='system' for m in received['messages'])==1
    assert p.events[-1]['source']=='local_estimate_provider_zero_usage'
    assert p.events[-1]['input']>0 and p.events[-1]['output']>0
    assert p.events[-1]['credits']==.125
    assert 'tool_calls' in p.events[-1]['response_message']['content']

async def test_dsml_protocol():
    p=Provider(Settings()); p.env={'OPENAI_MODEL':'test'}; p.text_tools=True
    async def create(**kwargs):
        content='<｜DSML｜ calls><｜DSML｜ invoke name="read"><｜DSML｜ parameter name="path" string="true">a.txt</｜DSML｜ parameter><｜DSML｜ parameter name="offset" string="false">2</｜DSML｜ parameter></｜DSML｜ invoke></｜DSML｜ calls>'
        return ChatCompletion.model_validate(dict(id='x',object='chat.completion',created=0,model='test',choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant',content=content))]))
    p.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    result=await p.chat([dict(role='user',content='read')],[dict(type='function',function=dict(name='read',parameters={}))])
    import json
    assert json.loads(result['tool_calls'][0]['function']['arguments'])==dict(path='a.txt',offset=2)

async def test_local_concurrency_backoff_accounted(monkeypatch):
    import httpx
    from openai import RateLimitError
    p=Provider(Settings());p.env={'OPENAI_MODEL':'test'}
    calls=0
    async def no_wait(seconds): assert seconds==10
    monkeypatch.setattr('contextlite.provider.asyncio.sleep',no_wait)
    async def create(**kwargs):
        nonlocal calls
        calls+=1
        if calls==1:
            response=httpx.Response(429,request=httpx.Request('POST','http://localhost/v1/chat/completions'))
            raise RateLimitError('busy',response=response,body={'code':'local_concurrency_limit'})
        return ChatCompletion.model_validate(dict(id='x',object='chat.completion',created=0,model='test',qoder_credits=.2,choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant',content='OK'))]))
    p.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    assert (await p.chat([dict(role='user',content='test')]))['content']=='OK'
    assert calls==2
    assert len(p.events)==2
    assert p.events[0]['status']=='rejected_local_concurrency_limit'
    assert p.events[1]['credits']==.2
