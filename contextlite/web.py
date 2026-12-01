"""Local, read-only trace viewer. Start: uvicorn contextlite.web:app."""
import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from .config import ROOT

app=FastAPI(title='ContextLite Trace Viewer')
RUNS=(ROOT/'runs').resolve()

@app.get('/api/files')
def files():
    return [str(p.relative_to(RUNS)).replace('\\','/') for p in RUNS.rglob('*.json') if p.name in ('trace.json','results.json','smoke.json')]

@app.get('/api/data')
def data(path:str):
    p=(RUNS/path).resolve()
    if not p.is_relative_to(RUNS) or p.name not in ('trace.json','results.json','smoke.json') or not p.is_file():
        raise HTTPException(404)
    return json.loads(p.read_text(encoding='utf-8'))

@app.get('/',response_class=HTMLResponse)
def index():
    return '''<!doctype html><html lang="zh"><meta charset="utf-8"><title>ContextLite</title>
<style>body{font:16px system-ui;background:#0e1728;color:#dce7f6;margin:40px auto;max-width:1200px}h1{color:#73dfc7}select,button{padding:10px;background:#203049;color:white;border:1px solid #506781}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#17243b;padding:20px;border-radius:12px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #506781;padding:8px}.bar{background:#53c6ac;height:12px}</style>
<h1>ContextLite / 上下文实验台</h1><p>本地实际运行记录 · 输入与输出 Token · 工具轨迹 · 压缩与召回决策</p>
<select id="files"></select><button onclick="load()">载入记录</button><div id="stats"></div><div id="chart"></div><div id="content"></div>
<script>
const el=id=>document.getElementById(id);
async function init(){for(const name of await (await fetch('/api/files')).json()){let o=document.createElement('option');o.textContent=name;o.value=name;el('files').appendChild(o)}if(el('files').value)load()}
function section(title,value){const h=document.createElement('h2');h.textContent=title;const p=document.createElement('pre');p.textContent=JSON.stringify(value,null,2);el('content').append(h,p)}
async function load(){const d=await(await fetch('/api/data?path='+encodeURIComponent(el('files').value))).json();el('content').replaceChildren();el('chart').replaceChildren();el('stats').textContent=d.status?`状态: ${d.status} / 延迟: ${d.latency.toFixed(2)}s`:'';
if(d.rows){section('策略结果对比',d.rows)}else if(d.trace){section('任务与结果',{task:d.history[1],answer:d.answer});for(const t of d.trace){let p=document.createElement('p');p.textContent=`Step ${t.step} · 估算上下文 ${t.context_tokens} tokens`;let b=document.createElement('div');b.className='bar';b.style.width=Math.min(100,t.context_tokens/120)+'%';el('chart').append(p,b)}section('每次 API 调用',d.usage);section('压缩前后、分配、卸载和召回',d.decisions);section('工具轨迹与每轮上下文',d.trace)}else section('接口验证',d)}init();
</script></html>'''
