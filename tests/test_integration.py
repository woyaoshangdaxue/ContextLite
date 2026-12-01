import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from contextlite.tools import Registry,Workspace,builtins
from contextlite.mcp_client import MCPConnection
from contextlite.web import app
from contextlite.config import Settings
from contextlite.provider import Provider
from contextlite.store import Store

async def test_real_mcp_transport():
    r=Registry()
    async with MCPConnection(r,sys.executable,[str(Path(__file__).with_name('mcp_server.py'))]):
        assert 'mcp_add' in r.entries
        result=await r.call('mcp_add',{'a':2,'b':3})
        assert '5' in str(result)
        with pytest.raises(Exception): await r.call('mcp_add',{'a':'invalid','b':3})

def test_web():
    c=TestClient(app)
    assert c.get('/').status_code==200
    assert c.get('/api/files').status_code==200
    assert c.get('/api/data',params={'path':'../../.env'}).status_code==404

async def test_skill_disclosure(tmp_path):
    w=Workspace(tmp_path); w.write('skills/a/SKILL.md','Use CSV for sums.')
    p=Provider(Settings(),mock=True); store=Store(tmp_path/'s.sqlite',p); r=builtins(w,store)
    assert 'Use CSV' not in str(r.definitions())
    assert (await r.call('load_skill',{'name':'skills/a/SKILL.md'}))['text']=='Use CSV for sums.'
