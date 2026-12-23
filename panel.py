import ctypes
import gzip
import hashlib
import html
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
import unicodedata
import urllib.error
import urllib.request
import webbrowser
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache, wraps
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue
from typing import NamedTuple
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

import guardado
import padron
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
HOLEHE = ('amazon anydo archive armurerieauxerre axonaut blip bodybuilding caringbridge codepen coroflot devrant diigo docker dominosfr '
          'envato fanpop flickr gravatar hubspot insightly laposte lastpass mybb naturabuy office365 parler plurk protonmail quora replit '
          'spotify sporcle taringa teamtreehouse tellonym twitter wattpad wordpress xnxx xvideos zoho').split()
PROGRAMS = {
    'sherlock': [PY311, '-m', 'sherlock_project'],
    'maigret': [PY311, '-m', 'maigret'],
    'socid': [PY311, ROOT / 'perfil.py'],
    'holehe': [PY311, '-c', 'from holehe import core; every = core.get_functions; '
               f'core.get_functions = lambda *args: [f for f in every(*args) if f.__name__ in {HOLEHE}]; core.main()'],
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
    'perfil': 'Falta el enlace del perfil, por ejemplo https://www.instagram.com/juan.perez99. El de una publicación no sirve.',
    'correo': 'El correo va completo, por ejemplo nombre@ejemplo.com.',
    'telefono': 'El número va con su código de país, por ejemplo +52 55 1234 5678.',
    'dominio': 'El dominio va solo, por ejemplo ejemplo.com.',
    'ip': 'Tiene que ser una IP pública, por ejemplo 1.1.1.1. Las de una red local (192.168…) no se ven desde internet.',
    'pagina': 'Falta la dirección de la página, por ejemplo ejemplo.com/noticia.',
    'imagen': 'Falta la dirección web de la imagen, que empieza por https://.',
    **dict.fromkeys(('nombre', 'lugar', 'vuelo', 'barco', 'google', 'archivo'), 'Falta escribir qué buscar.'),
}


MOVED = ((r'(?:.+\.)?(?:facebook|fb)\.com', 'www.facebook.com'), (r'(?:.+\.)?(?:twitter|x)\.com', 'x.com'),
         (r'(?:.+\.)?instagram\.com', 'www.instagram.com'), (r'(?:.+\.)?threads\.(?:net|com)', 'www.threads.com'))
OWN_ADDRESS = re.compile(r'(?!www\.|m\.)([\w-]+)\.(?:tumblr|substack|medium|blogspot|wordpress|bandcamp|deviantart)\.com')
BEFORE_USER = set('in user users u add people photos profile profiles id c s company author channel'.split())
NOT_A_USER = set('p reel reels tv explore stories popular groups public events watch pages photo photo.php permalink.php story.php media marketplace '
                 'hashtag share sharer sharer.php tag tags discover i home search intent status video videos login help playlist results shorts live '
                 'about legal privacy directory topics music'.split())


def account(url):
    parts = urlsplit(url)
    host, steps = parts.hostname or '', [step for step in parts.path.split('/') if step]
    if parts.scheme not in ('http', 'https') or not re.fullmatch(r'(?:[\w-]+\.)+[a-z][\w-]*', host) or re.search(r'\s', url):
        return '', ''
    if m := OWN_ADDRESS.fullmatch(host):
        return m[1], f'https://{host}'
    host = next((new for old, new in MOVED if re.fullmatch(old, host)), host)
    if host == 'www.facebook.com' and (m := re.match(r'/profile\.php\?(?:.*&)?id=(\d+)|/(?:p|people)/[^?]*?(\d{6,})', f'{parts.path}?{parts.query}')):
        return '', f'https://{host}/profile.php?id={m[1] or m[2]}'
    if not steps or steps[0].lower() in NOT_A_USER:
        return '', ''
    steps = steps[:2 if steps[0].lower() in BEFORE_USER else 1]
    user = unquote(steps[-1]).lstrip('@').partition('@')[0]
    return '' if steps[0] == 'channel' or user.isdigit() else user, f'https://{host}/{quote("/".join(steps), safe="/%@+~:=,")}'


def tidy(text):
    return ' '.join(re.sub(r'[",]', ' ', str(text)).split())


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
        elif kind == 'perfil':
            v = account(v if '://' in v else 'https://' + v)[1]
            ok = bool(v)
        else:
            v = tidy(v) if kind == 'nombre' else v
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
    packages = str(TOOLS / {'socid': 'maigret'}.get(tool, tool) / 'paquetes')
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


def enter(password):
    guardado.unlock(password)
    TOR.start()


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


def require_idle():
    if any(not s.stopped for s in SEARCHES):
        raise ValueError('Hay una búsqueda en curso. Hay que esperar a que termine o detenerla.')


def clear_cache():
    require_idle()

    def size():
        return sum(f.stat().st_size for f in HOME.rglob('*') if f.is_file())
    before = size()
    purge()
    shutil.rmtree(HOME / 'cache-spiderfoot', ignore_errors=True)
    return max(0, before - size())


class Area(NamedTuple):
    country: str = ''
    names: tuple = ()
    place: str = ''

    @property
    def words(self):
        return self.names or tuple(filter(None, (self.place,)))

    def label(self, name):
        return ', '.join(filter(None, (name, self.place, *self.names[:1])))


def where(data):
    code = data.get('pais') or ''
    if code and not re.fullmatch('[A-Z]{2}', code):
        raise ValueError('País desconocido.')
    return Area(code, tuple(tidy(name)[:80] for name in data.get('nombres') or ()), tidy(data.get('lugar') or '')[:80])


NATIONAL = set('cn cz de fr gr hu il it jp kr nl pl ru se tr ua vn'.split())


@lru_cache(None)
def national_sites():
    try:
        sites = json.loads((TOOLS / 'maigret/paquetes/maigret/resources/data.json').read_text('utf-8'))['sites']
    except OSError:
        return {}
    known = {}
    for site in sites.values():
        host = (urlsplit(site.get('urlMain') or '').hostname or '').removeprefix('www.')
        codes = [tag.upper() for tag in site.get('tags', []) if tag in NATIONAL or len(tag) == 2 and tag not in ('in', 'us') and host.endswith('.' + tag)]
        if codes:
            known[host] = codes
    return known


def countries(url):
    host = urlsplit(url or '').hostname or ''
    while '.' in host:
        if host in national_sites():
            return national_sites()[host]
        host = host.partition('.')[2]
    return []


def found(group, title, url=None, key=None, false=False, countries=(), **data):
    return {'grupo': group, 'titulo': title, 'url': url, 'clave': key or title.lower(), 'falso': false,
            'paises': [code for code in countries if code], 'datos': {k: str(v) for k, v in data.items() if v}}


def profile(site, url, user, who=None, **data):
    host = urlsplit(url).hostname or url
    key = re.sub(rf'^(www|m|{re.escape(user.lower())}|{DECOY})\.', '', host)
    return found('Perfiles', site, url, key=key, false=who == DECOY, **data)


