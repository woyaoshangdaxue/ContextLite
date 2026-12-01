from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

class MCPConnection:
    """Explicit local server config only; server permissions are external to sandbox."""
    def __init__(self,registry,command,args):
        self.registry,self.command,self.args=registry,command,args
        self.stack=AsyncExitStack()
    async def __aenter__(self):
        try:
            read,write=await self.stack.enter_async_context(stdio_client(StdioServerParameters(command=self.command,args=self.args)))
            self.session=await self.stack.enter_async_context(ClientSession(read,write))
            await self.session.initialize()
            tools=await self.session.list_tools()
            for tool in tools.tools:
                name='mcp_'+tool.name
                def make_handler(tool_name):
                    async def handler(**kwargs):
                        return (await self.session.call_tool(tool_name,kwargs)).model_dump()
                    return handler
                handler=make_handler(tool.name)
                self.registry.register(name,tool.description or name,None,handler)
                desc,_,model,fn=self.registry.entries[name]
                self.registry.entries[name]=(desc,tool.inputSchema,model,fn)
            return self
        except BaseException:
            await self.stack.aclose(); raise
    async def __aexit__(self,*exc): await self.stack.aclose()
