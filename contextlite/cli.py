import argparse
import asyncio
import json
from pathlib import Path
from .config import Settings
from .provider import Provider
from .store import Store
from .tools import Workspace,builtins
from .engine import build_engine,STRATEGIES
from .runtime import Agent
from .benchmark import run_suite

async def execute(args):
    settings=Settings(engine_version=args.engine_version,window=args.window,trigger=args.trigger,max_calls=args.max_calls,max_tokens=args.max_tokens,max_credits=args.max_credits,max_steps=args.max_steps,disabled=set(args.disable),input_price=args.input_price,output_price=args.output_price,embedding_price=args.embedding_price)
    if args.command=='smoke':
        provider=Provider(settings)
        for kind in ['llm','embedding']:
            try:
                if kind=='llm': await provider.chat([dict(role='user',content='Reply OK.')])
                else: await provider.embed(['ContextLite connectivity test'])
                print(kind+': OK')
            except Exception as exc: print(kind+': '+type(exc).__name__)
        Path(args.output).mkdir(parents=True,exist_ok=True)
        Path(args.output,'smoke.json').write_text(json.dumps(provider.events,indent=2))
    elif args.command=='benchmark':
        await run_suite(args.output,args.tasks,args.real,args.pressure,settings,args.strategies,args.split,resume=args.resume)
    else:
        Path(args.output).mkdir(parents=True,exist_ok=True)
        provider=Provider(settings,mock=not args.real); store=Store(Path(args.output)/'memory.sqlite',provider)
        w=Workspace(args.workspace)
        agent=Agent(provider,build_engine(settings,provider,store,args.strategy),builtins(w,store),settings,args.output)
        print(json.dumps({k:v for k,v in (await agent.run(args.task)).items() if k in ['status','answer']},ensure_ascii=False))
        store.close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['smoke','run','benchmark'])
    parser.add_argument('--real',action='store_true')
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--workspace',default='demo_workspace')
    parser.add_argument('--output',default='runs/latest')
    parser.add_argument('--task',default='List workspace files.')
    parser.add_argument('--strategy',choices=STRATEGIES,default='adaptive')
    parser.add_argument('--strategies',choices=STRATEGIES,nargs='+')
    parser.add_argument('--tasks',type=int,default=10)
    parser.add_argument('--pressure',choices=['short','medium','long'],default='medium')
    parser.add_argument('--split',choices=['dev','eval'],default='dev')
    parser.add_argument('--engine-version',choices=['legacy','legacy_fixed','v2','v3'],default='v3')
    parser.add_argument('--window',type=int,default=12000)
    parser.add_argument('--trigger',type=float,default=.8)
    parser.add_argument('--max-credits',type=float)
    parser.add_argument('--max-calls',type=int,default=100)
    parser.add_argument('--max-tokens',type=int,default=150000)
    parser.add_argument('--max-steps',type=int,default=20)
    parser.add_argument('--disable',choices=['dedup','relevance','summary','offload','recall','structure','evidence_protection','exact_index','recall_protection'],nargs='*',default=[])
    parser.add_argument('--input-price',type=float)
    parser.add_argument('--output-price',type=float)
    parser.add_argument('--embedding-price',type=float)
    asyncio.run(execute(parser.parse_args()))

if __name__=='__main__': main()
