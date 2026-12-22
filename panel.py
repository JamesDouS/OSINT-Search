import ctypes
import http.client
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue
from urllib.parse import parse_qs, quote, unquote, urlsplit

import guardado
import red

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / 'herramientas'
HOME = ROOT / 'datos'
PORT = 47841
SPIDERFOOT_PORT = PORT + 1
TIME_LIMIT = 600
NO_WINDOW = subprocess.CREATE_NO_WINDOW
ENV = {**os.environ, 'USERPROFILE': str(HOME), 'HOME': str(HOME), 'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1',
       'PYTHONWARNINGS': 'ignore', 'NO_COLOR': '1',
       'PYTHONNOUSERSITE': '1'}
DECOY = 'zqxv8k3wj7pf2t'
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]|\x1b\].*?(?:\x07|\x1b\\)')
PROGRESS = re.compile(r'\d+%\|')
COORDS = re.compile(r'([+-]?\d{1,2}(?:\.\d+)?)\s*,\s*([+-]?\d{1,3}(?:\.\d+)?)')
PY311, PY314, RECON = TOOLS / 'python311/python.exe', TOOLS / 'python314/python.exe', TOOLS / 'recon-ng/src'
PROGRAMS = {
    'sherlock': [PY311, '-m', 'sherlock_project'],
    'maigret': [PY311, '-m', 'maigret'],
    'holehe': [PY311, '-c', 'from holehe.core import main; main()'],
    'user-scanner': [PY311, ROOT / 'cuentas.py'],
    'theharvester': [PY314, '-c', 'from theHarvester.theHarvester import main; main()'],
    'spiderfoot': [PY311, TOOLS / 'spiderfoot/src/sf.py'],
    'recon-ng': [PY311],
    'phoneinfoga': [TOOLS / 'phoneinfoga/phoneinfoga.exe'],
    'exiftool': [TOOLS / 'exiftool/exiftool.exe'],
}
TOR = red.Tor([TOOLS / 'tor/tor/tor.exe', '--GeoIPFile', TOOLS / 'tor/data/geoip', '--GeoIPv6File', TOOLS / 'tor/data/geoip6'], HOME / 'tor')
NOT_READY = ('Todavía no hay conexión con la red Tor y no se hizo nada, para no mostrar la IP real. '
             'Hay que esperar a que diga «Activo» o apagar «Ocultar mi IP».')
RUNNING, SEARCHES = set(), set()
SWITCH = threading.RLock()


class ToolError(Exception):
    pass


HINTS = {
    'usuario': 'El usuario va sin espacios, por ejemplo juan.perez99.',
    'correo': 'El correo va completo, por ejemplo nombre@ejemplo.com.',
    'telefono': 'El número va con su código de país, por ejemplo +52 55 1234 5678.',
    'dominio': 'El dominio va solo, por ejemplo ejemplo.com.',
    'ip': 'Tiene que ser una IP pública, por ejemplo 1.1.1.1. Las de una red local (192.168…) no se ven desde internet.',
    'pagina': 'Falta la dirección de la página, por ejemplo ejemplo.com/noticia.',
    'imagen': 'Falta la dirección web de la imagen, que empieza por https://.',
    **dict.fromkeys(('lugar', 'vuelo', 'barco', 'google', 'archivo'), 'Falta escribir qué buscar.'),
}


def clean(kind, value):
    if kind not in HINTS:
        raise ValueError('Tipo de dato desconocido.')
    v = str(value).strip()
    try:
        if kind == 'usuario':
            v = v.lstrip('@')
            ok = re.fullmatch(r'\w[\w.\-]{0,59}', v)
        elif kind == 'correo':
            ok = re.fullmatch(r'\w[\w.+\-]*@[\w\-]+(\.[\w\-]+)+', v)
        elif kind == 'telefono':
            v = re.sub(r'^00', '+', re.sub(r'[\s().\-]', '', v))
            ok = re.fullmatch(r'\+[1-9]\d{6,14}', v)
        elif kind == 'dominio':
            v = (urlsplit(v if '//' in v else '//' + v).hostname or '').encode('idna').decode()
            v = re.sub(r'^www\.(?=.*\.)', '', v)
            ok = re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]', v)
        elif kind == 'ip':
            ok = ipaddress.ip_address(v).is_global
        elif kind in ('pagina', 'imagen'):
            if kind == 'pagina' and '://' not in v:
                v = 'https://' + v
            parts = urlsplit(v)
            ok = parts.scheme in ('http', 'https') and '.' in (parts.hostname or '') and not re.search(r'\s', v)
        else:
            ok = 0 < len(v) <= 300
    except ValueError:
        ok = False
    if not ok:
        raise ValueError(HINTS[kind])
    return v


def require_tor():
    if TOR.hidden and not TOR.ready:
        raise ToolError(NOT_READY)


def environment(tool, who):
    packages = str(TOOLS / tool / 'paquetes')
    if not TOR.hidden or tool == 'exiftool':
        return {**ENV, 'PYTHONPATH': packages}
    require_tor()
    shield = TOR.env(who)
    return {**ENV, **shield, 'PYTHONPATH': os.pathsep.join((shield['PYTHONPATH'], packages))}


def launch(tool, *args, who, env=None, **options):
    with SWITCH:
        p = subprocess.Popen([str(a) for a in (*PROGRAMS[tool], *args)], env={**environment(tool, who), **(env or {})}, **options)
        RUNNING.add(p)
    return p


def stop_all():
    for search in list(SEARCHES):
        search.cancel()
    for p in list(RUNNING):
        kill(p)
    remove(HOME / 'privada')
    purge()


def set_hidden(on):
    with SWITCH:
        if on:
            TOR.start()
        else:
            TOR.stop()
        stop_all()
    guardado.set_setting('ocultar', bool(on))


def resume():
    if guardado.setting('ocultar', True):
        TOR.start()


def enter(password):
    guardado.unlock(password)
    resume()


def state():
    return {'oculta': TOR.hidden, 'lista': TOR.ready, 'avance': TOR.progress, 'problema': TOR.problem, 'archivo': str(guardado.FILE),
            'bloqueado': guardado.locked(), 'clave': guardado.key is not None}


urllib.request.proxy_bypass = lambda host: False


def opener(hidden):
    if not hidden:
        return urllib.request.build_opener()
    tunnel = TOR.env(secrets.token_hex(4))['HTTPS_PROXY']
    return urllib.request.build_opener(urllib.request.ProxyHandler({'https': tunnel, 'http': tunnel}))


