"""Deterministic structure codecs. Semantic encoding != original byte recovery."""
import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from .tokens import count

PREFIX='CL3:'

def json_spans(text):
    """JSON-pointer -> exact character span, including containers and scalars."""
    strict_json(text)
    decoder=json.JSONDecoder();spans={}
    def whitespace(i):
        while i<len(text) and text[i].isspace():i+=1
        return i
    def visit(i,pointer):
        i=whitespace(i);start=i;_,end=decoder.raw_decode(text,i)
        spans[pointer]=(start,end-start)
        if text[i]=='{':
            i=whitespace(i+1)
            while text[i]!='}':
                key,i=decoder.raw_decode(text,i);i=whitespace(i);i=visit(i+1,pointer+'/'+key.replace('~','~0').replace('/','~1'));i=whitespace(i)
                if text[i]==',':i=whitespace(i+1)
                else:break
        elif text[i]=='[':
            i=whitespace(i+1);index=0
            while text[i]!=']':
                i=visit(i,pointer+'/'+str(index));index+=1;i=whitespace(i)
                if text[i]==',':i=whitespace(i+1)
                else:break
        return end
    visit(0,'');return spans

def strict_json(text):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('duplicate JSON key')
            result[key]=value
        return result
    def invalid(value):raise ValueError('non-finite JSON number')
    return json.loads(text,parse_float=Decimal,parse_constant=invalid,object_pairs_hook=pairs)

def compact(value):
    if isinstance(value,Decimal):return str(value)
    if isinstance(value,dict):return '{'+','.join(json.dumps(k,ensure_ascii=False)+':'+compact(v) for k,v in value.items())+'}'
    if isinstance(value,list):return '['+','.join(compact(v) for v in value)+']'
    return json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)

def sequence(values):
    pool=[];lookup={};indices=[]
    for item in values:
        signature=json.dumps(item,ensure_ascii=False,separators=(',',':'))
        if signature not in lookup:lookup[signature]=len(pool);pool.append(item)
        indices.append(lookup[signature])
    return min([['a',values],['q',pool,indices]],key=lambda n:count(json.dumps(n,ensure_ascii=False,separators=(',',':'))))

def pack(value):
    if isinstance(value,Decimal):return ['n',str(value)]
    if isinstance(value,dict):return ['d',[[k,pack(v)] for k,v in value.items()]]
    if isinstance(value,list):
        if value and all(isinstance(v,dict) and list(v)==list(value[0]) for v in value):
            keys=list(value[0]);columns=[]
            for key in keys:
                columns.append(sequence([pack(row[key]) for row in value]))
            return ['t',keys,columns,len(value)]
        return ['a',[pack(v) for v in value]]
    return value

def unpack(node):
    if not isinstance(node,list):return node
    kind=node[0]
    if kind=='n':return Decimal(node[1])
    if kind=='v':return node[1]
    if kind=='d':return {k:unpack(v) for k,v in node[1]}
    if kind=='a':return [unpack(v) for v in node[1]]
    if kind=='c':return [dict(zip(node[1],map(unpack,row))) for row in node[2]]
    if kind=='q':return [unpack(node[1][i]) for i in node[2]]
    if kind=='t':return [dict(zip(node[1],row)) for row in zip(*(unpack(column) for column in node[2]))] if node[1] else [{} for _ in range(node[3])]
    raise ValueError('Unknown node')

@dataclass(frozen=True)
class Encoded:
    text:str
    codec:str
    fidelity:str
    sha256:str

def encode(text,kind='text'):
    """Choose only representations shorter under the local tokenizer."""
    candidates=[(text,'identity','byte_lossless')]
    if kind=='json':
        try:
            obj=strict_json(text)
            candidates.extend([(compact(obj),'json_compact','semantic_lossless'),(PREFIX+json.dumps(['json',pack(obj)],ensure_ascii=False,separators=(',',':')),'json_columns','semantic_lossless')])
        except (ValueError,TypeError):pass
    elif kind=='csv':
        try:
            rows=list(csv.reader(io.StringIO(text,newline=''),strict=True))
            candidates.append((PREFIX+json.dumps(['csv',rows],ensure_ascii=False,separators=(',',':')),'csv_rows','semantic_lossless'))
            if rows and all(len(row)==len(rows[0]) for row in rows):
                columns=[sequence(list(column)) for column in zip(*rows)]
                candidates.append((PREFIX+json.dumps(['csv_columns',len(rows),columns],ensure_ascii=False,separators=(',',':')),'csv_columns','semantic_lossless'))
        except csv.Error:pass
    # Exact line dictionaries preserve order, whitespace and newline endings.
    lines=text.splitlines(keepends=True)
    unique=list(dict.fromkeys(lines))
    if lines and len(unique)<len(lines):
        ids={line:i for i,line in enumerate(unique)}
        candidates.append((PREFIX+json.dumps(['lines',unique,[ids[line] for line in lines]],ensure_ascii=False,separators=(',',':')),'line_dictionary','byte_lossless'))
    if kind=='log' and lines:
        templates=[];ids={};log_sequence=[]
        for line in lines:
            spans=re.split(r'(\d+)',line);template=spans[::2];variables=spans[1::2]
            key=tuple(template)
            if key not in ids:ids[key]=len(templates);templates.append(template)
            log_sequence.append([ids[key],variables])
        candidates.append((PREFIX+json.dumps(['logs',templates,log_sequence],ensure_ascii=False,separators=(',',':')),'log_templates','byte_lossless'))
    selected=min(candidates,key=lambda c:(count(c[0]),len(c[0].encode())))
    return Encoded(*selected,hashlib.sha256(text.encode()).hexdigest())

def decode(encoded):
    if encoded.codec in ('identity','json_compact'):return encoded.text
    if not encoded.text.startswith(PREFIX):raise ValueError('Invalid codec prefix')
    data=json.loads(encoded.text[len(PREFIX):]);kind=data[0]
    if kind=='json':return compact(unpack(data[1]))
    if kind=='lines':return ''.join(data[1][i] for i in data[2])
    if kind=='logs':
        output=[]
        for index,variables in data[2]:
            parts=data[1][index];output.append(''.join(a+b for a,b in zip(parts,variables))+parts[-1])
        return ''.join(output)
    if kind in ('csv','csv_columns'):
        rows=data[1] if kind=='csv' else list(zip(*(unpack(column) for column in data[2]))) if data[2] else [[] for _ in range(data[1])]
        out=io.StringIO(newline='');csv.writer(out,lineterminator='\n').writerows(rows);return out.getvalue()
    raise ValueError('Unknown codec')

def equivalent(original,restored,kind):
    if kind=='json':
        try:return strict_json(original)==strict_json(restored)
        except ValueError:return original==restored
    if kind=='csv':return list(csv.reader(io.StringIO(original,newline='')))==list(csv.reader(io.StringIO(restored,newline='')))
    return original==restored
