import json
from pathlib import Path
import sys
from urllib.request import ProxyHandler, Request, build_opener

from dotenv import dotenv_values

if __name__ == '__main__':
    token = dotenv_values(Path(__file__).resolve().with_name('.env'))['DOT_BRIDGE_TOKEN']
    opener = build_opener(ProxyHandler({}))
    for line in sys.stdin.buffer:
        call = json.loads(line)
        req = Request('http://127.0.0.1:8765/mcp', data=line, headers={
            'Authorization': f'Bearer {token}', 'Content-Type': 'application/json',
        })
        try:
            with opener.open(req, timeout=15) as response:
                data = response.read()
        except OSError:
            if 'id' not in call:
                continue
            data = json.dumps({'jsonrpc': '2.0', 'id': call['id'], 'error': {'code': -32603, 'message': 'Local NoneBot bridge unavailable'}}).encode()
        if data:
            sys.stdout.buffer.write(data + b'\n')
            sys.stdout.buffer.flush()