def mails(text):
    every = re.findall(r'(?<![\w.@+-])[\w.+-]+@(?:[\w-]+\.)+[a-z]{2,}', text.lower())
    return [mail for mail in dict.fromkeys(every) if not re.search(r'no-?reply|\.(?:local|localdomain|lan|internal|invalid|png|jpg)$', mail)]


class Search:
    def __init__(self, engines, value, area=Area()):
        self.events, self.items, self.procs = Queue(), {}, set()
        self.area, self.found, self.ends = area, {}, []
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
                    for mail in () if f['falso'] else mails(' '.join(f['datos'].values())):
                        if mail != str(value).lower():
                            total += self._add(tool, found('Correos', mail, f['url'], **{'Publicado en': f['titulo']}))
            except ToolError as e:
                error = str(e)
            except Exception as e:
                error = f'Respuesta inesperada ({type(e).__name__}: {e})'
        end = {'tipo': 'fin', 'herramienta': tool, 'total': total, 'error': error, 'sin_respuesta': run.missed, 'aviso': run.notice,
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
            item = self.items.setdefault(key, {'titulo': f['titulo'], 'urls': [], 'datos': {}, 'por': [], 'falsos': [], 'paises': set()})
            who = item['falsos' if f['falso'] else 'por']
            new = tool not in who
            if new:
                who.append(tool)
            if not f['falso']:
                if f['url'] and f['url'] not in item['urls']:
                    item['urls'].append(f['url'])
                item['datos'] = {**f['datos'], **item['datos']}
                item['paises'].update(f['paises'], countries(f['url']))
            if item['por']:
                sure = [t for t in item['por'] if t not in item['falsos']]
                self.found[key] = {'tipo': 'hallazgo', 'id': key, 'grupo': f['grupo'], 'titulo': item['titulo'],
                                   'urls': item['urls'], 'datos': item['datos'], 'por': sure or item['por'], 'dudoso': not sure,
                                   'paises': sorted(item['paises'])}
                self.events.put(json.dumps(self.found[key]))
            return new and not f['falso']


class Runner:
    def __init__(self, search, tmp, log):
        self.search, self.area, self.tmp, self.log = search, search.area, tmp, log
        self.missed, self.notice = 0, ''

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


def text(answer):
    return answer.read().decode('utf-8', 'replace')


def fetch_json(url, tries=1, absent=None, read=json.load, body=None, accept='application/json'):
    require_tor()
    hidden = TOR.hidden
    for left in reversed(range(tries)):
        if TOR.hidden != hidden:
            raise ToolError('Detenida.')
        request = urllib.request.Request(url, body, {'User-Agent': 'Mozilla/5.0 (compatible)', 'Accept': accept,
                                                     **({'Content-Type': 'application/json'} if body else {})})
        try:
            with opener(hidden).open(request, timeout=60) as r:
                return read(gzip.open(r) if r.headers.get('Content-Encoding') == 'gzip' else r)
        except urllib.error.HTTPError as e:
            if e.code == absent:
                return None
            refused = e.code in (403, 429)
            problem = (f'El sitio rechazó la conexión ({e.code}), algo habitual con la red Tor.' if hidden and refused
                       else f'El sitio respondió con un error ({e.code}).')
            if refused:
                break
        except (OSError, EOFError, ValueError, http.client.HTTPException):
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
    'website': 'Página web', 'blog_url': 'Página web', 'external_url': 'Página web', 'email': 'Correo', 'business_email': 'Correo de trabajo',
    'city': 'Ciudad', 'state': 'Provincia o estado', 'occupation': 'Ocupación', 'organization': 'Organización', 'school': 'Estudios',
    'language': 'Idioma', 'birthday': 'Cumpleaños', 'interests': 'Intereses', 'keywords': 'Palabras clave', 'description': 'Descripción',
    'heart_count': 'Me gusta', 'video_count': 'Videos', 'board_count': 'Tableros', 'reviews_count': 'Reseñas',
    'name': 'Nombre', 'emails': 'Correos', 'languages': 'Idiomas', 'is_business': 'Cuenta de empresa', 'is_looking_for_job': 'Busca trabajo',
}
NOISE = set('username image_bg image_cdn sec_uid mastodon_id channel_url digg_count public_gists_count tier '
            'is_family_safe is_indexed is_partner is_website_verified is_email_verified'.split())


def moment(text):
    if re.fullmatch(r'\d{10}(\d{3})?', text):
        when = datetime.fromtimestamp(int(text[:10]), timezone.utc)
    else:
        try:
            when = parsedate_to_datetime(text) if ',' in text else datetime.fromisoformat(text)
        except ValueError:
            return text
        if ':' not in text:
            return text
    return when.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M UTC') if when.tzinfo else when.strftime('%Y-%m-%d %H:%M')


def fact(name, value):
    if name in NOISE or name[0] == '_' or value == 'False' and name not in PROFILE_LABELS:
        return {}
    label = PROFILE_LABELS.get(name) or re.sub(r'(.+) username', r'Usuario en \1', re.sub(r'(.+?)(?: channel)? u?id', r'ID de \1', name.replace('_', ' ')))
    value = moment(value) if name.endswith('_at') else value.partition(' ')[0] if name.endswith('_count') else value
    return {label: {'True': 'Sí', 'False': 'No'}.get(value, value)}


def _profiles(run, user, *command):
    who, hit, sites = user, None, 0
    for line in run(*command):
        if hit and (m := re.match(r'\s*[├└]─(\w+): (.+)', line)):
            hit['datos'].update(fact(*m.groups()))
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


def _checked(run, q, tool, *options):
    sites = []
    for hit in _profiles(run, q, tool, q, *options):
        sites += ['--site', hit['titulo']]
        yield hit
    if sites:
        yield from _profiles(run, q, tool, DECOY, *options, *sites)


def sherlock(q, run):
    return _checked(run, q, 'sherlock', '--print-all', '--no-color', '--timeout', '8')


def maigret(q, run):
    return _checked(run, q, 'maigret', '--no-recursion', '--no-progressbar', '--no-color',
                    '--timeout', '15', '--max-connections', '40' if TOR.hidden else '10', '--dns-resolver', 'threaded')


def whatsmyname(q, run):
    return _profiles(run, q, 'recon-ng', ROOT / 'sitios.py', q, DECOY)


def plain(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c)).casefold()


GIVEN = set('alberto alejandra alejandro alonso ana andrea andres angel angeles antonio beatriz carlos carmen carolina cecilia cristina daniel daniela '
            'david de del diego eduardo elena enrique ernesto esteban eugenia felipe fernanda fernando francisco gabriel gabriela gerardo guadalupe '
            'guillermo ignacio isabel javier jesus jimena jorge jose juan la las laura los lourdes lucia luis luisa manuel marcela maria mario martin '
            'mauricio mercedes miguel oscar pablo paola patricia paula pedro pilar rafael ramon ricardo roberto rocio rosa sergio sofia teresa valeria '
            'veronica victoria virginia'.split())


