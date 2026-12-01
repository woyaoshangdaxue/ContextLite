from mcp.server.fastmcp import FastMCP
server=FastMCP('test')
@server.tool()
def add(a:int,b:int)->int:
    return a+b
if __name__=='__main__': server.run()
