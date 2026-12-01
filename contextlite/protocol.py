"""Decode text tools without executing partial or invalid batches."""
import html
import json
import re
from jsonschema import validate, ValidationError

class ProtocolError(ValueError):
    def __init__(self,code): self.code=code; super().__init__(code)

def decode(content,tools,call_prefix='call'):
    schemas={t['function']['name']:t['function']['parameters'] for t in tools}
    calls=[];answers=[];position=0;markup=False
    invocation=re.compile(r'<[^>]*invoke name="([^"]+)"[^>]*>(.*?)</[^>]*invoke>',re.S)
    decoder=json.JSONDecoder()
    while position<len(content):
        # JSON is consumed as one object before inspecting any quoted literals.
        if content[position] in '{[':
            try:obj,end=decoder.raw_decode(content,position)
            except ValueError:raise ProtocolError('malformed_json')
            for item in (obj if isinstance(obj,list) else [obj]):
                if not isinstance(item,dict):raise ProtocolError('invalid_envelope')
                if 'tool_calls' in item:
                    if not isinstance(item['tool_calls'],list):raise ProtocolError('invalid_tool_calls')
                    for call in item['tool_calls']:
                        if not isinstance(call,dict) or not isinstance(call.get('name'),str):raise ProtocolError('invalid_tool_call')
                        calls.append((position,call['name'],call.get('arguments',{k:v for k,v in call.items() if k!='name'})))
                elif 'answer' in item:answers.append(str(item['answer']))
                else:answers.append(json.dumps(item,ensure_ascii=False))
            position=end;continue
        if content[position]=='<':
            if 'DSML' in content[position:position+24] or content.startswith('<tool_call',position):markup=True
            match=invocation.match(content,position)
            if match:
                args={}
                for key,string,value in re.findall(r'<[^>]*parameter name="([^"]+)" string="(true|false)"[^>]*>(.*?)</[^>]*parameter>',match[2],re.S):
                    if key in args:raise ProtocolError('duplicate_dsml_parameter')
                    try:args[key]=html.unescape(value) if string=='true' else json.loads(html.unescape(value))
                    except ValueError:raise ProtocolError('invalid_dsml_parameter')
                calls.append((position,match[1],args));position=match.end();continue
        position+=1
    if markup and not calls:raise ProtocolError('malformed_tool_markup')
    if len(calls)>64: raise ProtocolError('tool_batch_limit')
    result=[]
    for _,name,args in sorted(calls,key=lambda x:x[0]):
        if name not in schemas: raise ProtocolError('unknown_tool')
        try: validate(args,schemas[name])
        except ValidationError: raise ProtocolError('invalid_tool_arguments')
        result.append(dict(id=f'{call_prefix}_{len(result)}',type='function',function=dict(name=name,arguments=json.dumps(args,ensure_ascii=False))))
    if result: return dict(role='assistant',tool_calls=result)
    return dict(role='assistant',content='\n'.join(answers) if answers else content)
