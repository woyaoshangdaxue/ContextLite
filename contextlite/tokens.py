import json
import tiktoken

ENCODER = tiktoken.get_encoding('cl100k_base')

def count(value):
    """Model-independent estimate, never presented as provider usage."""
    text = value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
    return len(ENCODER.encode(text)) + 4

def breakdown(messages, tools):
    result = dict(system=0, task=0, history=0, tool_results=0, tool_definitions=count(tools))
    for m in messages:
        key = {'system':'system','user':'task','tool':'tool_results'}.get(m['role'],'history')
        result[key] += count(m)
    return result
