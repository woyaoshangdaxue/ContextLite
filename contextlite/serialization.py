"""Plain JSON serialization baseline; no pruning, archive or column encoding."""
import copy
from .compression import compact,strict_json
from .engine import ContextOverflow
from .tokens import count,breakdown


class CompactSerializationEngine:
    def __init__(self,settings):
        self.s=settings;self.decisions=[]

    async def prepare(self,raw,tools):
        view=copy.deepcopy(raw);actions=[]
        for message in view:
            if message['role']!='tool':continue
            original=message['content']
            try:
                value=strict_json(original)
                if isinstance(value,dict) and isinstance(value.get('text'),str):
                    try:value['text']=compact(strict_json(value['text']))
                    except ValueError:pass
                candidate=compact(value)
                if count(candidate)<count(original):
                    message['content']=candidate
                    actions.append(dict(action='compact_serialization',call_id=message['tool_call_id']))
            except ValueError:pass
        after=count(view)+count(tools)
        if after>self.s.window-self.s.output-256-getattr(self,'runtime_reserve',0):raise ContextOverflow('Compact baseline exceeds input budget')
        self.decisions.append(dict(before=count(raw)+count(tools),after=after,actions=actions,allocation=breakdown(view,tools)))
        return view