def short_name(q):
    words = q.split()
    if len(words) < 3:
        return None
    surname = 2 if len(words) > 3 else 1
    while surname < len(words) - 1 and plain(words[surname]) in GIVEN:
        surname += 1
    return f'{words[0]} {words[surname]}'


def fits(q, name):
    known = re.findall(r'\w+', plain(q))
    return all(word in known or len(word) == 1 and any(other.startswith(word) for other in known) for word in re.findall(r'\w+', plain(name)))


def also_short(engine):
    @wraps(engine)
    def ask(q, run):
        yield from engine(q, run)
        if short := short_name(q):
            yield from (f for f in engine(short, run) if fits(q, f['datos'].get('Nombre') or f['titulo']))
    return ask


def called(q, name):
    return all(word in plain(name) for word in plain(q).split())


def person(q, name, url, *aliases, countries=(), **data):
    if called(q, ' '.join((name, *aliases))):
        yield found('Personas con ese nombre', name, url, key=url, countries=countries, **data)


def prose(markup):
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', markup or '')).split())[:300]


def short(url):
    return re.sub(r'^https?://(?:www\.)?', '', url).rstrip('/')


DUCK = 'https://duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion'
NETWORKS = {'Instagram': 'instagram.com/', 'Facebook': 'facebook.com/', 'TikTok': 'tiktok.com/@', 'X': 'x.com/'}


def duck_pages(query):
    page = fetch_json(f'{DUCK if TOR.hidden else "https://lite.duckduckgo.com"}/lite/?q={quote(query, safe="")}', tries=2, read=text)
    if 'anomaly-modal' in page:
        raise ToolError('DuckDuckGo pide comprobar que no es un robot. Se puede reintentar en unos minutos.')
    for link, title, about in re.findall(r'''href="([^"]+)" class='result-link'>(.*?)</a>(?:(?:(?!result-link).)*?class='result-snippet'>(.*?)</td>)?''', page, re.S):
        yield parse_qs(urlsplit(html.unescape(link)).query).get('uddg', [link])[0], prose(title), prose(re.sub(r'</?b>', '', about))


def duck(query):
    for url, title, about in duck_pages(query):
        user, home = account(url)
        site = f'.{urlsplit(home).hostname or ""}'.split('.')[-2]
        exact = 'profile.php' in home or urlsplit(url).path.strip('/').lower() == urlsplit(home).path.strip('/').lower()
        front = 2 if exact else int(f'(@{user}) • '.lower() in title.lower())
        name, *rest = re.split(rf'(?:^| )\((?:@|{re.escape(user)}\))| [•|/-] (?:{site}|Posts)\b|^{site}$', title, flags=re.I)
        yield user, home, front, name if front and (rest or 'facebook.com' in home) else '', about


MENTIONS = {
    'nombre': ('"{q}" {area}', '"{q}" {area} "@gmail.com"', '"{q}" {area} "@hotmail.com"', '"{q}" {area} filetype:pdf'),
    'usuario': ('"{q}"', '"{q}" "@gmail.com"'),
    'correo': ('"{q}"', '"{q}" filetype:pdf'),
    'telefono': ('"{q}"',),
    'dominio': ('"@{q}"', 'site:{q} filetype:pdf'),
}
CALLING_CODE = re.compile(r'\+(?:1|7|2[07]|3[0-469]|4[013-9]|5[1-8]|6[0-6]|8[1246]|9[0-58]|\d{3})')


def mentions(kind):
    def engine(q, run):
        queries, wanted = MENTIONS[kind], plain(q)
        if kind == 'telefono':
            wanted = CALLING_CODE.sub('', q, count=1)
            cut = {8: (4,), 9: (3, 6), 10: (3, 6)}.get(len(wanted), ())
            parts = [wanted[start:end] for start, end in zip((0, *cut), (*cut, None))]
            queries += (f'"{"-".join(parts)}"', f'"{" ".join(parts)}"')
        for query in dict.fromkeys(queries):
            for url, title, about in duck_pages(' '.join(query.format(q=q, area=' '.join((run.area.place, *run.area.names[:1]))).split())):
                words = plain(f'{title} {about} {unquote(url)}')
                if called(q, words) if kind == 'nombre' else wanted in (re.sub(r'[\s().-]', '', words) if kind == 'telefono' else words):
                    yield found('Páginas que lo mencionan', title, url, key=short(url), Texto=about)
    return engine


def indexed(home):
    user = re.split('[/=]', home)[-1].lstrip('@')
    for query in (f'"{user}" site:{urlsplit(home).hostname.removeprefix("www.")}', f'site:{short(home)}'):
        pages = [page for page in duck(query) if short(page[1]).lower() == short(home).lower()]
        if pages:
            _, url, front, name, about = max(pages, key=lambda page: page[2])
            return url, {'Nombre': name, 'Descripción': about if front else ''}
    return None


def duck_user(q, run):
    for site, root in NETWORKS.items():
        if hit := indexed(account(f'https://{root}{q}')[1]):
            yield profile(site, hit[0], q, **hit[1])


def duck_people(q, run):
    name = short_name(q) or q
    more = ' '.join((*(word for word in q.split() if word not in name.split()), run.area.place, *run.area.names[:1]))
    for root in NETWORKS.values():
        site = root.partition('/')[0]
        for query in dict.fromkeys(' '.join(f'"{name}" {words} site:{site}'.split()) for words in (more, '')):
            for user, home, front, shown, about in duck(query):
                if front and (user or 'profile.php' in home) and (name == q or fits(q, shown)):
                    yield from person(name, shown, home, Usuario=user, Descripción=about)


def duck_profile(url, run):
    if 'linkedin.' in url:
        run.notice = 'DuckDuckGo pide comprobar que no es un robot cuando se pregunta por LinkedIn.'
    elif (hit := indexed(url)) and any(hit[1].values()):
        yield found('Datos del perfil', short(url), url, **hit[1])
    else:
        run.notice = 'DuckDuckGo no tiene guardado ese perfil.'


def read_profile(url, run):
    state, info = 0, {}
    for line in run('socid', url):
        if line.startswith('{'):
            row = json.loads(line)
            state, info = state or row['estado'], {**row['info'], **info}
    if info:
        data = {'Usuario': info.get('username')}
        for name, value in info.items():
            if 'links' not in name:
                data.update(fact(name, ', '.join(map(str, value)) if isinstance(value, list) else str(value)))
        yield found('Datos del perfil', short(url), url, **data)
        texts = ' '.join(str(value) for name, value in info.items() if name not in NOISE and 'image' not in name)
        for mail in mails(texts):
            yield found('Correos', mail, url, **{'Publicado en': short(url)})
        for link in dict.fromkeys(link.rstrip('.,;:!?') for link in re.findall(r'''https?://[^\s"'<>()\[\]{}]+''', texts)):
            if short(link) != short(url):
                yield found('Enlaces del perfil', short(link), link)
    elif state in (404, 410):
        run.notice = 'Ese perfil no existe o se borró.'
    elif state == 200:
        run.notice = 'No se pudo leer: esa red pide una cuenta o carga los datos aparte.'
    else:
        raise ToolError(f'El sitio rechazó la conexión ({state}), algo habitual con la red Tor.' if state else 'El sitio no respondió. Se puede reintentar en unos minutos.')


