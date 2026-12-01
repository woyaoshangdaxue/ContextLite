import json
import pytest
from contextlite.compression import encode,decode,equivalent,json_spans,strict_json

@pytest.mark.parametrize('text,kind',[
    (json.dumps([{} for _ in range(100)]),'json'),
    (' {"x":1.2345678901234567890123,"y":1e-1000,"z":-0.0,"a":[null,true,"汉字"]} ','json'),
    (json.dumps([{'long_repeated_field':'same','other_long_field':i%2} for i in range(100)]),'json'),
    ('a,b\r\n"x,y","quoted"\r\n"line\nnext",\r\n','csv'),
    (''.join(f'2026-11-30 item={i} state=ok\r\n' for i in range(100)),'log'),
    ('def f():\n    return 1\n\n'*20,'code'),
    ('CL3:["json",["v",42]]','text'),
    ('{"a":1,"a":2}','json'),
    ('{bad json','json')])
def test_roundtrip(text,kind):
    encoded=encode(text,kind);restored=decode(encoded)
    assert equivalent(text,restored,kind)
    if encoded.fidelity=='byte_lossless':assert restored.encode()==text.encode()
    from contextlite.tokens import count
    assert count(encoded.text)<=count(text)

def test_numeric_lexemes_and_spans():
    text=' {"a/b": [ 1.234567890123456789, "汉字" ], "~k":true}'
    spans=json_spans(text)
    i,n=spans['/a~1b/0'];assert text[i:i+n]=='1.234567890123456789'
    assert strict_json(decode(encode(text,'json')))==strict_json(text)

def test_duplicate_keys_are_not_semantically_reencoded():
    value=encode('{"a":1,"a":2}','json')
    assert value.codec=='identity'

@pytest.mark.parametrize('kind,text,codec',[
    ('csv','id,category,status\n'+''.join(f'{i},a very long repeated category value,constant condition unchanged\n' for i in range(100)),'csv_columns'),
    ('log',''.join(f'Service completed an important operation for account number {i} with expected results\r\n' for i in range(100)),'log_templates'),
    ('code','def f():\n    return 1\n\n'*100,'line_dictionary'),
    ('json',json.dumps([{'long_repeated_field':'same','other_long_field':i%2} for i in range(100)]),'json_columns')])
def test_codecs_actually_activate_and_decode(kind,text,codec):
    result=encode(text,kind)
    assert result.codec==codec
    assert equivalent(text,decode(result),kind)
