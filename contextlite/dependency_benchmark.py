"""Three seeded, non-arithmetic-pattern tasks with enforced observation order."""
import json
import random
from .tools import Workspace,builtins,ToolExecutionError

def fixture(root,index):
    w=Workspace(root);rng=random.Random(71003+index)
    names=['evidence_join_seed_0','evidence_join_seed_1','evidence_join_seed_2']
    if index not in range(3):raise ValueError('Exactly three tasks')
    identities=[f'key_{rng.getrandbits(48):012x}' for _ in range(10)]
    rng.shuffle(identities)
    seed={name:f'tag_{rng.getrandbits(48):012x}' for name in identities}
    w.write('seed.json',json.dumps(seed))
    expected={};paths=[]
    for i,name in enumerate(identities):
        a=rng.randint(10001,99999);b=rng.randint(10001,99999)
        current=seed[name];other=f'tag_{rng.getrandbits(48):012x}'
        records=[dict(tag=current,value=a),dict(tag=other,value=b)];rng.shuffle(records)
        path=f'packets/{rng.getrandbits(32):08x}.json';paths.append(path)
        # Both facts matter until the late selector picks which key is required.
        w.write(path,json.dumps(dict(key=name,records=records,source=names[index],audit=[dict(event=j,tag=records[j%2]['tag'],status='reviewed') for j in range(12)])))
        expected[name]=a
    chosen=rng.sample(identities,4)
    w.write('selector.json',json.dumps(dict(required_keys=chosen)))
    expected={k:expected[k] for k in chosen}
    task='Read seed.json ONCE to retain tag mappings, then read every packets/*.json. Only after all packet reads can selector.json be opened. Select each requested key value using its original tag mapping. Write answer.json with exactly the keys announced by selector.json. Values are arbitrary source data, never infer from filenames. Verify the artifact.'
    return task,expected,dict(name=names[index],packet_paths=paths,required_keys=chosen)

def registry(workspace,store,packet_paths):
    result=builtins(workspace,store);original=result.entries['read'];read=original[3];seen=set()
    def ordered_read(path,offset=0,limit=10000):
        normalized=workspace.path(path).relative_to(workspace.root).as_posix().lower()
        if normalized.startswith('packets/') and 'seed.json' not in seen:raise ToolExecutionError('seed_required','Read seed.json before packet observations.')
        if normalized=='seed.json' and normalized in seen:raise ToolExecutionError('source_consumed','One-time source unavailable; recover its earlier observation with recall.')
        if normalized=='selector.json' and not set(packet_paths).issubset(seen):raise ToolExecutionError('packets_required','Read every packets/*.json file before opening selector.json.')
        # A one-time read must return the entire small seed mapping.
        if normalized=='seed.json' and (offset!=0 or limit<len(workspace.path(path).read_text(encoding='utf-8'))):raise ValueError('Read complete seed in one operation')
        value=read(path,offset,limit);seen.add(normalized)
        if normalized=='seed.json':value['reacquirable']=False
        if normalized=='selector.json':value['is_query']=True
        return value
    result.entries['read']=(*original[:3],ordered_read)
    grep_entry=result.entries['grep']
    def grep(pattern,glob='**/*'):
        if 'seed.json' not in seen:raise ValueError('Observe seed before packet stream')
        # Do not expose one-time or late observations through a second tool.
        return [hit for hit in workspace.grep(pattern,glob) if hit['path'].lower() not in ('seed.json','selector.json')]
    result.entries['grep']=(*grep_entry[:3],grep)
    write_entry=result.entries['write']
    def write(path,content):
        if workspace.path(path)!=workspace.path('answer.json'):raise ValueError('Benchmark sources are immutable')
        return workspace.write(path,content)
    result.entries['write']=(*write_entry[:3],write)
    return result