@also_short
def bluesky(q, run):
    for row in fetch_json('https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors?limit=100&q=' + quote(q, safe=''), tries=2)['actors']:
        yield from person(q, row.get('displayName') or row['handle'], f'https://bsky.app/profile/{row["handle"]}', row['handle'], **{
            'Usuario': row['handle'].removesuffix('.bsky.social'), 'Biografía': prose(row.get('description')), 'Cuenta creada': row.get('createdAt', '')[:10]})


@also_short
def mastodon(q, run):
    for row in fetch_json('https://mastodon.social/api/v2/search?type=accounts&limit=40&q=' + quote(q, safe=''), tries=2)['accounts']:
        yield from person(q, row['display_name'] or row['username'], row['url'], row['username'], **{
            'Usuario': row['username'], 'Biografía': prose(row['note']), 'Cuenta creada': row['created_at'][:10]})


@also_short
def github_people(q, run):
    query = f'fullname:"{q}"' + ''.join(f' location:"{word}"' for word in run.area.words)
    for row in fetch_json('https://api.github.com/search/users?per_page=100&q=' + quote(query, safe=''), tries=2,
                          accept='application/vnd.github.text-match+json')['items']:
        name = next((match['fragment'] for match in row.get('text_matches', []) if match['property'] == 'name'), row['login'])
        yield from person(q, name, row['html_url'], q, countries=(run.area.country,), Usuario=row['login'])


@also_short
def stack_overflow(q, run):
    for row in fetch_json('https://api.stackexchange.com/2.3/users?site=stackoverflow&pagesize=100&order=desc&sort=reputation&inname='
                          + quote(q, safe=''), tries=2)['items']:
        yield from person(q, html.unescape(row['display_name']), row['link'], Ubicación=html.unescape(row.get('location', '')), Reputación=row['reputation'])


def channels(answer):
    rows = []

    def look(part):
        if isinstance(part.get('channelRenderer'), dict):
            rows.append(part['channelRenderer'])
        return part
    json.load(answer, object_hook=look)
    return rows


@also_short
def youtube(q, run):
    body = json.dumps({'context': {'client': {'clientName': 'WEB', 'clientVersion': '2.20261201.00.00', 'hl': 'es'}}, 'query': q, 'params': 'EgIQAg=='}).encode()
    for row in fetch_json('https://www.youtube.com/youtubei/v1/search?prettyPrint=false', tries=2, read=channels, body=body):
        path = row['navigationEndpoint']['browseEndpoint']['canonicalBaseUrl']
        yield from person(q, row['title']['simpleText'], f'https://www.youtube.com{path}', Usuario=path[2:] if path.startswith('/@') else '',
                          Biografía=''.join(part['text'] for part in row.get('descriptionSnippet', {}).get('runs', [])),
                          Seguidores=row.get('videoCountText', {}).get('simpleText'))


@also_short
def substack(q, run):
    for row in fetch_json('https://substack.com/api/v1/profile/search?page=0&query=' + quote(q, safe=''), tries=2)['results']:
        yield from person(q, row['name'] or '', f'https://substack.com/@{row["handle"]}', **{
            'Usuario': row['handle'], 'Biografía': prose(row['bio']), 'Cuenta creada': (row['profile_set_up_at'] or '')[:10]})


@also_short
def flickr(q, run):
    page = fetch_json('https://www.flickr.com/search/people/?username=' + quote(q, safe=''), tries=2, read=text)
    for alias, user, name in re.findall(r'"pathAlias":"([^"]+)","username":("(?:[^"\\]|\\.)*"),"realname":("(?:[^"\\]|\\.)*")', page):
        user, name = json.loads(user), json.loads(name)
        yield from person(q, name or user, f'https://www.flickr.com/people/{alias}/', user, Usuario=alias)


@also_short
def pgp(q, run):
    try:
        page = fetch_json('https://keyserver.ubuntu.com/pks/lookup?op=index&options=mr&search=' + quote(q, safe=''), tries=2, absent=404, read=text) or ''
    except ToolError:
        raise ToolError('No respondió. Con los nombres muy comunes ese servidor falla.') from None
    for owner in map(unquote, re.findall(r'^uid:([^:]*)', page, re.M)):
        name = owner.partition('<')[0].strip()
        for mail in mails(owner) if called(q, name) else ():
            yield found('Correos', mail, Nombre=name)


@also_short
def offshore(q, run):
    query = json.dumps({'query': q, 'type': 'Officer', 'limit': 100}).encode()
    for row in fetch_json('https://offshoreleaks.icij.org/api/v1/reconcile', tries=2, body=query)['result']:
        leak = re.search(r'from the (.+?)(?: data)?\.$', row['description'])
        yield from person(q, row['name'].strip(), f'https://offshoreleaks.icij.org/nodes/{row["id"]}', Fuente=leak and leak[1])


@also_short
def wikidata(q, run):
    def ask(query):
        for left in (2, 1, 0):
            answer = fetch_json('https://www.wikidata.org/w/api.php?format=json&action=' + query, tries=2)
            if 'error' not in answer:
                return answer
            if left:
                time.sleep(4)
        raise ToolError('Su buscador está saturado. Se puede reintentar en unos minutos.')

    def search(query, limit):
        return ask(f'query&list=search&srlimit={limit}&srsearch=' + quote(query, safe=''))['query']['search']
    nation = search(f'haswbstatement:P297={run.area.country}', 1) if run.area.country else []
    rows = search(f'"{q}" haswbstatement:P31=Q5' + ''.join(f' haswbstatement:P27={row["title"]}' for row in nation), 50)
    if not rows:
        return
    ids = '%7C'.join(row['title'] for row in rows)
    entities = ask('wbgetentities&props=labels%7Caliases%7Cdescriptions&languages=es&languagefallback=1&ids=' + ids)['entities']
    for number, who in entities.items():
        name, what = (who[part].get('es', {}).get('value', '') for part in ('labels', 'descriptions'))
        yield from person(q, name or number, f'https://www.wikidata.org/wiki/{number}', *(a['value'] for a in who['aliases'].get('es', [])),
                          countries=(run.area.country if nation else '',), Descripción=what)


@also_short
def orcid(q, run):
    near = ' OR '.join(f'text:"{word}"' for word in run.area.words)
    query = quote(f'given-and-family-names:"{q}"' + (f' AND ({near})' if near else ''), safe='')
    for row in fetch_json(f'https://pub.orcid.org/v3.0/expanded-search/?rows=100&q={query}', tries=2)['expanded-result'] or []:
        name = ' '.join(filter(None, (row['given-names'], row['family-names'])))
        yield from person(q, row['credit-name'] or name, f'https://orcid.org/{row["orcid-id"]}', q, countries=(run.area.country,),
                          Instituciones=', '.join(row['institution-name'][:5]))


