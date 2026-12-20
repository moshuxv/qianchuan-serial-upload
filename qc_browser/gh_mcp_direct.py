# -*- coding: utf-8 -*-
"""直接通过本地 MCP 代理调用 GitHub 工具，绕开失效的工具索引。
协议：Streamable HTTP (MCP 2025-03-26)
"""
import os, json, urllib.request, urllib.error, sys

cfg = json.loads(os.environ['CODEBUDDY_MCP_CONFIG'])['mcpServers']['github']
URL = cfg['url']
AUTH = cfg['headers']['Authorization']
CTX = cfg['headers']['X-WorkBuddy-MCP-Context']

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
session_id = None
msg_id = 0

def post(payload, want_session=True):
    global session_id
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json, text/event-stream',
        'Authorization': AUTH,
        'X-WorkBuddy-MCP-Context': CTX,
    }
    if session_id:
        headers['Mcp-Session-Id'] = session_id
    data = json.dumps(payload).encode()
    req = urllib.request.Request(URL, data=data, headers=headers, method='POST')
    try:
        r = opener.open(req, timeout=60)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors='replace')
        print('HTTPERR', e.code, body[:400], flush=True)
        raise
    if want_session and r.headers.get('Mcp-Session-Id'):
        session_id = r.headers.get('Mcp-Session-Id')
    raw = r.read().decode(errors='replace')
    # 解析 SSE 或 JSON
    out = None
    if raw.strip().startswith('{'):
        out = json.loads(raw)
    else:
        # event-stream: 取最后一个 data: 行
        for line in raw.splitlines():
            if line.startswith('data:'):
                try:
                    out = json.loads(line[5:].strip())
                except Exception:
                    pass
    return out

def notify(method, params=None):
    p = {'jsonrpc': '2.0', 'method': method}
    if params is not None:
        p['params'] = params
    post(p, want_session=False)

def call(name, args):
    global msg_id
    msg_id += 1
    p = {'jsonrpc': '2.0', 'id': msg_id, 'method': 'tools/call',
         'params': {'name': name, 'arguments': args}}
    r = post(p)
    return r

def main():
    # 1. initialize
    global msg_id
    msg_id += 1
    init = {'jsonrpc': '2.0', 'id': msg_id, 'method': 'initialize',
            'params': {'protocolVersion': '2025-03-26',
                       'capabilities': {},
                       'clientInfo': {'name': 'wb-direct', 'version': '1.0'}}}
    r = post(init)
    print('INIT', json.dumps(r, ensure_ascii=False)[:600], flush=True)
    print('SESSION', session_id, flush=True)
    if not session_id:
        print('NO SESSION - abort', flush=True)
        return
    # 2. initialized notification
    notify('notifications/initialized')
    # 3. 先列出工具确认
    msg_id += 1
    lr = post({'jsonrpc': '2.0', 'id': msg_id, 'method': 'tools/list', 'params': {}})
    tools = []
    try:
        tools = [t['name'] for t in lr['result']['tools']]
    except Exception:
        print('TOOLS/LIST raw', json.dumps(lr, ensure_ascii=False)[:800], flush=True)
    print('TOOLS', tools, flush=True)
    # 4. 按命令行参数调用工具
    if len(sys.argv) >= 3:
        name = sys.argv[1]
        args = json.loads(sys.argv[2])
        result = call(name, args)
        print('RESULT', json.dumps(result, ensure_ascii=False), flush=True)

if __name__ == '__main__':
    main()
