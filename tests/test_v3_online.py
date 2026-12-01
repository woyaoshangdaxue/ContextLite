import copy
import json
from types import SimpleNamespace
from openai.types.chat import ChatCompletion
from contextlite.config import Settings
from contextlite.provider import Provider
from contextlite.serialization import CompactSerializationEngine


def test_representation_verification_is_typed_and_has_no_prompt_answers():
    from scripts.v3_online import exact_answer,representation_cases
    from pathlib import Path
    cases=representation_cases(json.loads(Path('experiments/v3/data/static_inputs.json').read_text(encoding='utf-8')))
    assert len(cases)==4 and any(c['codec']=='json_columns' for c in cases)
    assert exact_answer({'v':True},{'v':1}) is False
    assert exact_answer({'v':[1,'x']},{'v':[1,'x']})
    assert all('expected' not in c['question'] for c in cases)


async def test_compact_baseline_keeps_all_evidence_and_history():
    text=' {"opaque": "value", "nested": [ 1, 2 ]} '
    raw=[dict(role='system',content='rules'),dict(role='user',content='constraints'),dict(role='assistant',tool_calls=[dict(id='x',type='function',function=dict(name='read',arguments='{}'))]),dict(role='tool',tool_call_id='x',content=json.dumps(dict(path='a.json',text=text)))]
    before=copy.deepcopy(raw);engine=CompactSerializationEngine(Settings());view=await engine.prepare(raw,[])
    assert raw==before and len(view)==len(raw) and view[:3]==raw[:3]
    assert json.loads(json.loads(view[-1]['content'])['text'])==json.loads(text)
    assert engine.decisions[-1]['actions']


async def test_usage_keeps_both_estimate_and_raw_provider_usage():
    provider=Provider(Settings());provider.env={'OPENAI_MODEL':'test'}
    async def create(**kwargs):
        return ChatCompletion.model_validate(dict(id='x',object='chat.completion',created=0,model='test',qoder_credits=.1,choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant',content='{"ok":true}'))],usage=dict(prompt_tokens=11,completion_tokens=5,total_tokens=16)))
    provider.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    await provider.chat([dict(role='user',content='test')]);event=provider.events[0]
    assert event['api_usage']['total_tokens']==16 and event['input']==11 and event['output']==5
    assert event['local_input_estimate']>0 and event['local_output_estimate']>0
    assert event['request_messages'][0]['content']=='test' and event['finish_reason']=='stop'