WORKS = {'article': 'Artículo', 'bachelorThesis': 'Tesis de grado', 'masterThesis': 'Tesis de maestría', 'doctoralThesis': 'Tesis doctoral',
         'book': 'Libro', 'bookPart': 'Capítulo de un libro', 'report': 'Informe'}


@also_short
def theses(q, run):
    fields = ''.join(f'&field%5B%5D={name}' for name in ('id', 'title', 'authors', 'formats', 'urls', 'publicationDates', 'institutions'))
    near = '&filter%5B%5D=' + quote(f'network_acronym_str:"{run.area.country}"') if run.area.country else ''
    for row in fetch_json('https://buscador.lareferencia.info/api/v1/search?type=Author&limit=100&lookfor=' + quote(q, safe='') + fields + near,
                          tries=2).get('records', []):
        for author in (*row['authors']['primary'], *row['authors']['secondary']):
            if set(plain(q).split()) <= set(re.findall(r'\w+', plain(author))):
                yield found('Tesis y publicaciones', row['title'], next((link['url'] for link in row.get('urls') or []), None), key=row['id'],
                            countries=re.findall(r'^[A-Z]{2}(?=_)', row['id']), Nombre=' '.join(reversed(author.split(', ', 1))),
                            Tipo=', '.join(WORKS.get(kind, kind) for kind in row['formats']), Fecha=', '.join(row['publicationDates'][:1]),
                            Institución=', '.join(row['institutions']))
                break


MOST_VOTERS = 300
VOTERS_PAGE = 'https://www.tse.go.cr/descarga_padron.html'


def voters_file():
    return guardado.FILE.with_name('padron-cr.zip')


def voters(q, run):
    if not voters_file().exists():
        raise ToolError('Falta el archivo del padrón.')
    near, away, place = [], 0, set() if padron.identity(q) else set(plain(run.area.place).split())
    for number, name, town in padron.find(voters_file(), q, lambda: run.search.stopped):
        if place <= set(re.findall(r'\w+', plain(town))):
            near.append((not plain(name).startswith(plain(q)), plain(name), name, number, town))
        else:
            away += 1
    if run.search.stopped:
        raise ToolError('Detenida.')
    for _, _, name, number, town in sorted(near)[:MOST_VOTERS]:
        yield found('Padrón electoral de Costa Rica', name, key=number, countries=('CR',), Cédula=number, **{'Vota en': town})
    run.notice = ' '.join(filter(None, (
        len(near) > MOST_VOTERS and f'Coinciden {len(near)} personas y se muestran {MOST_VOTERS}: con el segundo apellido o un lugar salen menos.',
        away and f'Con ese nombre hay {away} más que votan en otros lugares.')))


