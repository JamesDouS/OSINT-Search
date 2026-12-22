import asyncio
import ipaddress
import json
import os
import socket
import sys
from types import SimpleNamespace
from urllib.parse import quote
from urllib.request import Request, urlopen

LOG = os.environ.get('PANEL_FUGAS')


def is_local(host):
    host = host.decode() if isinstance(host, bytes) else str(host or '')
    return host in ('', 'localhost', '::1') or host.startswith('127.')


def is_address(host):
    try:
        return bool(ipaddress.ip_address(host.decode() if isinstance(host, bytes) else host))
    except ValueError:
        return False


def block(host, how):
    if is_local(host):
        return
    if LOG:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(f'{how} {host}\n')
    raise OSError(f'Conexión directa bloqueada: {host}')


def hook(event, args):
    if event in ('socket.connect', 'socket.sendto', 'socket.sendmsg'):
        if isinstance(args[1], tuple):
            block(args[1][0], event)
    elif event in ('socket.getaddrinfo', 'socket.gethostbyname', 'socket.gethostbyaddr'):
        block(args[0], event)
    elif event == 'socket.getnameinfo':
        block(args[0][0], event)


sys.addaudithook(hook)

if sys.platform == 'win32':
    proactor = asyncio.windows_events.IocpProactor
    connect = proactor.connect

    def guarded(self, conn, address):
        block(address[0], 'asyncio')
        return connect(self, conn, address)
    proactor.connect = guarded


class NoResolver:
    def __init__(self, *args, **kw):
        block('DNS', 'aiodns')


sys.modules['winloop'] = None
sys.modules['aiodns'] = SimpleNamespace(DNSResolver=NoResolver, error=SimpleNamespace(DNSError=OSError))


KINDS = {'A': 1, 'PTR': 12, 'AAAA': 28}


def ask(name, kind):
    name = name.decode() if isinstance(name, bytes) else name
    with urlopen(f'https://dns.google/resolve?name={quote(name)}&type={kind}', timeout=30) as r:
        found = [a['data'].rstrip('.') for a in json.load(r).get('Answer', []) if a['type'] == KINDS[kind]]
    if not found:
        raise socket.gaierror(f'No existe {name}')
    return found


def getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if is_local(host) or is_address(host):
        return real_getaddrinfo(host, port, family, type, proto, flags)
    six = family == socket.AF_INET6
    return [(socket.AF_INET6 if six else socket.AF_INET, type or socket.SOCK_STREAM, proto, '', (ip, port, 0, 0) if six else (ip, port))
            for ip in ask(host, 'AAAA' if six else 'A')]


real_getaddrinfo, socket.getaddrinfo = socket.getaddrinfo, getaddrinfo
socket.gethostbyname_ex = lambda host: (host, [], [a[4][0] for a in getaddrinfo(host, None, socket.AF_INET)])
socket.gethostbyname = lambda host: socket.gethostbyname_ex(host)[2][0]
socket.gethostbyaddr = lambda ip: (ask(ipaddress.ip_address(ip).reverse_pointer, 'PTR')[0], [], [ip])

try:
    import dns.message
    import dns.query
except ImportError:
    pass
else:
    def over_https(query, *args, **kw):
        request = Request('https://dns.google/dns-query', query.to_wire(), {'Content-Type': 'application/dns-message'})
        with urlopen(request, timeout=30) as r:
            return dns.message.from_wire(r.read())
    dns.query.udp = over_https
