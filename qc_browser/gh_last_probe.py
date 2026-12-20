# -*- coding: utf-8 -*-
"""最后一轮诊断：connector-proxy 是否暴露 github 工具 + urllib 走代理能否访问 GitHub API"""
import os, json, urllib.request, urllib.error

print("=== 1) 网络：urllib 走代理访问 GitHub API ===", flush=True)
for target in ["https://api.github.com/user", "https://api.githubcopilot.com"]:
    try:
        proxy = urllib.request.ProxyHandler({
            "https": "http://127.0.0.1:58971",
            "http": "http://127.0.0.1:58971",
        })
        op = urllib.request.build_opener(proxy)
        req = urllib.request.Request(target, headers={"User-Agent": "wb", "Accept": "application/vnd.github+json"})
        r = op.open(req, timeout=15)
        print("NET", target, r.status, r.read()[:80], flush=True)
    except Exception as e:
        print("NET", target, "ERR", repr(e)[:140], flush=True)

print("=== 2) connector-proxy 工具列表 ===", flush=True)
cfg = json.loads(os.environ["CODEBUDDY_MCP_CONFIG"])["mcpServers"]["connector-proxy"]
URL = cfg["url"]
AUTH = cfg["headers"]["Authorization"]
CTX = cfg["headers"]["X-WorkBuddy-MCP-Context"]
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
session_id = None
msg_id = 0

def post(payload):
    global session_id
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": AUTH,
        "X-WorkBuddy-MCP-Context": CTX,
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    data = json.dumps(payload).encode()
    req = urllib.request.Request(URL, data=data, headers=headers, method="POST")
    try:
        r = opener.open(req, timeout=40)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        print("HTTPERR", e.code, body[:300], flush=True)
        return None
    if r.headers.get("Mcp-Session-Id"):
        session_id = r.headers.get("Mcp-Session-Id")
    raw = r.read().decode(errors="replace")
    out = None
    if raw.strip().startswith("{"):
        out = json.loads(raw)
    else:
        for line in raw.splitlines():
            if line.startswith("data:"):
                try:
                    out = json.loads(line[5:].strip())
                except Exception:
                    pass
    return out

msg_id += 1
init = {"jsonrpc": "2.0", "id": msg_id, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "probe", "version": "1"}}}
r = post(init)
print("INIT", json.dumps(r, ensure_ascii=False)[:400], flush=True)
print("SESSION", session_id, flush=True)
try:
    post({"jsonrpc": "2.0", "method": "notifications/initialized"})
except Exception:
    pass
msg_id += 1
lr = post({"jsonrpc": "2.0", "id": msg_id, "method": "tools/list", "params": {}})
try:
    names = [t["name"] for t in lr["result"]["tools"]]
    print("TOOLS_COUNT", len(names), flush=True)
    gh = [n for n in names if "github" in n.lower() or n in ("get_me", "create_repository", "push_files", "list_repositories")]
    print("GITHUB_TOOLS", gh, flush=True)
    print("ALL_TOOLS", names, flush=True)
except Exception:
    print("LR", json.dumps(lr, ensure_ascii=False)[:1500], flush=True)