def whois_contacts(q, run):
    workspace, failed = HOME / '.recon-ng/workspaces' / f'panel_{run.tmp.name}', False
    try:
        for line in run('recon-ng', RECON / 'recon-cli', '--stealth', '-w', workspace.name, '-m', 'recon/domains-contacts/whois_pocs',
                        '-o', f'SOURCE={q}', '-x'):
            failed = failed or bool(re.match(r'\[!\] (?!Expecting value|Something broken)', line))
        with closing(sqlite3.connect(workspace / 'data.db', timeout=20)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute('SELECT * FROM contacts').fetchall()
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
    for row in rows:
        name = ' '.join(filter(None, (row['first_name'], row['last_name'])))
        if row['email'] or name:
            yield found('Contactos (WHOIS)', row['email'] or name, **{
                'Nombre': name, 'Teléfono': row['phone'], 'Zona': row['region'], 'País': row['country']})
    if failed:
        raise ToolError('Su fuente no respondió. Se puede reintentar en unos minutos.')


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


def commits(query):
    info = fetch_json('https://api.github.com/search/commits?per_page=100&q=' + quote(query, safe=':'), tries=2, absent=422) or {}
    for row in info.get('items', []):
        login = (row['author'] or {}).get('login', '').replace('invalid-email-address', '')
        yield login, row['commit']['author']['name'], row['commit']['author']['email'], row.get('html_url')


def github(q, run):
    for login, name, mail, _ in commits(f'author-email:{q}'):
        if login and mail.lower() == q.lower():
            yield found('Cuentas registradas', 'github.com', f'https://github.com/{login}', Usuario=login, Nombre=name)


def github_user(q, run):
    for login, name, address, url in commits(f'author:{q}'):
        for mail in mails(address):
            yield found('Correos', mail, url, Nombre=name, Usuario=login)


@also_short
def github_mails(q, run):
    for login, name, address, url in commits(f'author-name:"{q}"'):
        for mail in mails(address) if called(q, name) else ():
            yield found('Correos', mail, url, Nombre=name, Usuario=login)


def github_name(q, run):
    yield from github_people(q, run)
    yield from github_mails(q, run)


MAILBOXES = 'gmail.com outlook.com hotmail.com live.com outlook.es hotmail.es yahoo.com yahoo.es icloud.com'.split()


def likely_mails(q, run):
    def look(box):
        mail, seen, who, lost = f'{q}@{box}'.lower(), [], {}, 0
        try:
            if card := fetch_json(f'https://gravatar.com/{hashlib.md5(mail.encode()).hexdigest()}.json', tries=2, absent=404):
                seen, who = ['Gravatar'], card['entry'][0]
            if box != 'gmail.com':
                answer = fetch_json('https://login.microsoftonline.com/common/GetCredentialType', tries=2,
                                    body=json.dumps({'Username': mail, 'isOtherIdpSupported': True}).encode())
                lost = int(bool(answer.get('ThrottleStatus')))
                seen += ['Microsoft'] * (not lost and answer.get('IfExistsResult') in (0, 5, 6))
        except ToolError:
            lost = 1
        return lost, seen and found('Correos posibles', mail, who.get('profileUrl'), Nombre=who.get('displayName'), Usuario=who.get('preferredUsername'),
                                    Ubicación=who.get('currentLocation'), Biografía=who.get('aboutMe'), **{'Comprobado en': ' y '.join(seen)})
    with ThreadPoolExecutor(5) as pool:
        for lost, hit in pool.map(look, MAILBOXES):
            run.missed += lost
            if hit:
                yield hit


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
            searches.append(found(f'Búsquedas en {PHONE_SECTIONS.get(section, section)}', title, m[1], key=m[1]))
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


def without_google(url):
    head, _, query = url.partition('https://www.google.com/search?q=')
    if head or not query:
        return url
    for old, new in (('intext%3A', ''), ('ext%3A', 'filetype%3A'), ('%7C', 'OR')):
        query = query.replace(old, new)
    return f'{DUCK}/?q={query}'


def picture(url):
    try:
        page = fetch_json(url, read=lambda answer: answer.read(1 << 20), accept='*/*')
    except ToolError:
        return url
    if not re.search(rb'<(?:!doctype html|html|head|meta)\b', page[:4096], re.I):
        return url
    for tag in re.findall(r'<meta\b[^>]+>', page.decode('utf-8', 'replace'), re.I):
        if re.search(r'(?:og|twitter):image["\'\s]', tag) and (photo := re.search(r'content=(["\'])(.+?)\1', tag)):
            photo = urljoin(url, html.unescape(photo[2]))
            if urlsplit(photo).scheme in ('http', 'https'):
                return photo
    raise ValueError('Esa dirección es de una página, no de una foto. Hace falta la de la foto: clic derecho sobre ella y «Copiar dirección de imagen».')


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
         hace='Comprueba el usuario en los casi 700 sitios de la lista de WhatsMyName.',
         sitio='https://whatsmyname.app', motores={'usuario': whatsmyname}),
    dict(id='duckduckgo', nombre='DuckDuckGo', categoria='Usuarios y personas',
         hace='Encuentra cuentas de Instagram, Facebook, TikTok y X sin iniciar sesión. Da las que ese buscador tiene guardadas, no todas.',
         sitio='https://duckduckgo.com', motores={'usuario': duck_user, 'nombre': duck_people, 'perfil': duck_profile}),
    dict(id='socid', nombre='Socid Extractor', categoria='Usuarios y personas', programa='maigret',
         hace='Lee los datos públicos de un perfil a partir de su enlace: nombre, biografía, fechas, otras cuentas y correos.',
         sitio='https://github.com/soxoj/socid-extractor', motores={'perfil': read_profile}),
    dict(id='youtube', nombre='YouTube', categoria='Usuarios y personas', hace='Encuentra canales por el nombre de la persona.',
         sitio='https://www.youtube.com', motores={'nombre': youtube}),
    dict(id='bluesky', nombre='Bluesky', categoria='Usuarios y personas', hace='Encuentra cuentas de esa red por el nombre de la persona.',
         sitio='https://bsky.app', motores={'nombre': bluesky}),
    dict(id='mastodon', nombre='Mastodon', categoria='Usuarios y personas',
         hace='Encuentra cuentas de Mastodon, y de las redes conectadas con ella, por el nombre de la persona.',
         sitio='https://mastodon.social', motores={'nombre': mastodon}),
    dict(id='substack', nombre='Substack', categoria='Usuarios y personas', hace='Encuentra a quien escribe o lee boletines, por el nombre de la persona.',
         sitio='https://substack.com', motores={'nombre': substack}),
    dict(id='flickr', nombre='Flickr', categoria='Usuarios y personas', hace='Encuentra cuentas de fotos por el nombre de la persona.',
         sitio='https://www.flickr.com', motores={'nombre': flickr}),
    dict(id='stackoverflow', nombre='Stack Overflow', categoria='Usuarios y personas',
         hace='Encuentra cuentas de ese foro de programación por el nombre de la persona.', sitio='https://stackoverflow.com',
         motores={'nombre': stack_overflow}),
    dict(id='wikidata', nombre='Wikidata', categoria='Usuarios y personas',
         hace='Dice si hay alguien conocido que se llame así y quién es.', sitio='https://www.wikidata.org', motores={'nombre': wikidata}),
    dict(id='orcid', nombre='ORCID', categoria='Usuarios y personas',
         hace='Registro mundial de investigadores y académicos, con sus instituciones.', sitio='https://orcid.org', motores={'nombre': orcid}),
    dict(id='lareferencia', nombre='LA Referencia', categoria='Registros públicos',
         hace='Tesis y publicaciones de universidades de América Latina y España, por autor.', sitio='https://www.lareferencia.info',
         motores={'nombre': theses}),
    dict(id='padron', nombre='Padrón de Costa Rica', categoria='Registros públicos', pais='CR', archivo=voters_file,
         hace='Cédula y lugar de votación de los costarricenses mayores de edad, por nombre o por cédula. Se busca en esta computadora, así que nadie se entera.',
         sitio=VOTERS_PAGE, motores={'nombre': voters}, prueba='María Rodríguez'),
    dict(id='registro-civil', nombre='Registro Civil de Costa Rica', categoria='Registros públicos', pais='CR', sin_tor='Padrón de Costa Rica',
         hace='Nombre completo, fecha de nacimiento y nacionalidad. Pide una cuenta con la cédula, y el TSE guarda quién consulta a quién.',
         sitio='https://www.tse.go.cr', enlaces={'nombre': [('Abrir y pegar', 'https://servicioselectorales.tse.go.cr/TSE.AutoRegistro.Web/')]}),
    dict(id='offshore', nombre='Offshore Leaks', categoria='Registros públicos',
         hace='Nombres de los Papeles de Panamá, los de Pandora y otras filtraciones de sociedades. Aparecer no implica nada ilegal.',
         sitio='https://offshoreleaks.icij.org', motores={'nombre': offshore}),
    dict(id='holehe', nombre='Holehe', categoria='Correos', programa='holehe',
         hace=f'Dice en cuáles de {len(HOLEHE)} sitios está registrado el correo.', sitio='https://github.com/megadose/holehe',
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
    dict(id='github', nombre='GitHub', categoria='Correos',
         hace='Encuentra cuentas por el nombre o el correo de la persona, y los correos con los que publicó código.',
         sitio='https://github.com', motores={'nombre': github_name, 'usuario': github_user, 'correo': github}),
    dict(id='correos-probables', nombre='Correos probables', categoria='Correos',
         hace='Junta el usuario con Gmail, Outlook, Yahoo y otros seis, y da los correos que existen. No prueba de quién son.',
         sitio='https://gravatar.com', motores={'usuario': likely_mails}, prueba='test'),
    dict(id='pgp', nombre='Claves PGP', categoria='Correos', hace='Correos de quien publicó una clave de cifrado con su nombre.',
         sitio='https://keyserver.ubuntu.com', motores={'nombre': pgp}, prueba='Ada Lovelace'),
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
    dict(id='censys', nombre='Censys', categoria='Dominios e infraestructura', sin_tor='Netlas',
         hace='Alternativa a Shodan, muy detallada.', sitio='https://platform.censys.io',
         enlaces={'dominio': [('Buscar servidores', 'https://platform.censys.io/search?q=host.dns.names%3A%22{q}%22')],
                  'ip': [('Ver servidor', 'https://platform.censys.io/hosts/{q}')]}),
    dict(id='wappalyzer', nombre='Wappalyzer', categoria='Dominios e infraestructura',
         hace='Tecnologías con las que está hecho un sitio. Pide una cuenta gratuita para ver el informe.',
         sitio='https://www.wappalyzer.com',
         enlaces=dict.fromkeys(('dominio', 'pagina'), [('Ver tecnologías', 'https://workspace.wappalyzer.com/lookup?website={q}')])),
    dict(id='inversa', nombre='Búsqueda inversa de imágenes', categoria='Imágenes y geolocalización',
         hace='Busca de dónde salió una foto o dónde más aparece.', sitio='https://tineye.com',
         enlaces={'imagen': [('TinEye', 'https://tineye.com/search?url={q}'), ('Google Lens', 'https://lens.google.com/uploadbyurl?url={q}')],
                  'archivo': [('TinEye', 'https://tineye.com/'), ('Google', 'https://images.google.com/')]}),
    dict(id='yandex', nombre='Yandex Imágenes', categoria='Imágenes y geolocalización', sin_tor='Búsqueda inversa de imágenes',
         hace='Busca la misma foto y otras parecidas.', sitio='https://yandex.com/images/',
         enlaces={'imagen': [('Yandex', 'https://yandex.com/images/search?rpt=imageview&url={q}')], 'archivo': [('Yandex', 'https://yandex.com/images/')]}),
    dict(id='exiftool', nombre='ExifTool', categoria='Imágenes y geolocalización', programa='exiftool',
         hace='Lee los datos ocultos del archivo: fecha, cámara, programa y a veces el lugar exacto.', sitio='https://exiftool.org',
         motores={'archivo': exiftool}),
    dict(id='bing-mapas', nombre='Mapas de Bing', categoria='Imágenes y geolocalización',
         hace='Vista aérea de cualquier lugar, por su nombre o sus coordenadas.', sitio='https://www.bing.com/maps',
         enlaces={'lugar': [('Vista aérea', 'https://www.bing.com/maps?style=h&q={q}')]}),
    dict(id='copernicus', nombre='Sentinel Hub (Copernicus)', categoria='Imágenes y geolocalización',
         hace='Imágenes de satélite por fecha. EO Browser cerró y ahora es Copernicus Browser. Necesita coordenadas.',
         sitio='https://browser.dataspace.copernicus.eu',
         enlaces={'lugar': [('Copernicus', 'https://browser.dataspace.copernicus.eu/?zoom=14&lat={lat}&lng={lng}')]}),
    dict(id='earth', nombre='Google Earth', categoria='Imágenes y geolocalización', sin_tor='Mapas de Bing',
         hace='Vista satelital e histórica de cualquier lugar.', sitio='https://earth.google.com/web/',
         enlaces={'lugar': [('Google Earth', 'https://earth.google.com/web/search/{q}')]}),
    dict(id='wayback', nombre='Wayback Machine', categoria='Archivo web',
         hace='Versiones antiguas de una página, aunque ya no exista.', sitio='https://web.archive.org',
         motores={'pagina': wayback, 'dominio': wayback},
         enlaces={'pagina': [('Ver calendario', 'https://web.archive.org/web/*/{q}')]}),
    dict(id='menciones', nombre='Menciones en la web', categoria='Archivo web',
         hace='Páginas y PDF donde aparece el dato, y los correos publicados en ellos.', sitio='https://duckduckgo.com',
         motores={kind: mentions(kind) for kind in MENTIONS}),
    dict(id='dorks', nombre='Google Dorks', categoria='Archivo web',
         hace='Búsquedas avanzadas ya escritas para cada dato. Con la IP oculta se abren en DuckDuckGo, porque Google suele rechazar Tor.', sitio='https://www.google.com',
         enlaces={'usuario': [('Menciones exactas', google('"{q}"')), ('En redes', google(
                      '"{q}" (site:instagram.com OR site:facebook.com OR site:x.com OR site:tiktok.com OR site:linkedin.com)')),
                      ('En documentos', google('"{q}" ' + DOCS))],
                  'nombre': [('Menciones exactas', google('"{q}"{cerca}') + '{region}'),
                             ('En LinkedIn', google('"{q}"{cerca}{pais} site:linkedin.com/in')),
                             ('En redes', google('"{q}"{cerca}{pais} (site:facebook.com OR site:instagram.com OR site:x.com OR site:tiktok.com)')),
                             ('En sitios del gobierno', google('"{q}" {gobierno}')),
                             ('En documentos', google('"{q}"{cerca} ' + DOCS) + '{region}')],
                  'perfil': [('Páginas que lo enlazan', google('"{perfil}"'))],
                  'correo': [('Menciones exactas', google('"{q}"')), ('En documentos', google('"{q}" ' + DOCS)),
                             ('En textos filtrados', google('"{q}" (site:pastebin.com OR site:ghostbin.com OR site:rentry.co)'))],
                  'telefono': [('Menciones exactas', google('"{q}"'))],
                  'dominio': [('Páginas indexadas', google('site:{q}')), ('Documentos', google('site:{q} ' + DOCS)),
                              ('Carpetas abiertas', google('site:{q} intitle:"index of"')), ('Correos', google('"@{q}"'))],
                  'google': [('Buscar en Google', google('{q}') + '{region}')]}),
    dict(id='airnav', nombre='AirNav Radar', categoria='Transporte', hace='Estado, ruta e historial de un vuelo o de un avión.',
         sitio='https://www.airnavradar.com',
         enlaces={'vuelo': [('Como número de vuelo', 'https://www.airnavradar.com/data/flights/{q}'),
                            ('Como matrícula', 'https://www.airnavradar.com/data/registration/{q}')]}),
    dict(id='adsbexchange', nombre='ADS-B Exchange', categoria='Transporte', hace='Posición del avión en el mapa, si está en vuelo. Solo con la matrícula.',
         sitio='https://globe.adsbexchange.com', enlaces={'vuelo': [('Como matrícula', 'https://globe.adsbexchange.com/?reg={q}')]}),
    dict(id='flightradar', nombre='Flightradar24', categoria='Transporte', sin_tor='AirNav Radar', hace='Rastreo de vuelos en tiempo real.',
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
         hace='Contactos publicados en el registro WHOIS.',
         sitio='https://github.com/lanmaster53/recon-ng', motores={'dominio': whois_contacts}, lanzar=('Abrir su consola', open_recon)),
    dict(id='maltego', nombre='Maltego', categoria='Marcos y automatización',
         hace='Dibuja relaciones entre personas, dominios y correos. Es un programa aparte: se descarga y pide cuenta.',
         sitio='https://www.maltego.com/downloads/'),
    dict(id='osintframework', nombre='OSINT Framework', categoria='Marcos y automatización',
         hace='Directorio visual con cientos de herramientas más.', sitio='https://osintframework.com'),
]