def visible_ip():
    seen = fetch_json('https://check.torproject.org/api/ip', tries=2)
    return {'ip': seen['IP'], 'tor': seen['IsTor']}


def scratch():
    (HOME / 'temporal').mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(dir=HOME / 'temporal', ignore_cleanup_errors=True)


def remove(folder):
    for _ in range(30):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            break
        time.sleep(.1)


def purge():
    for folder in (HOME / 'temporal', HOME / '.local/share/theHarvester', *(HOME / '.recon-ng/workspaces').glob('panel_*')):
        remove(folder)
    (HOME / '.maigret/activation.json').unlink(missing_ok=True)


def clear_cache():
    if any(not s.stopped for s in SEARCHES):
        raise ValueError('Hay una búsqueda en curso. Hay que esperar a que termine o detenerla.')

    def size():
        return sum(f.stat().st_size for f in HOME.rglob('*') if f.is_file())
    before = size()
    purge()
    shutil.rmtree(HOME / 'cache-spiderfoot', ignore_errors=True)
    return max(0, before - size())


def found(group, title, url=None, key=None, false=False, **data):
    return {'grupo': group, 'titulo': title, 'url': url, 'clave': key or title.lower(), 'falso': false,
            'datos': {k: str(v) for k, v in data.items() if v}}


def profile(site, url, user, who=None):
    host = urlsplit(url).hostname or url
    key = re.sub(rf'^(www|m|{re.escape(user.lower())}|{DECOY})\.', '', host)
    return found('Perfiles', site, url, key=key, false=who == DECOY)


class Search:
    def __init__(self, engines, value):
        self.events, self.items, self.procs = Queue(), {}, set()
        self.found, self.ends = {}, []
        self.lock, self.stopped, self.pending = threading.Lock(), False, len(engines)
        SEARCHES.add(self)
        for tool, engine in engines.items():
            threading.Thread(target=self._work, args=(tool, engine, value), daemon=True).start()

    def __iter__(self):
        while self.pending or not self.events.empty():
            try:
                yield self.events.get(timeout=1)
            except Empty:
                yield ''

    def cancel(self):
        self.stopped = True
        for p in list(self.procs):
            kill(p)

    def _work(self, tool, engine, value):
        start, total, error, log = time.monotonic(), 0, None, deque(maxlen=3000)
        with scratch() as tmp:
            run = Runner(self, Path(tmp), log)
            try:
                for f in engine(value, run):
                    total += self._add(tool, f)
            except ToolError as e:
                error = str(e)
            except Exception as e:
                error = f'Respuesta inesperada ({type(e).__name__}: {e})'
        end = {'tipo': 'fin', 'herramienta': tool, 'total': total, 'error': error, 'sin_respuesta': run.missed,
               'segundos': round(time.monotonic() - start)}
        self.events.put(json.dumps({**end, 'registro': '\n'.join(log)}))
        with self.lock:
            self.ends.append(end)
            self.pending -= 1
            if not self.pending:
                SEARCHES.discard(self)

    def _add(self, tool, f):
        with self.lock:
            key = f'{f["grupo"]}|{f["clave"]}'
            item = self.items.setdefault(key, {'titulo': f['titulo'], 'urls': [], 'datos': {}, 'por': [], 'falsos': []})
            who = item['falsos' if f['falso'] else 'por']
            new = tool not in who
            if new:
                who.append(tool)
            if not f['falso']:
                if f['url'] and f['url'] not in item['urls']:
                    item['urls'].append(f['url'])
                item['datos'] = {**f['datos'], **item['datos']}
            if item['por']:
                sure = [t for t in item['por'] if t not in item['falsos']]
                self.found[key] = {'tipo': 'hallazgo', 'id': key, 'grupo': f['grupo'], 'titulo': item['titulo'],
                                   'urls': item['urls'], 'datos': item['datos'], 'por': sure or item['por'], 'dudoso': not sure}
                self.events.put(json.dumps(self.found[key]))
            return new and not f['falso']


class Runner:
    def __init__(self, search, tmp, log):
        self.search, self.tmp, self.log = search, tmp, log
        self.missed = 0

    def __call__(self, tool, *args, env=None):
        if not PROGRAMS[tool][0].exists():
            raise ToolError('Falta esta herramienta. Se recupera al volver a instalar OSINT Search.')
        start = time.monotonic()
        with SWITCH:
            if self.search.stopped:
                raise ToolError('Detenida.')
            p = launch(tool, *args, who=self.tmp.name, env=env, cwd=self.tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding='utf-8', errors='replace', creationflags=NO_WINDOW)
            self.search.procs.add(p)
        if self.search.stopped:
            kill(p)
        late = threading.Timer(TIME_LIMIT, kill, [p])
        late.start()
        last = ''
        try:
            for line in p.stdout:
                line = ANSI.sub('', line).rstrip()
                if line and not PROGRESS.search(line):
                    last = line
                    self.log.append(line[:400])
                    yield line
            code = p.wait()
        finally:
            late.cancel()
            kill(p)
            p.stdout.close()
            self.search.procs.discard(p)
            RUNNING.discard(p)
        if self.search.stopped:
            raise ToolError('Detenida.')
        if time.monotonic() - start >= TIME_LIMIT:
            raise ToolError(f'Se detuvo a los {TIME_LIMIT // 60} minutos; lo mostrado es parcial.')
        if code:
            raise ToolError(f'La herramienta falló: {last[:200]}')


def kill(p):
    if p.poll() is None:
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, creationflags=NO_WINDOW)


