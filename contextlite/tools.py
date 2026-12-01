import csv
import inspect
import json
import re
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict
from jsonschema import validate

class ToolExecutionError(ValueError):
    def __init__(self,code,message):
        self.code,self.safe_message=code,message
        super().__init__(message)

class Arguments(BaseModel):
    model_config=ConfigDict(extra='forbid')
class ReadArgs(Arguments):
    path: str
    offset: int = Field(0,ge=0)
    limit: int = Field(10000,ge=1,le=100000)
class WriteArgs(Arguments):
    path: str
    content: str
class GlobArgs(Arguments):
    pattern: str = '**/*'
class GrepArgs(Arguments):
    pattern: str
    glob: str = '**/*'
class CSVArgs(Arguments):
    path: str
    column: str
    operation: str = Field('sum',pattern='^(sum|mean|min|max|count)$')
    filter_column: str | None = None
    filter_value: str | None = None
class RecallArgs(Arguments):
    ref: str | None = None
    query: str | None = None
    path: str | None = None
    key: str | None = None
    pointer: str | None = None
    semantic: bool = False
    offset: int = Field(0,ge=0)
    limit: int = Field(2000,ge=1,le=10000)
class SkillArgs(Arguments):
    name: str

class Registry:
    def __init__(self): self.entries={}
    def register(self,name,description,model,handler):
        if name in self.entries: raise ValueError('Duplicate tool')
        self.entries[name]=(description,model.model_json_schema() if model else {},model,handler)
    def definitions(self):
        return [dict(type='function',function=dict(name=n,description=d,parameters=s)) for n,(d,s,_,_) in self.entries.items()]
    async def call(self,name,args):
        _,schema,model,handler=self.entries[name]
        validate(args,schema)
        args=model.model_validate(args).model_dump() if model else args
        result=handler(**args)
        return await result if inspect.isawaitable(result) else result

class Workspace:
    def __init__(self,root): self.root=Path(root).resolve(); self.root.mkdir(parents=True,exist_ok=True)
    def path(self,name):
        candidate=Path(name)
        parts=candidate.parts[1:] if candidate.anchor else candidate.parts
        devices={'CON','PRN','AUX','NUL'}|{f'{prefix}{i}' for prefix in ('COM','LPT') for i in range(1,10)}
        for part in parts:
            normalized=part.rstrip(' .')
            if ':' in part or normalized.split('.')[0].upper() in devices:raise ValueError('Unsupported file path')
            if normalized.lower() in ('.env','.git','.venv') or normalized.lower().startswith('.env.'):raise ValueError('Protected path')
        p=(self.root/name).resolve()
        if not p.is_relative_to(self.root): raise ValueError('Path escapes workspace')
        if any(x.lower() in ('.env','.git','.venv') or x.lower().startswith('.env.') for x in p.relative_to(self.root).parts):
            raise ValueError('Protected path')
        return p
    def read(self,path,offset=0,limit=10000):
        text=self.path(path).read_text(encoding='utf-8')
        return dict(path=path,offset=offset,total_chars=len(text),text=text[offset:offset+limit])
    def write(self,path,content):
        p=self.path(path); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(content,encoding='utf-8')
        return dict(path=path,chars=len(content))
    def glob(self,pattern='**/*'):
        if Path(pattern).is_absolute() or '..' in Path(pattern).parts: raise ValueError('Unsafe glob')
        results=[]
        for p in self.root.glob(pattern):
            try: safe=self.path(str(p.relative_to(self.root)))
            except ValueError: continue
            if safe.is_file(): results.append(p.relative_to(self.root).as_posix())
            if len(results)>=1000: break
        return sorted(results)
    def grep(self,pattern,glob='**/*'):
        # Literal matching avoids regex denial-of-service.
        hits=[]
        for name in self.glob(glob):
            try: lines=self.path(name).read_text(encoding='utf-8').splitlines()
            except (UnicodeError,OSError): continue
            for i,line in enumerate(lines,1):
                if pattern in line: hits.append(dict(path=name,line=i,text=line[:1000]))
                if len(hits)>=100: return hits
        return hits
    def csv_analysis(self,path,column,operation='sum',filter_column=None,filter_value=None):
        with self.path(path).open(encoding='utf-8',newline='') as f:
            rows=list(csv.DictReader(f))
        if filter_column: rows=[r for r in rows if r[filter_column]==filter_value]
        values=[float(r[column]) for r in rows]
        if operation=='count': value=len(values)
        elif not values: raise ValueError('No matching rows')
        else: value={'sum':sum,'mean':lambda v:sum(v)/len(v),'min':min,'max':max}[operation](values)
        return dict(path=path,column=column,operation=operation,rows=len(values),value=value)

def builtins(workspace,store):
    registry=Registry()
    for name,model,handler,desc in [
        ('read',ReadArgs,workspace.read,'Read a file slice; offset and limit are characters.'),
        ('write',WriteArgs,workspace.write,'Write UTF-8 file in workspace.'),
        ('glob',GlobArgs,workspace.glob,'List matching workspace files.'),
        ('grep',GrepArgs,workspace.grep,'Find literal text in files.'),
        ('csv_analysis',CSVArgs,workspace.csv_analysis,'Compute numeric aggregates with optional exact filter.')]:
        registry.register(name,desc,model,handler)
    async def recall(ref=None,query=None,path=None,key=None,pointer=None,semantic=False,offset=0,limit=2000):
        if ref:
            if store.db.execute('SELECT 1 FROM evidence_sources WHERE ref=?',(ref,)).fetchone():return store.restore_evidence(ref,offset,limit,pointer)
            return store.read(ref,offset,limit)
        if path is not None or key is not None:
            rows=store.retrieve_evidence(path=path,key=key,k=3)
            result=[]
            for row in rows:
                value=store.restore_evidence(row['ref'],offset,limit,pointer or row.get('pointer'))
                value['truncated']=offset+len(value['text'])<value['total_chars']
                result.append(value)
            return result
        if query: return await store.search(query,budget=limit//3,allow_semantic=semantic)
        raise ValueError('ref or query required')
    registry.register('recall','Exact ref/path/key recovery first; JSON pointer or character slices. Keyword search is free of model calls. Semantic search requires explicit opt-in.',RecallArgs,recall)
    def skill(name):
        if name not in workspace.glob('skills/*/SKILL.md'): raise ValueError('Unknown skill')
        return workspace.read(name)
    registry.register('load_skill','Load skill body from listed skills/*/SKILL.md path.',SkillArgs,skill)
    return registry