SAMPLES = {'usuario': 'octocat', 'perfil': 'https://github.com/octocat', 'nombre': 'John Smith', 'correo': 'test@example.com', 'telefono': '+12025550123', 'dominio': 'example.com',
           'ip': '1.1.1.1', 'pagina': 'https://example.com/', 'archivo': ROOT / 'panel.ico'}


def ready(tool):
    if 'archivo' in tool:
        return tool['archivo']().exists()
    return 'programa' not in tool or all(p.exists() for p in (TOOLS / tool['programa'], PROGRAMS[tool['programa']][0]))


def samples():
    chosen = {t['id']: (t, *next(iter(t['motores'].items()))) for t in CATALOG if t.get('motores') and not (TOR.hidden and 'sin_tor' in t)
              and ('archivo' not in t or ready(t))}
    return {name: lambda _, run, value=tool.get('prueba', SAMPLES[kind]), engine=engine: engine(value, run)
            for name, (tool, kind, engine) in chosen.items()}


def links(kind, value, area=Area()):
    ship = {7: 'imo', 9: 'mmsi'}.get(len(value)) if value.isdigit() else None
    fields = {'q': quote(value, safe=''), 'barco': f'details/ships/{ship}:{value}' if ship else 'home/', 'perfil': quote(short(value), safe=''),
              'cerca': area.place and quote(f' "{area.place}"'), 'pais': ''.join(quote(f' "{name}"') for name in area.names[:1]), 'region': ''}
    if area.country:
        fields['region'] = quote(f' "{area.names[0]}"') if TOR.hidden and area.names else f'&cr=country{area.country}'
        end = {'GB': 'uk'}.get(area.country, area.country.lower())
        fields['gobierno'] = quote('site:gov' if area.country == 'US' else '({})'.format(' OR '.join(f'site:{name}.{end}' for name in ('go', 'gob', 'gov', 'gub', 'gouv'))))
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
                        'copiar': fields['q'] not in url and not re.search('{(?:lat|perfil)}', template)})
    return out