def fetch_json(url, tries=1, absent=None):
    require_tor()
    hidden = TOR.hidden
    for left in reversed(range(tries)):
        if TOR.hidden != hidden:
            raise ToolError('Detenida.')
        request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible)'})
        try:
            with opener(hidden).open(request, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == absent:
                return None
            refused = e.code in (403, 429)
            problem = (f'El sitio rechazó la conexión ({e.code}), algo habitual con la red Tor.' if hidden and refused
                       else f'El sitio respondió con un error ({e.code}).')
            if refused:
                break
        except (OSError, ValueError, http.client.HTTPException):
            problem = 'El sitio no respondió.'
        if left:
            time.sleep(4)
    raise ToolError(problem + ' Se puede reintentar en unos minutos.')


PROFILE_LABELS = {
    'fullname': 'Nombre', 'bio': 'Biografía', 'location': 'Ubicación', 'country': 'País', 'country_code': 'País', 'gender': 'Género',
    'created_at': 'Cuenta creada', 'updated_at': 'Actualizada', 'latest_activity_at': 'Última actividad', 'timezone': 'Zona horaria',
    'follower_count': 'Seguidores', 'following_count': 'Siguiendo', 'friends_count': 'Amigos', 'posts_count': 'Publicaciones',
    'comments_count': 'Comentarios', 'likes_count': 'Me gusta', 'views_count': 'Visitas', 'videos_count': 'Videos',
    'photos_count': 'Fotos', 'public_repos_count': 'Repositorios', 'is_verified': 'Verificada', 'is_private': 'Privada',
    'is_active': 'Activa', 'company': 'Empresa', 'image': 'Foto', 'link': 'Enlace', 'uid': 'ID', 'id': 'ID',
    'nickname': 'Apodo', 'status': 'Estado', 'role': 'Rol', 'reputation': 'Reputación', 'tagline': 'Lema', 'links': 'Enlaces',
}


def moment(text):
    if re.fullmatch(r'\d{10}(\d{3})?', text):
        when = datetime.fromtimestamp(int(text[:10]), timezone.utc)
    else:
        try:
            when = datetime.fromisoformat(text)
        except ValueError:
            return text
        if ':' not in text:
            return text
    return when.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M UTC') if when.tzinfo else when.strftime('%Y-%m-%d %H:%M')


def _profiles(run, user, *command):
    who, hit, sites = user, None, 0
    for line in run(*command):
        if hit and (m := re.match(r'\s*[├└]─(\w+): (.+)', line)):
            name, value = m.groups()
            label = PROFILE_LABELS.get(name) or re.sub(r'(.+) username', r'Usuario en \1', name.replace('_', ' '))
            if name.endswith('_at'):
                value = moment(value)
            noise = name in ('username', 'image_bg', 'image_cdn') or (value == 'False' and name not in PROFILE_LABELS)
            if not noise:
                hit['datos'][label] = {'True': 'Sí', 'False': 'No'}.get(value, value)
            continue
        if hit:
            yield hit
            hit = None
        if m := re.match(r'\[\*\] Checking username (\S+) on', line):
            who = m[1]
        elif m := re.match(r'\[\+\] (.+?): (https?://\S+)', line):
            hit = profile(m[1], m[2], user, who)
        elif m := re.search(r'on top (\d+) sites', line):
            sites = int(m[1])
        elif who != user:
            continue
        elif m := re.search(r'errors of type ".+" \(([\d.]+)%\)', line):
            run.missed += round(sites * float(m[1]) / 100)
        elif re.match(r'\[-\] .+: (?!Not Found|Illegal)', line):
            run.missed += 1
    if hit:
        yield hit


def sherlock(q, run):
    return _profiles(run, q, 'sherlock', q, DECOY, '--print-all', '--no-color', '--timeout', '15')


def maigret(q, run):
    return _profiles(run, q, 'maigret', q, DECOY, '--no-recursion', '--no-progressbar', '--no-color',
                     '--timeout', '15', '--max-connections', '10', '--dns-resolver', 'threaded')


def _recon(run, module, source, table):
    workspace, last, turn, failed = HOME / '.recon-ng/workspaces' / f'panel_{run.tmp.name}', 0, 0, False
    try:
        for line in run('recon-ng', RECON / 'recon-cli', '--stealth', '-w', workspace.name, '-m', module, '-o', f'SOURCE={source}', '-x'):
            turn += 'Looking Up Data For' in line
            run.missed += line.startswith('[!]') and turn == 1
            failed = failed or bool(re.match(r'\[!\] (?!Expecting value|Something broken)', line))
            if line.startswith('[*] ------'):
                rows = _new_rows(workspace, table, last)
                yield from rows
                last = rows[-1]['fila'] if rows else last
        yield from _new_rows(workspace, table, last)
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
    if not turn and (failed or table == 'profiles'):
        raise ToolError('Su fuente no respondió. Se puede reintentar en unos minutos.')


def _new_rows(workspace, table, last):
    with closing(sqlite3.connect(workspace / 'data.db', timeout=20)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(f'SELECT rowid AS fila, * FROM {table} WHERE rowid > ?', (last,)).fetchall()


def whatsmyname(q, run):
    (run.tmp / 'usuarios.txt').write_text(f'{q}\n{DECOY}\n', encoding='utf-8')
    for row in _recon(run, 'recon/profiles-profiles/profiler', 'usuarios.txt', 'profiles'):
        yield profile(row['resource'], row['url'], q, row['username'])


def whois_contacts(q, run):
    for row in _recon(run, 'recon/domains-contacts/whois_pocs', q, 'contacts'):
        name = ' '.join(filter(None, (row['first_name'], row['last_name'])))
        if row['email'] or name:
            yield found('Contactos (WHOIS)', row['email'] or name, **{
                'Nombre': name, 'Teléfono': row['phone'], 'Zona': row['region'], 'País': row['country']})


def accounts(lines, run):
    for line in lines:
        if m := re.match(r'\[\+\] (\S+\.\S+)', line):
            yield found('Cuentas registradas', m[1], f'https://{m[1]}')
        run.missed += bool(re.match(r'\[[x!]\] ', line))


def holehe(q, run):
    return accounts(run('holehe', q, '--no-color', '--no-clear', '-NP'), run)


def user_scanner(q, run):
    return accounts(run('user-scanner', q), run)


LEAKED = {'Passwords': 'contraseñas', 'Names': 'nombres', 'Usernames': 'usuarios', 'Phone numbers': 'teléfonos',
          'Physical addresses': 'direcciones', 'IP addresses': 'IPs', 'Dates of birth': 'fechas de nacimiento',
          'Geographic locations': 'ubicaciones', 'Genders': 'sexo', 'Social media profiles': 'perfiles sociales'}


def xposedornot(q, run):
    info = fetch_json('https://api.xposedornot.com/v1/breach-analytics?email=' + quote(q, safe=''), tries=2, absent=404) or {}
    for leak in (info.get('ExposedBreaches') or {}).get('breaches_details', []):
        data = [LEAKED.get(kind, kind.lower()) for kind in leak['xposed_data'].split(';') if kind and kind != 'Email addresses']
        yield found('Filtraciones', leak['breach'], f'https://{leak["domain"]}' if leak['domain'] else None,
                    Fecha=leak['xposed_date'], **{'Datos filtrados': ', '.join(data)})


def github(q, run):
    info = fetch_json('https://api.github.com/search/commits?per_page=30&q=author-email:' + quote(q, safe=''), tries=2) or {}
    for row in info.get('items', []):
        login = (row['author'] or {}).get('login')
        if login and login != 'invalid-email-address':
            yield found('Cuentas registradas', 'github.com', f'https://github.com/{login}', Usuario=login,
                        Nombre=row['commit']['author']['name'])


PHONE_LABELS = {'Local': 'Formato local', 'E164': 'Formato internacional', 'Country': 'País', 'Carrier': 'Operador',
                'Line type': 'Tipo de línea', 'Location': 'Zona'}
PHONE_SECTIONS = {'Social media': 'redes sociales', 'Disposable providers': 'números temporales', 'Reputation': 'reputación',
                  'Individuals': 'personas', 'General': 'toda la web'}


def phoneinfoga(q, run):
    facts, searches, section = [], [], ''
    for line in run('phoneinfoga', 'scan', '-n', q):
        line = line.strip()
        if m := re.match(r'URL: (https?://\S+)', line):
            query = parse_qs(urlsplit(m[1]).query).get('q', [''])[0]
            site = re.search(r'site:(\S+)', query)
            title = (site[1] if site else 'Documentos publicados' if re.search(r'\bext:', query)
                     else 'Avisos de fraude' if 'Fraud' in query else 'Páginas que lo mencionan')
            searches.append(found(f'Google: {PHONE_SECTIONS.get(section, section)}', title, m[1], key=m[1]))
        elif line.endswith(':'):
            section = line[:-1]
        elif (m := re.match(r'([\w ]+): (.+)', line)) and m[1] in PHONE_LABELS:
            facts.append(found('Datos del número', f'{PHONE_LABELS[m[1]]}: {m[2]}'))
    yield from facts + searches


SPIDERFOOT_MODULES = {
    'usuario': 'sfp_github,sfp_keybase,sfp_venmo,sfp_wikipediaedits',
    'correo': 'sfp_gravatar,sfp_pgp,sfp_debounce,sfp_myspace,sfp_psbdmp,sfp_wikileaks,sfp_threatcrowd',
    'telefono': 'sfp_callername,sfp_countryname,sfp_phone',
    'dominio': 'sfp_dnsresolve,sfp_dnsraw,sfp_whois,sfp_hosting,sfp_urlscan,sfp_skymem,sfp_emailformat,sfp_psbdmp',
    'ip': 'sfp_dnsresolve,sfp_ripe,sfp_hosting,sfp_robtex,sfp_ipapico,sfp_threatminer,sfp_mnemonic',
}
SPIDERFOOT_GROUPS = {
    'Human Name': ('Posibles nombres', ''), 'Physical Location': ('Ubicación', ''), 'Physical Address': ('Ubicación', ''),
    'Country Name': ('Ubicación', ''), 'Social Media Presence': ('Cuentas que enlazó esa persona', ''),
    'Public Code Repository': ('Código publicado', ''), 'Wikipedia Page Edit': ('Ediciones en Wikipedia', ''),
    'Email Address': ('Correos', ''), 'Email Address - Generic': ('Correos', ''), 'Leak Site URL': ('Filtraciones', ''),
    'Hacked Email Address': ('Filtraciones', ''), 'Disposable Email Address': ('Filtraciones', 'Correo desechable: '),
    'Telecommunications Provider': ('Datos del número', 'Operador: '),
    'Internet Name': ('Subdominios', ''), 'IP Address': ('IPs', ''), 'IPv6 Address': ('IPs', ''),
    'Name Server (DNS NS Records)': ('DNS y alojamiento', 'Servidor DNS: '),
    'Email Gateway (DNS MX Records)': ('DNS y alojamiento', 'Servidor de correo: '),
    'DNS TXT Record': ('DNS y alojamiento', 'TXT: '), 'Hosting Provider': ('DNS y alojamiento', 'Alojamiento: '),
    'Web Server': ('DNS y alojamiento', 'Servidor web: '), 'Domain Registrar': ('Registro del dominio', 'Registrador: '),
    'Co-Hosted Site': ('Otros sitios en el mismo servidor', ''), 'BGP AS Membership': ('Redes (ASN)', 'AS'),
    'Netblock Membership': ('Redes (ASN)', ''),
}


def spiderfoot(kind):
    def engine(q, run):
        target = f'"{q}"' if kind == 'usuario' else q
        cache = HOME / 'cache-spiderfoot'
        cache.mkdir(exist_ok=True)
        env = {'SPIDERFOOT_DATA': str(run.tmp), 'SPIDERFOOT_LOGS': str(run.tmp), 'SPIDERFOOT_CACHE': str(cache)}
        for _ in range(3):
            started = False
            for line in run('spiderfoot', '-s', target, '-m', SPIDERFOOT_MODULES[kind], '-o', 'tab', '-H', '-n', '-q', env=env):
                started = started or line.startswith('SpiderFoot UI')
                yield from _spiderfoot_row(line)
            if started:
                return
        raise ToolError('No pudo arrancar porque la red no respondió. Se puede reintentar en unos minutos.')
    return engine


def _spiderfoot_row(line):
    source, _, rest = line.partition('\t')
    type_, _, data = (part.strip() for part in rest.partition('\t'))
    if not source.startswith('sfp_') or not data:
        return
    according = {'Según': source.strip()[4:]}
    if type_ == 'PGP Public Key':
        yield found('Claves PGP', 'Tiene una clave PGP pública', **according)
    elif type_ == 'Domain Whois':
        for label, field in (('Creado', 'Creation Date'), ('Actualizado', 'Updated Date'), ('Vence', 'Registry Expiry Date')):
            if m := re.search(rf'{field}: (\d{{4}}-\d\d-\d\d)', data):
                yield found('Registro del dominio', f'{label}: {m[1]}')
    elif type_ in SPIDERFOOT_GROUPS:
        group, prefix = SPIDERFOOT_GROUPS[type_]
        link = re.search(r'https?://[^\s<]+', data)
        yield found(group, prefix + data[:300], link and link[0], **according)


HARVESTER_SOURCES = ['certspotter', 'duckduckgo', 'hackertarget', 'hudsonrock', 'otx', 'rapiddns', 'subdomaincenter', 'thc',
                     'urlscan', 'waybackarchive', 'yahoo']


def theharvester(q, run):
    sources, proxy = HARVESTER_SOURCES, []
    if TOR.hidden:
        sources, proxy = [s for s in sources if s != 'thc'], ['-p']
        (HOME / '.theHarvester').mkdir(parents=True, exist_ok=True)
        tunnel = TOR.env(run.tmp.name)['HTTPS_PROXY'].removeprefix('http://')
        (HOME / '.theHarvester/proxies.yaml').write_text(f'http:\n    - {tunnel}\nsocks5:\n')
    for _ in run('theharvester', '-d', q, '-q', '-b', ','.join(sources), '-f', run.tmp / 'harvester', *proxy):
        pass
    try:
        report = json.loads((run.tmp / 'harvester.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ToolError('No entregó su informe.') from None
    for host in report.get('hosts', []):
        name, _, ip = host.partition(':')
        yield found('Subdominios', name.lstrip('*.').lower(), IP=ip)
    for group, key in (('Correos', 'emails'), ('IPs', 'ips'), ('Redes (ASN)', 'asns'), ('Páginas de interés', 'interesting_urls')):
        for value in report.get(key, []):
            yield found(group, value, value if key == 'interesting_urls' else None)


def crtsh(q, run):
    names = {n.strip().lower().lstrip('*.') for row in fetch_json(f'https://crt.sh/?q=%25.{q}&output=json', tries=4) or []
             for n in row['name_value'].split('\n') if ' ' not in n}
    for name in sorted(names):
        yield found('Correos' if '@' in name else 'Subdominios', name)


def shodan(q, run):
    try:
        ips = [q] if re.fullmatch(r'[\d.]+|.*:.*', q) else sorted(set(socket.gethostbyname_ex(q)[2]))
    except OSError:
        raise ToolError('Ese dominio no apunta a ninguna IP.') from None
    for ip in ips[:5]:
        info = fetch_json(f'https://internetdb.shodan.io/{ip}', tries=2, absent=404) or {}
        yield found('IPs', ip, f'https://www.shodan.io/host/{ip}', Nombres=', '.join(info.get('hostnames', [])[:6]),
                    Etiquetas=', '.join(info.get('tags', [])))
        for port in info.get('ports', []):
            yield found('Puertos abiertos', f'{ip}:{port}')
        for cve in info.get('vulns', []):
            yield found('Vulnerabilidades posibles', cve, f'https://nvd.nist.gov/vuln/detail/{cve}', IP=ip)


NETLAS_DAILY = 10
SEVERITY = {'CRITICAL': 'crítica', 'HIGH': 'alta', 'MEDIUM': 'media', 'LOW': 'baja'}


def netlas(q, run):
    today = datetime.now().strftime('%Y-%m-%d')
    day, used = guardado.setting('netlas', [today, 0])
    used = used if day == today else 0
    if used >= NETLAS_DAILY:
        raise ToolError(f'Netlas permite {NETLAS_DAILY} consultas al día sin cuenta y ya se usaron. Mañana vuelve a funcionar.')
    guardado.set_setting('netlas', [today, used + 1])
    info = fetch_json(f'https://app.netlas.io/api/host/{q}/', tries=2, absent=404) or {}
    for ip in [info['ip']] if 'ip' in info else (info.get('dns') or {}).get('a', [])[:5]:
        yield found('IPs', ip, Nombres=', '.join((info.get('ptr') or [])[:6]),
                    Organización=info.get('organization'))
    for port in info.get('ports') or []:
        yield found('Puertos abiertos', f'{q}:{port["port"]}', Servicio=port.get('protocol'))
    for program in info.get('software') or []:
        for cve in program.get('cve') or []:
            yield found('Vulnerabilidades posibles', cve['name'], f'https://nvd.nist.gov/vuln/detail/{cve["name"]}',
                        Programa=cve.get('match_product'), Gravedad=SEVERITY.get(cve.get('severity')))


def wayback(q, run):
    rows = fetch_json('https://web.archive.org/cdx/search/cdx?output=json&fl=timestamp,original&filter=statuscode:200'
                      '&collapse=timestamp:4&url=' + quote(q, safe=''), tries=3) or []
    for stamp, original in rows[1:]:
        yield found('Copias guardadas (la primera de cada año)', f'{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}',
                    f'https://web.archive.org/web/{stamp}/{original}')


PHOTO_LABELS = {
    'Make': 'Marca de la cámara', 'Model': 'Modelo', 'LensModel': 'Lente', 'SerialNumber': 'Número de serie',
    'OwnerName': 'Dueño de la cámara', 'DateTimeOriginal': 'Fecha de la foto', 'CreateDate': 'Fecha de creación',
    'ModifyDate': 'Última modificación', 'Software': 'Programa', 'CreatorTool': 'Programa', 'Producer': 'Programa',
    'Artist': 'Autor', 'Creator': 'Autor', 'Author': 'Autor', 'Copyright': 'Derechos', 'Title': 'Título',
    'ImageDescription': 'Descripción', 'UserComment': 'Comentario', 'Comment': 'Comentario',
    'PDF:Creator': 'Programa', 'LastModifiedBy': 'Modificado por', 'Company': 'Empresa',
}


def exiftool(path, run):
    tags = json.loads('\n'.join(run('exiftool', '-json', '-G1', '-a', '-c', '%+.6f', '-d', '%Y-%m-%d %H:%M:%S',
                                    '--System:all', '--ExifTool:all', path)))[0]
    place = COORDS.fullmatch(str(tags.get('Composite:GPSPosition', '')))
    if place:
        for link in links('lugar', f'{float(place[1])}, {float(place[2])}'):
            yield found('Dónde se tomó', f'Ver en {link["texto"]}', link['url'], Coordenadas=f'{float(place[1])}, {float(place[2])}')
    for tag, value in tags.items():
        label = PHOTO_LABELS.get(tag) or PHOTO_LABELS.get(tag.split(':')[-1])
        if label and value != '':
            yield found('Lo más revelador', f'{label}: {value}')
    for tag, value in tags.items():
        if tag != 'SourceFile':
            yield found('Todos los metadatos', f'{tag}: {value}')


def open_spiderfoot():
    def up():
        with socket.socket() as s:
            s.settimeout(.5)
            return s.connect_ex(('127.0.0.1', SPIDERFOOT_PORT)) == 0
    if not up():
        p = launch('spiderfoot', '-l', f'127.0.0.1:{SPIDERFOOT_PORT}', who='spiderfoot', cwd=TOOLS / 'spiderfoot/src',
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        for _ in range(60):
            if up() or p.poll() is not None:
                break
            time.sleep(.5)
        if not up():
            raise ToolError('SpiderFoot no arrancó.')
    open_urls([f'http://127.0.0.1:{SPIDERFOOT_PORT}/'])


def open_recon():
    launch('recon-ng', RECON / 'recon-ng', '--no-analytics', who='recon', cwd=HOME, creationflags=subprocess.CREATE_NEW_CONSOLE)


def google(query):
    return 'https://www.google.com/search?q=' + quote(query, safe='{}')


DOCS = '(filetype:pdf OR filetype:docx OR filetype:xlsx OR filetype:csv)'
CATALOG = [
    dict(id='sherlock', nombre='Sherlock', categoria='Usuarios y personas', programa='sherlock',
         hace='Busca el nombre de usuario en más de 500 sitios y redes.', sitio='https://github.com/sherlock-project/sherlock',
         motores={'usuario': sherlock}),
    dict(id='maigret', nombre='Maigret', categoria='Usuarios y personas', programa='maigret',
         hace='Revisa los 500 sitios más populares y saca datos del perfil: nombre, biografía, seguidores.',
         sitio='https://github.com/soxoj/maigret', motores={'usuario': maigret}),
    dict(id='whatsmyname', nombre='WhatsMyName', categoria='Usuarios y personas', programa='recon-ng',
         hace='Comprueba el usuario en la lista de casi 700 sitios de WhatsMyName, con el motor de Recon-ng.',
         sitio='https://whatsmyname.app', motores={'usuario': whatsmyname}),
    dict(id='holehe', nombre='Holehe', categoria='Correos', programa='holehe',
         hace='Dice en cuáles de unos 120 sitios está registrado el correo.', sitio='https://github.com/megadose/holehe',
         motores={'correo': holehe}),
    dict(id='user-scanner', nombre='User Scanner', categoria='Correos', programa='user-scanner',
         hace='Dice en cuáles de otros 44 sitios está registrado el correo, como Dropbox o Pinterest.',
         sitio='https://github.com/kaifcodec/user-scanner', motores={'correo': user_scanner}),
    dict(id='hibp', nombre='Have I Been Pwned', categoria='Correos',
         hace='Revisa si el correo apareció en filtraciones de datos. Puede pedir una comprobación contra robots.', sin_tor='XposedOrNot',
         sitio='https://haveibeenpwned.com', enlaces={'correo': [('Ver filtraciones', 'https://haveibeenpwned.com/account/{q}')]}),
    dict(id='xposedornot', nombre='XposedOrNot', categoria='Correos',
         hace='Dice en qué filtraciones de datos salió el correo: de qué sitio, cuándo y qué datos.', sitio='https://xposedornot.com',
         motores={'correo': xposedornot}),
    dict(id='github', nombre='GitHub', categoria='Correos', hace='Encuentra la cuenta que publicó código con ese correo.',
         sitio='https://github.com', motores={'correo': github}),
    dict(id='theharvester', nombre='theHarvester', categoria='Correos', programa='theharvester',
         hace='Reúne correos, subdominios e IPs de una organización en 11 fuentes públicas. Es la más lenta.',
         sitio='https://github.com/laramies/theHarvester', motores={'dominio': theharvester}),
    dict(id='crtsh', nombre='crt.sh', categoria='Dominios e infraestructura',
         hace='Encuentra subdominios en los certificados SSL públicos.', sitio='https://crt.sh', motores={'dominio': crtsh}),
    dict(id='dnsdumpster', nombre='DNSDumpster', categoria='Dominios e infraestructura',
         hace='Mapa de DNS. No acepta el dato en el enlace: se copia solo y se pega con Ctrl+V.',
         sitio='https://dnsdumpster.com', enlaces={'dominio': [('Abrir y pegar', 'https://dnsdumpster.com/')]}),
    dict(id='shodan', nombre='Shodan', categoria='Dominios e infraestructura',
         hace='Puertos abiertos y vulnerabilidades conocidas del servidor. No necesita cuenta.', sitio='https://www.shodan.io',
         motores={'dominio': shodan, 'ip': shodan}, sin_tor='Netlas',
         enlaces={'dominio': [('Registros DNS', 'https://www.shodan.io/domain/{q}')], 'ip': [('Ficha completa', 'https://www.shodan.io/host/{q}')]}),
    dict(id='netlas', nombre='Netlas', categoria='Dominios e infraestructura',
         hace='Puertos abiertos y vulnerabilidades conocidas, como Shodan. Sin cuenta permite 10 consultas al día.',
         sitio='https://netlas.io', motores={'dominio': netlas, 'ip': netlas}),
    dict(id='censys', nombre='Censys', categoria='Dominios e infraestructura',
         hace='Alternativa a Shodan, muy detallada.', sitio='https://platform.censys.io',
         enlaces={'dominio': [('Buscar servidores', 'https://platform.censys.io/search?q=host.dns.names%3A%22{q}%22')],
                  'ip': [('Ver servidor', 'https://platform.censys.io/hosts/{q}')]}),
    dict(id='wappalyzer', nombre='Wappalyzer', categoria='Dominios e infraestructura',
         hace='Tecnologías con las que está hecho un sitio. Pide una cuenta gratuita para ver el informe.',
         sitio='https://www.wappalyzer.com',
         enlaces=dict.fromkeys(('dominio', 'pagina'), [('Ver tecnologías', 'https://workspace.wappalyzer.com/lookup?website={q}')])),
    dict(id='inversa', nombre='Búsqueda inversa de imágenes', categoria='Imágenes y geolocalización',
         hace='Busca de dónde salió una foto o dónde más aparece.', sitio='https://tineye.com',
         enlaces={'imagen': [('Google Lens', 'https://lens.google.com/uploadbyurl?url={q}'),
                             ('Yandex', 'https://yandex.com/images/search?rpt=imageview&url={q}'),
                             ('TinEye', 'https://tineye.com/search?url={q}')],
                  'archivo': [('Google', 'https://images.google.com/'), ('Yandex', 'https://yandex.com/images/'),
                              ('TinEye', 'https://tineye.com/')]}),
    dict(id='exiftool', nombre='ExifTool', categoria='Imágenes y geolocalización', programa='exiftool',
         hace='Lee los datos ocultos del archivo: fecha, cámara, programa y a veces el lugar exacto.', sitio='https://exiftool.org',
         motores={'archivo': exiftool}),
    dict(id='copernicus', nombre='Sentinel Hub (Copernicus)', categoria='Imágenes y geolocalización',
         hace='Imágenes de satélite por fecha. EO Browser cerró y ahora es Copernicus Browser. Necesita coordenadas.',
         sitio='https://browser.dataspace.copernicus.eu',
         enlaces={'lugar': [('Copernicus', 'https://browser.dataspace.copernicus.eu/?zoom=14&lat={lat}&lng={lng}')]}),
    dict(id='earth', nombre='Google Earth', categoria='Imágenes y geolocalización',
         hace='Vista satelital e histórica de cualquier lugar.', sitio='https://earth.google.com/web/',
         enlaces={'lugar': [('Google Earth', 'https://earth.google.com/web/search/{q}')]}),
    dict(id='wayback', nombre='Wayback Machine', categoria='Archivo web',
         hace='Versiones antiguas de una página, aunque ya no exista.', sitio='https://web.archive.org',
         motores={'pagina': wayback, 'dominio': wayback},
         enlaces={'pagina': [('Ver calendario', 'https://web.archive.org/web/*/{q}')]}),
    dict(id='dorks', nombre='Google Dorks', categoria='Archivo web',
         hace='Búsquedas avanzadas en Google ya escritas para cada dato.', sitio='https://www.google.com',
         enlaces={'usuario': [('Menciones exactas', google('"{q}"')), ('En redes', google(
                      '"{q}" (site:instagram.com OR site:facebook.com OR site:x.com OR site:tiktok.com OR site:linkedin.com)')),
                      ('En documentos', google('"{q}" ' + DOCS))],
                  'correo': [('Menciones exactas', google('"{q}"')), ('En documentos', google('"{q}" ' + DOCS)),
                             ('En textos filtrados', google('"{q}" (site:pastebin.com OR site:ghostbin.com OR site:rentry.co)'))],
                  'telefono': [('Menciones exactas', google('"{q}"'))],
                  'dominio': [('Páginas indexadas', google('site:{q}')), ('Documentos', google('site:{q} ' + DOCS)),
                              ('Carpetas abiertas', google('site:{q} intitle:"index of"')), ('Correos', google('"@{q}"'))],
                  'google': [('Buscar en Google', google('{q}'))]}),
    dict(id='flightradar', nombre='Flightradar24', categoria='Transporte', hace='Rastreo de vuelos en tiempo real.',
         sitio='https://www.flightradar24.com',
         enlaces={'vuelo': [('Como número de vuelo', 'https://www.flightradar24.com/data/flights/{q}'),
                            ('Como matrícula', 'https://www.flightradar24.com/data/aircraft/{q}')]}),
    dict(id='marinetraffic', nombre='MarineTraffic', categoria='Transporte',
         hace='Rastreo de barcos. Con IMO o MMSI abre su ficha; con el nombre, el mapa para pegarlo en el buscador.',
         sitio='https://www.marinetraffic.com', enlaces={'barco': [('Ver barco', 'https://www.marinetraffic.com/en/ais/{barco}')]}),
    dict(id='phoneinfoga', nombre='PhoneInfoga', categoria='Teléfonos', programa='phoneinfoga',
         hace='País y formatos del número, y búsquedas listas para ver dónde está publicado. No revela el dueño.',
         sitio='https://github.com/sundowndev/phoneinfoga', motores={'telefono': phoneinfoga}),
    dict(id='spiderfoot', nombre='SpiderFoot', categoria='Marcos y automatización', programa='spiderfoot',
         hace='Se consultan diferentes fuentes públicas a la vez, según el dato.', sitio='https://github.com/smicallef/spiderfoot',
         motores={kind: spiderfoot(kind) for kind in SPIDERFOOT_MODULES}, lanzar=('Abrir su interfaz completa', open_spiderfoot)),
    dict(id='recon-ng', nombre='Recon-ng', categoria='Marcos y automatización', programa='recon-ng',
         hace='Contactos publicados en el registro WHOIS. También es el motor de WhatsMyName.',
         sitio='https://github.com/lanmaster53/recon-ng', motores={'dominio': whois_contacts}, lanzar=('Abrir su consola', open_recon)),
    dict(id='maltego', nombre='Maltego', categoria='Marcos y automatización',
         hace='Dibuja relaciones entre personas, dominios y correos. Es un programa aparte: se descarga y pide cuenta.',
         sitio='https://www.maltego.com/downloads/'),
    dict(id='osintframework', nombre='OSINT Framework', categoria='Marcos y automatización',
         hace='Directorio visual con cientos de herramientas más.', sitio='https://osintframework.com'),
]


def links(kind, value):
    ship = {7: 'imo', 9: 'mmsi'}.get(len(value)) if value.isdigit() else None
    fields = {'q': quote(value, safe=''), 'barco': f'details/ships/{ship}:{value}' if ship else 'home/'}
    if place := COORDS.fullmatch(value):
        fields['lat'], fields['lng'] = place.groups()
    out = []
    for tool in CATALOG:
        if TOR.hidden and 'sin_tor' in tool:
            continue
        for i, (text, template) in enumerate(tool.get('enlaces', {}).get(kind, [])):
            try:
                url = template.format(**fields)
            except KeyError:
                continue
            out.append({'id': f'{tool["id"]}:{i}', 'texto': text, 'url': url,
                        'copiar': fields['q'] not in url and '{lat}' not in template})
    return out


def public_catalog():
    return [{'id': t['id'], 'nombre': t['nombre'], 'categoria': t['categoria'], 'hace': t['hace'], 'sitio': t['sitio'],
             'instalada': 'programa' not in t or all(p.exists() for p in (TOOLS / t['programa'], PROGRAMS[t['programa']][0])),
             'sin_tor': t.get('sin_tor'), 'motores': list(t.get('motores', {})),
             'enlaces': {kind: [{'id': f'{t["id"]}:{i}', 'texto': text} for i, (text, _) in enumerate(rows)]
                         for kind, rows in t.get('enlaces', {}).items()},
             'lanzar': t['lanzar'][0] if 'lanzar' in t else None} for t in CATALOG]


FILES = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/guardado.js': ('guardado.js', 'text/javascript'),
         '/style.css': ('style.css', 'text/css')}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class Server(ThreadingHTTPServer):
    allow_reuse_address = False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def trusted(self):
        port, page = self.server.server_port, self.command == 'GET' and not self.path.startswith('/api/')
        if (self.headers.get('Host') in (f'127.0.0.1:{port}', f'localhost:{port}') and (page or self.headers.get('X-Panel') == '1')
                and (page or self.path in ('/api/estado', '/api/entrar') or not guardado.locked())):
            return True
        self.rfile.read(min(self.length(), 1 << 16))
        self.send_error(403)
        return False

    def length(self):
        return int(self.headers.get('Content-Length') or 0)

    def reply(self, status, body, kind='application/json'):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in (('Content-Type', f'{kind}; charset=utf-8'), ('Content-Length', str(len(body))),
                            ('Cache-Control', 'no-store'), ('Content-Security-Policy', CSP), ('X-Content-Type-Options', 'nosniff')):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.trusted():
            return
        read = {'/api/catalogo': public_catalog, '/api/estado': state, '/api/historial': guardado.history,
                '/api/fichas': guardado.people}.get(self.path)
        if read:
            return self.reply(200, read())
        if self.path not in FILES:
            return self.send_error(404)
        name, kind = FILES[self.path]
        self.reply(200, (ROOT / name).read_bytes(), kind)

    def do_POST(self):
        if not self.trusted():
            return
        try:
            if self.path == '/api/imagen':
                return self.image()
            if self.path != '/api/buscar' and self.path not in ACTIONS:
                return self.send_error(404)
            data = json.loads(self.rfile.read(min(self.length(), 1 << 20)))
            if self.path == '/api/buscar':
                return self.search(data)
            self.reply(200, ACTIONS[self.path](data))
        except (ValueError, KeyError, ToolError, sqlite3.Error) as e:
            self.reply(400, {'error': str(e)})

    def search(self, data):
        kind = data['tipo']
        value = clean(kind, data['valor'])
        require_tor()
        engines = {t['id']: t['motores'][kind] for t in CATALOG if t['id'] in data['herramientas'] and kind in t.get('motores', {})
                   and not (TOR.hidden and t.get('sin_tor'))}
        if not engines:
            raise ValueError('Ninguna de las herramientas marcadas acepta la red Tor. Solo funcionan con «Ocultar mi IP» apagado.')
        self.stream(kind, value, engines)

    def image(self):
        left = self.length()
        if not 0 < left <= 200 << 20:
            raise ValueError('El archivo está vacío o pesa más de 200 MB.')
        with scratch() as tmp:
            path = Path(tmp) / 'imagen'
            with path.open('wb') as out:
                while left:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise ValueError('El archivo no llegó completo.')
                    out.write(chunk)
                    left -= len(chunk)
            name = unquote(self.headers.get('X-Nombre', ''))[:200] or 'Archivo'
            self.stream('archivo', name, {'exiftool': lambda q, run: exiftool(path, run)})

    def stream(self, kind, value, engines):
        number = guardado.start(kind, value, TOR.hidden)
        search, complete = Search(engines, value), False
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-ndjson')
            self.end_headers()
            self.wfile.write(json.dumps({'tipo': 'inicio', 'id': number, 'valor': value}).encode() + b'\n')
            for event in search:
                self.wfile.write(event.encode() + b'\n')
            complete = not search.stopped
        except ConnectionError:
            pass
        finally:
            search.cancel()
            guardado.finish(number, complete, search.ends, list(search.found.values()))


def find_links(data):
    value = clean(data['tipo'], data['valor'])
    guardado.visit(data['tipo'], value, TOR.hidden)
    return {'valor': value, 'enlaces': links(data['tipo'], value)}


def open_links(data):
    if any(urlsplit(url).scheme not in ('http', 'https') for url in data['urls']):
        raise ValueError('Solo se abren direcciones web.')
    open_urls(data['urls'])


ACTIONS = {
    '/api/enlaces': find_links,
    '/api/abrir': open_links,
    '/api/lanzar': lambda d: next(t['lanzar'][1] for t in CATALOG if t['id'] == d['id'] and 'lanzar' in t)(),
    '/api/ocultar': lambda d: set_hidden(d['activo']),
    '/api/mi-ip': lambda d: visible_ip(),
    '/api/limpiar': lambda d: {'cache': clear_cache, 'historial': guardado.clear_history}[d['que']](),
    '/api/busqueda': lambda d: guardado.search(d['id']),
    '/api/guardar': lambda d: guardado.keep(d['id'], d['guardada']),
    '/api/olvidar': lambda d: guardado.forget(d['id']),
    '/api/ficha': lambda d: guardado.save_person(d['id'], d['nombre'], d['notas']),
    '/api/ficha/borrar': lambda d: guardado.delete_person(d['id']),
    '/api/dato': lambda d: guardado.add_fact(**{k: d[k] for k in ('persona', 'tipo', 'valor', 'url', 'detalles', 'origen')}),
    '/api/dato/estado': lambda d: guardado.update_fact(d['id'], d['estado'], d['nota']),
    '/api/dato/borrar': lambda d: guardado.delete_fact(d['id']),
    '/api/entrar': lambda d: enter(d['clave']),
    '/api/clave': lambda d: guardado.protect(d['actual'], d['nueva']),
}


CHROME = [(base, 'Google/Chrome/Application/chrome.exe') for base in ('ProgramFiles', 'LOCALAPPDATA')]
EDGE = ('ProgramFiles(x86)', 'Microsoft/Edge/Application/msedge.exe')


def browser(profile, *args, programs=(*CHROME, EDGE)):
    for base, path in programs:
        program = Path(os.environ.get(base, '')) / path
        if program.exists():
            return subprocess.Popen([str(program), f'--user-data-dir={HOME / profile}', '--no-first-run', '--no-default-browser-check',
                                     '--disable-sync', '--disable-background-networking', '--disable-component-update',
                                     '--disable-features=msImplicitSignin,MediaRouter,OptimizationGuideModelDownloading,OptimizationHints',
                                     '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1', '--test-type', *args],
                                    env={k: v for k, v in os.environ.items() if k != '__COMPAT_LAYER'})
    raise ToolError('No se encontró Chrome ni Edge, y OSINT Search necesita uno de los dos.' if EDGE in programs else
                    'Con la IP oculta, los enlaces solo se abren con Google Chrome, y no está instalado: Edge puede mostrar la IP real '
                    'aunque salga por Tor. Hay que instalar Chrome o apagar «Ocultar mi IP».')


def open_window():
    return browser('ventana', '--proxy-server=127.0.0.1:9', '--incognito', '--inprivate', f'--app=http://127.0.0.1:{PORT}/',
                   '--window-size=1240,880')


def open_urls(urls):
    with SWITCH:
        require_tor()
        if TOR.hidden:
            RUNNING.add(browser('privada', *TOR.browser_flags(HOME / 'privada'), *urls, programs=CHROME))
            return
        for url in urls:
            webbrowser.open(url)


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    try:
        server = Server(('127.0.0.1', PORT), Handler)
    except OSError:
        return open_window()
    stop_all()
    if not guardado.locked():
        resume()
    try:
        if '--servidor' in sys.argv:
            print(f'OSINT Search en http://127.0.0.1:{PORT}/  (Ctrl+C para terminar)', flush=True)
            server.serve_forever()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        open_window().wait()
    except KeyboardInterrupt:
        pass
    finally:
        stop_all()
        TOR.stop()


if __name__ == '__main__':
    try:
        main()
    except ToolError as e:
        ctypes.windll.user32.MessageBoxW(None, str(e), 'OSINT Search', 0x10)
