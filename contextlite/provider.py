import json
import time
import re
import html
import math
import asyncio
from openai import AsyncOpenAI, BadRequestError, RateLimitError, APITimeoutError, APIConnectionError
from .config import credentials
from .protocol import decode,ProtocolError

class BudgetExceeded(RuntimeError):
    pass

def response_credits(response):
    """Read only the gateway's reported charge; credentials are never usage."""
    value = (getattr(response, 'model_extra', None) or {}).get('qoder_credits')
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        value = float(value)
    except (ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None

class Provider:
    def __init__(self, settings, mock=False):
        self.settings, self.mock = settings, mock
        self.events = []
        self.reserved = 0
        self.env = credentials() if not mock else {}
        self.client = None
        self.embedding_client = None
        self.text_tools = False

    def admit(self, estimate, output):
        if self.settings.max_credits is not None and sum(e.get('credits') or 0 for e in self.events) >= self.settings.max_credits:
            raise BudgetExceeded('Reported Credits ceiling reached')
        used = sum(e['input'] + e['output'] for e in self.events)
        if len(self.events) >= self.settings.max_calls or used + estimate + output > self.settings.max_tokens:
            raise BudgetExceeded('API call or token ceiling reached')

    async def chat(self, messages, tools=None, purpose='agent', _concurrency_attempt=0, _transport_attempt=0):
        if purpose=='summary' and not self.mock and not self.settings.allow_llm_summary:
            raise BudgetExceeded('LLM summary inference disabled by default')
        from .tokens import count
        original_messages=messages
        original_tools=tools
        if self.text_tools and tools:
            protocol='Native tools are unavailable. Respond ONLY with JSON, no fences: {"tool_calls":[{"name":"tool_name","arguments":{}}]} OR {"answer":"final answer"}. Available tools: '+json.dumps(tools)
            converted=[]
            for m in messages:
                if m['role']=='tool': converted.append(dict(role='user',content='Tool observation '+m['tool_call_id']+': '+m['content']))
                elif m.get('tool_calls'): converted.append(dict(role='assistant',content=json.dumps({'tool_calls':[{'name':c['function']['name'],'arguments':json.loads(c['function']['arguments'])} for c in m['tool_calls']]})))
                else: converted.append(dict(role=m['role'],content=m.get('content') or ''))
            instructions='\n'.join(m['content'] for m in converted if m['role']=='system')+'\n'+protocol
            messages=[dict(role='system',content=instructions)]+[m for m in converted if m['role']!='system']
            tools=None
        estimate = count(messages) + count(tools or [])
        if estimate > self.settings.window-self.settings.output:
            from .engine import ContextOverflow
            raise ContextOverflow('Serialized request exceeds input budget')
        self.admit(estimate, self.settings.output)
        start = time.perf_counter()
        event = dict(kind=purpose, input=estimate, output=0, local_input_estimate=estimate, local_output_estimate=0, source='local_estimate', status='error', request_messages=messages, request_tools=tools, max_output_tokens=self.settings.output)
        if purpose=='summary':event['summary_request']=messages
        self.events.append(event)  # Failed attempts count as calls; SDK retries disabled.
        try:
            if self.mock:
                if purpose == 'summary':
                    answer = {'role':'assistant', 'content':json.dumps({'findings':str(messages[-1]['content'])[:800], 'unresolved':['Continue task; recall raw evidence when needed.']})}
                else:
                    answer = {'role':'assistant', 'content':'Mock completed'}
                event['output'] = count(answer)
                event['local_output_estimate']=event['output']
            else:
                if self.client is None:
                    self.client = AsyncOpenAI(api_key=self.env['OPENAI_API_KEY'], base_url=self.env['OPENAI_BASE_URL'], max_retries=0, timeout=self.settings.request_timeout)
                kwargs = dict(model=self.env['OPENAI_MODEL'], messages=messages, max_tokens=self.settings.output)
                if tools:
                    kwargs['tools'] = tools
                response = await self.client.chat.completions.create(**kwargs)
                event['response_model'] = response.model
                event['api_usage']=response.usage.model_dump() if response.usage else None
                event['finish_reason']=response.choices[0].finish_reason
                event['credits'] = response_credits(response)
                event['credits_source'] = 'response.qoder_credits' if event['credits'] is not None else 'unavailable'
                answer = response.choices[0].message.model_dump(exclude_none=True)
                event['response_message']=answer
                if purpose=='summary': event['response_text']=answer.get('content') or ''
                event['output']=count(answer)
                event['local_output_estimate']=event['output']
                if response.usage and response.usage.total_tokens>0:
                    event.update(input=response.usage.prompt_tokens, output=response.usage.completion_tokens, source='api')
                elif response.usage:
                    event['source']='local_estimate_provider_zero_usage'
                if self.text_tools and original_tools:
                    content=(answer.get('content') or '').strip()
                    event['protocol_response']=content
                    answer=decode(content,original_tools,f'call_{len(self.events)}')
                elif original_tools and answer.get('tool_calls'):
                    try:
                        envelope={'tool_calls':[dict(name=c['function']['name'],arguments=json.loads(c['function']['arguments'])) for c in answer['tool_calls']]}
                        decode(json.dumps(envelope),original_tools)
                    except (ValueError,KeyError,TypeError) as exc:
                        raise ProtocolError(exc.code if isinstance(exc,ProtocolError) else 'invalid_native_tool_call')
            event['status'] = 'ok'
            return answer
        except ProtocolError as exc:
            event['status']='protocol_error'
            event['protocol_error']=exc.code
            raise
        except (APITimeoutError, APIConnectionError) as exc:
            event['error_type']=type(exc).__name__
            event['unreported_charge']=True
            event['latency']=time.perf_counter()-start
            if _transport_attempt<1:
                await asyncio.sleep(10)
                return await self.chat(original_messages,original_tools,purpose,_concurrency_attempt,_transport_attempt+1)
            raise
        except RateLimitError as exc:
            body=exc.body if isinstance(exc.body,dict) else {}
            error=body.get('error',body)
            event['error_code']=error.get('code')
            if error.get('code')=='local_concurrency_limit':
                event['status']='rejected_local_concurrency_limit'
                event['latency']=time.perf_counter()-start
                if _concurrency_attempt<12:
                    await asyncio.sleep(10)
                    return await self.chat(original_messages,original_tools,purpose,_concurrency_attempt+1,_transport_attempt)
            raise
        except BadRequestError as exc:
            body=exc.body if isinstance(exc.body,dict) else {}
            error=body.get('error',body)
            if original_tools and not self.text_tools and error.get('param')=='tools' and error.get('code')=='unsupported_parameter':
                self.text_tools=True
                event['status']='unsupported_native_tools'
                event['latency']=time.perf_counter()-start
                return await self.chat(original_messages,original_tools,purpose)
            raise
        finally:
            event.setdefault('latency',time.perf_counter()-start)

    async def embed(self, texts):
        from .tokens import count
        self.admit(sum(map(count, texts)), 0)
        event = dict(kind='embedding', input=sum(map(count,texts)), output=0, source='local_estimate', status='error')
        self.events.append(event)
        if self.mock:
            import hashlib
            import numpy as np
            vectors = []
            for text in texts:
                v = np.zeros(128)
                for word in text.lower().split():
                    v[int(hashlib.sha256(word.encode()).hexdigest()[:8],16)%128] += 1
                vectors.append(v.tolist())
        else:
            if self.embedding_client is None:
                self.embedding_client = AsyncOpenAI(api_key=self.env['EMBEDDING_API_KEY'],base_url=self.env['EMBEDDING_BASE_URL'],max_retries=0,timeout=60)
            kwargs = dict(model=self.env['EMBEDDING_MODEL'], input=texts)
            if self.env.get('EMBEDDING_DIMENSIONS'):
                kwargs['dimensions'] = int(self.env['EMBEDDING_DIMENSIONS'])
            result = await self.embedding_client.embeddings.create(**kwargs)
            vectors = [d.embedding for d in sorted(result.data,key=lambda d:d.index)]
            if result.usage:
                event.update(input=result.usage.total_tokens, source='api')
        event['status'] = 'ok'
        return vectors
