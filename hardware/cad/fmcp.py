import json, os, sys, urllib.request
# Fusion MCP rejects non-localhost Host headers; override URL for remote use.
URL=os.environ.get("FUSION_MCP_URL","http://127.0.0.1:27182/mcp"); H={"Host":"127.0.0.1:27182","Content-Type":"application/json","Accept":"application/json, text/event-stream"}
_sid=None; _id=0
def _post(msg):
    global _sid
    h=dict(H)
    if _sid: h["MCP-Session-Id"]=_sid
    r=urllib.request.urlopen(urllib.request.Request(URL,json.dumps(msg).encode(),h),timeout=300)
    _sid=r.headers.get("MCP-Session-Id") or _sid
    b=r.read().decode()
    if not b.strip(): return None
    if b.lstrip().startswith("data:") or "\ndata:" in b:
        b=[l[5:] for l in b.splitlines() if l.startswith("data:")][-1]
    return json.loads(b)
def rpc(method,params=None):
    global _id; _id+=1
    return _post({"jsonrpc":"2.0","id":_id,"method":method,"params":params or {}})
def init():
    rpc("initialize",{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"hermes","version":"1"}})
    try: _post({"jsonrpc":"2.0","method":"notifications/initialized"})
    except Exception: pass
def call(name,args=None):
    r=rpc("tools/call",{"name":name,"arguments":args or {}})
    if "error" in r: return "ERROR: "+json.dumps(r["error"])
    return "\n".join(c.get("text","") for c in r["result"].get("content",[]))