def remember(ends, sample):
    with guardado.LOCK:
        failing = guardado.setting('fallos', {})
        for end in ends:
            problem = end['error'] or (sample and not end['total'] and 'No dio resultados con el dato de ejemplo.')
            if problem and problem != 'Detenida.':
                failing[end['herramienta']] = {'fecha': guardado.now(), 'problema': problem}
            elif end['total'] and not problem:
                failing.pop(end['herramienta'], None)
        guardado.set_setting('fallos', failing)


def public_catalog():
    failing = guardado.setting('fallos', {})
    return [{'fallo': failing.get(t['id']), 'id': t['id'], 'nombre': t['nombre'], 'categoria': t['categoria'], 'hace': t['hace'], 'sitio': t['sitio'],
             'instalada': ready(t), 'archivo': 'archivo' in t, 'pais': t.get('pais'), 'sin_tor': t.get('sin_tor'), 'motores': list(t.get('motores', {})),
             'enlaces': {kind: [{'id': f'{t["id"]}:{i}', 'texto': text} for i, (text, _) in enumerate(rows)]
                         for kind, rows in t.get('enlaces', {}).items()},
             'lanzar': t['lanzar'][0] if 'lanzar' in t else None} for t in CATALOG]


FILES = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/guardado.js': ('guardado.js', 'text/javascript'),
         '/pistas.js': ('pistas.js', 'text/javascript'), '/style.css': ('style.css', 'text/css')}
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
                '/api/fichas': guardado.people, '/api/pais': lambda: guardado.setting('pais', '')}.get(self.path)
        if read:
            return self.reply(200, read())
        if self.path == '/api/copia':
            return self.reply(200, guardado.copy(), 'application/octet-stream')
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
            if self.path == '/api/padron':
                return self.voters()
            if self.path not in ('/api/buscar', '/api/comprobar', *ACTIONS):
                return self.send_error(404)
            data = json.loads(self.rfile.read(min(self.length(), 1 << 20)))
            if self.path == '/api/buscar':
                return self.search(data)
            if self.path == '/api/comprobar':
                require_tor()
                return self.stream(None, None, samples())
            self.reply(200, ACTIONS[self.path](data))
        except (ValueError, KeyError, ToolError, sqlite3.Error) as e:
            self.reply(400, {'error': str(e)})

    def search(self, data):
        kind, area = data['tipo'], where(data)
        value = clean(kind, data['valor'])
        require_tor()
        engines = {t['id']: t['motores'][kind] for t in CATALOG if t['id'] in data['herramientas'] and kind in t.get('motores', {})
                   and not (TOR.hidden and t.get('sin_tor'))}
        if kind == 'nombre' and padron.identity(value):
            engines = {name: engine for name, engine in engines.items() if name == 'padron'}
            if not engines:
                raise ValueError('Una cédula solo se busca en el padrón de Costa Rica: hay que cargar su archivo y dejarlo marcado.')
        if not engines:
            raise ValueError('Ninguna de las herramientas marcadas acepta la red Tor. Solo funcionan con «Ocultar mi IP» apagado.')
        self.stream(kind, value, engines, area)

    def receive(self, path):
        left = self.length()
        if not 0 < left <= 200 << 20:
            raise ValueError('El archivo está vacío o pesa más de 200 MB.')
        with path.open('wb') as out:
            while left:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    raise ValueError('El archivo no llegó completo.')
                out.write(chunk)
                left -= len(chunk)

    def voters(self):
        with scratch() as tmp:
            path = Path(tmp) / 'padron.zip'
            self.receive(path)
            padron.check(path)
            require_idle()
            voters_file().parent.mkdir(parents=True, exist_ok=True)
            path.replace(voters_file())
        self.reply(200, None)

    def image(self):
        with scratch() as tmp:
            path = Path(tmp) / 'imagen'
            self.receive(path)
            name = unquote(self.headers.get('X-Nombre', ''))[:200] or 'Archivo'
            self.stream('archivo', name, {'exiftool': lambda q, run: exiftool(path, run)})

    def stream(self, kind, value, engines, area=Area()):
        shown = area.label(value) if kind == 'nombre' else value
        number = kind and guardado.start(kind, shown, TOR.hidden)
        before = number and guardado.previous(number)
        search, complete = Search(engines, value, area), False
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-ndjson')
            self.end_headers()
            self.wfile.write(json.dumps({'tipo': 'inicio', 'id': number, 'valor': shown, 'antes': before}).encode() + b'\n')
            for event in search:
                self.wfile.write(event.encode() + b'\n')
            complete = not search.stopped
        except ConnectionError:
            pass
        finally:
            search.cancel()
            remember(search.ends, sample=not kind)
            if number:
                guardado.finish(number, complete, search.ends, list(search.found.values()))


def find_links(data):
    value, area = clean(data['tipo'], data['valor']), where(data)
    guardado.visit(data['tipo'], area.label(value) if data['tipo'] == 'nombre' else value, TOR.hidden)
    return {'valor': value, 'enlaces': links(data['tipo'], picture(value) if data['tipo'] == 'imagen' else value, area)}


def drop_voters():
    require_idle()
    voters_file().unlink(missing_ok=True)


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
    '/api/pais': lambda d: guardado.set_setting('pais', where(d).country),
    '/api/padron/quitar': lambda d: drop_voters(),
    '/api/padron/pagina': lambda d: webbrowser.open(VOTERS_PAGE),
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
            RUNNING.add(browser('privada', *TOR.browser_flags(HOME / 'privada'), *map(without_google, urls), programs=CHROME))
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
        TOR.start()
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
