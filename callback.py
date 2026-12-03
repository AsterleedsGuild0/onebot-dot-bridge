import base64
from contextlib import contextmanager
import hashlib
import hmac
import http.client
import ipaddress
import json
import socket
import ssl
import time
from urllib.parse import urlencode, urlsplit

import certifi

_TLS = ssl.create_default_context(cafile=certifi.where())


def destination(url, hosts):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.hostname not in hosts
            or parsed.port not in (None, 443) or parsed.username is not None
            or parsed.fragment or any(ord(c) <= 32 for c in url)):
        raise ValueError('Callback must use an approved HTTPS host')
    return parsed

def public_ip(host, proxy_port):
    if proxy_port is None:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ips = [ipaddress.ip_address(a[4][0]) for a in addresses]
    else:
        # Resolve through the same egress as the webhook rather than the host's DNS.
        conn = http.client.HTTPSConnection('127.0.0.1', proxy_port, timeout=5, context=_TLS)
        conn.set_tunnel('dns.google', 443)
        try:
            query = urlencode({'name': host, 'type': 'A'})
            conn.request('GET', '/resolve?' + query, headers={'Host': 'dns.google'})
            with conn.getresponse() as response:
                if response.status != 200:
                    raise ValueError('Callback DNS lookup failed')
                result = json.loads(response.read(8192))
            if result.get('Status') != 0:
                raise ValueError('Callback hostname did not resolve')
            ips = [ipaddress.IPv4Address(a['data']) for a in result.get('Answer', []) if a.get('type') == 1]
        finally:
            conn.close()
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise ValueError('Non-public callback address')
    return str(ips[0])


@contextmanager
def outbound(ip, proxy_port):
    if proxy_port is None:
        with socket.create_connection((ip, 443), timeout=5) as sock:
            yield sock
        return
    # CONNECT to the checked IP, not the hostname: the proxy must not resolve it again.
    proxy = http.client.HTTPConnection('127.0.0.1', proxy_port, timeout=5)
    with_proxy = f'[{ip}]' if ':' in ip else ip
    proxy.set_tunnel(with_proxy, 443)
    try:
        proxy.connect()
        yield proxy.sock
    finally:
        proxy.close()


def post(url, hosts, secret, subscription, event_id, payload, *, proxy_port=None):
    parsed = destination(url, hosts)
    host = parsed.hostname
    ip = public_ip(host, proxy_port)
    body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()
    timestamp = str(int(time.time()))
    signed = f'{event_id}.{timestamp}.'.encode() + body
    signature = base64.b64encode(hmac.digest(secret, signed, hashlib.sha256)).decode()
    with outbound(ip, proxy_port) as sock:
        with _TLS.wrap_socket(sock, server_hostname=host) as tls:
            conn = http.client.HTTPSConnection(host, timeout=5, context=_TLS)
            conn.sock = tls
            try:
                path = parsed.path or '/'
                if parsed.query:
                    path += '?' + parsed.query
                conn.request('POST', path, body, {
                    'Content-Type': 'application/json', 'webhook-id': event_id,
                    'webhook-timestamp': timestamp, 'webhook-signature': 'v1,' + signature,
                    'X-MCP-Subscription-Id': subscription,
                })
                with conn.getresponse() as response:
                    if not 200 <= response.status < 300:
                        raise ValueError(f'Callback returned HTTP {response.status}')
                    return response.read(8192)
            finally:
                conn.close()
