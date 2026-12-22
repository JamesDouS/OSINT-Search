import base64
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
import zlib
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILE = ROOT / 'mis-datos/panel.db'
COST = 2 ** 17
LOCK = threading.RLock()
key = None
STATES = ('sin confirmar', 'confirmado', 'descartado')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS busquedas (
    id INTEGER PRIMARY KEY, tipo TEXT, valor TEXT, fecha TEXT, oculta INTEGER, guardada INTEGER DEFAULT 0, completa INTEGER DEFAULT 0,
    total INTEGER, herramientas TEXT, hallazgos BLOB);
CREATE TABLE IF NOT EXISTS personas (id INTEGER PRIMARY KEY, nombre TEXT, notas TEXT, creada TEXT);
CREATE TABLE IF NOT EXISTS datos (
    id INTEGER PRIMARY KEY, persona INTEGER NOT NULL REFERENCES personas ON DELETE CASCADE, tipo TEXT, valor TEXT, url TEXT,
    detalles TEXT, origen TEXT, fecha TEXT, estado TEXT, nota TEXT DEFAULT '', UNIQUE (persona, tipo, valor, url));
CREATE TABLE IF NOT EXISTS ajustes (nombre TEXT PRIMARY KEY, valor TEXT);
'''


@contextmanager
def database():
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, closing(sqlite3.connect(':memory:' if key else FILE, timeout=20)) as db:
        if key:
            db.deserialize(read(key))
        db.row_factory = sqlite3.Row
        db.executescript('PRAGMA foreign_keys = ON; PRAGMA secure_delete = ON;' + SCHEMA)
        with db:
            yield db
        if key and db.total_changes:
            write(db.serialize(), key)


def locked():
    with LOCK:
        if key or not FILE.exists():
            return False
        with FILE.open('rb') as f:
            return f.read(16) not in (b'', b'SQLite format 3\0')


def make_key(password, salt):
    sys.path.append(str(ROOT / 'herramientas/spiderfoot/paquetes'))
    from cryptography.fernet import Fernet
    secret = hashlib.scrypt(password.encode(), salt=salt, n=COST, r=8, p=1, maxmem=COST * 2048, dklen=32)
    return salt, Fernet(base64.urlsafe_b64encode(secret))


def read(k):
    from cryptography.fernet import InvalidToken
    try:
        return k[1].decrypt(FILE.read_bytes()[16:])
    except InvalidToken:
        raise ValueError('Contraseña incorrecta.') from None


def write(image, k):
    new = FILE.with_suffix('.nuevo')
    try:
        with new.open('wb') as f:
            f.write(k[0] + k[1].encrypt(image) if k else image)
            f.flush()
            os.fsync(f.fileno())
        for tries in range(20, 0, -1):
            try:
                return os.replace(new, FILE)
            except PermissionError:
                if tries == 1:
                    raise
                time.sleep(.2)
    finally:
        new.unlink(missing_ok=True)


def unlock(password):
    global key
    with LOCK:
        k = make_key(password, FILE.read_bytes()[:16])
        read(k)
        key = k


def protect(old, new):
    global key
    if new and len(new) < 8:
        raise ValueError('La contraseña debe tener al menos 8 caracteres.')
    with LOCK:
        if key:
            read(make_key(old, key[0]))
        with database() as db:
            image = db.serialize()
        k = make_key(new, os.urandom(16)) if new else None
        write(image, k)
        key = k


def copy():
    with database():
        return FILE.read_bytes()


def now():
    return datetime.now().isoformat(timespec='seconds')


def start(kind, value, hidden):
    with database() as db:
        return db.execute('INSERT INTO busquedas (tipo, valor, fecha, oculta, total) VALUES (?, ?, ?, ?, 0)',
                          (kind, value, now(), hidden)).lastrowid


def finish(number, complete, ends, found):
    with database() as db:
        db.execute('UPDATE busquedas SET completa = ?, total = ?, herramientas = ?, hallazgos = ? WHERE id = ?', (
            complete, sum(not f['dudoso'] for f in found), json.dumps(ends), zlib.compress(json.dumps(found).encode()), number))


def visit(kind, value, hidden):
    with database() as db:
        last = db.execute('SELECT tipo, valor FROM busquedas ORDER BY id DESC LIMIT 1').fetchone()
        if not last or tuple(last) != (kind, value):
            db.execute('INSERT INTO busquedas (tipo, valor, fecha, oculta, completa) VALUES (?, ?, ?, ?, 1)', (kind, value, now(), hidden))


def history():
    with database() as db:
        return [dict(row) for row in db.execute(
            'SELECT id, tipo, valor, fecha, oculta, guardada, completa, total FROM busquedas ORDER BY id DESC')]


def search(number):
    with database() as db:
        row = db.execute('SELECT * FROM busquedas WHERE id = ?', (number,)).fetchone()
    if not row:
        raise ValueError('Esa búsqueda ya no está en el historial.')
    return {**dict(row), 'herramientas': json.loads(row['herramientas'] or '[]'),
            'hallazgos': json.loads(zlib.decompress(row['hallazgos'])) if row['hallazgos'] else [], 'antes': previous(number)}


def previous(number):
    with database() as db:
        row = db.execute('SELECT antes.* FROM busquedas esta JOIN busquedas antes USING (tipo, valor) WHERE esta.id = ? AND antes.id < esta.id '
                         "AND antes.completa AND antes.hallazgos IS NOT NULL AND tipo != 'archivo' ORDER BY antes.id DESC LIMIT 1", (number,)).fetchone()
    return row and {'fecha': row['fecha'], 'herramientas': [e['herramienta'] for e in json.loads(row['herramientas']) if not e['error']],
                    'ids': [f['id'] for f in json.loads(zlib.decompress(row['hallazgos']))]}


def keep(number, on):
    with database() as db:
        db.execute('UPDATE busquedas SET guardada = ? WHERE id = ?', (bool(on), number))


def forget(number):
    with database() as db:
        db.execute('DELETE FROM busquedas WHERE id = ?', (number,))


def clear_history():
    with database() as db:
        db.execute('DELETE FROM busquedas WHERE NOT guardada')
        db.commit()
        db.execute('VACUUM')


def people():
    with database() as db:
        facts = defaultdict(list)
        for row in db.execute('SELECT * FROM datos ORDER BY tipo, id'):
            facts[row['persona']].append({**dict(row), 'detalles': json.loads(row['detalles'])})
        return [{**dict(row), 'datos': facts[row['id']]} for row in db.execute('SELECT * FROM personas ORDER BY nombre COLLATE NOCASE')]


def save_person(number, name, notes):
    name = str(name).strip()[:200]
    if not name:
        raise ValueError('Falta el nombre de la ficha.')
    with database() as db:
        if number is None:
            return db.execute('INSERT INTO personas (nombre, notas, creada) VALUES (?, ?, ?)', (name, notes, now())).lastrowid
        db.execute('UPDATE personas SET nombre = ?, notas = ? WHERE id = ?', (name, notes, number))
        return number


def delete_person(number):
    with database() as db:
        db.execute('DELETE FROM personas WHERE id = ?', (number,))


def add_fact(persona, tipo, valor, url, detalles, origen):
    valor = str(valor).strip()
    if not valor:
        raise ValueError('Falta el dato que se va a añadir.')
    if url and not re.match(r'https?://', url):
        raise ValueError('El enlace debe empezar por https://.')
    try:
        with database() as db:
            return db.execute('INSERT INTO datos (persona, tipo, valor, url, detalles, origen, fecha, estado) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (
                persona, tipo, valor, url or '', json.dumps(detalles), origen, now(), STATES[0])).lastrowid
    except sqlite3.IntegrityError as e:
        raise ValueError('Ese dato ya está en la ficha.' if 'UNIQUE' in str(e) else 'Esa ficha ya no existe.') from None


def update_fact(number, state, note):
    if state not in STATES:
        raise ValueError('Estado desconocido.')
    with database() as db:
        db.execute('UPDATE datos SET estado = ?, nota = ? WHERE id = ?', (state, str(note).strip(), number))


def delete_fact(number):
    with database() as db:
        db.execute('DELETE FROM datos WHERE id = ?', (number,))


def setting(name, default):
    with database() as db:
        row = db.execute('SELECT valor FROM ajustes WHERE nombre = ?', (name,)).fetchone()
    return json.loads(row['valor']) if row else default


def set_setting(name, value):
    with database() as db:
        db.execute('INSERT OR REPLACE INTO ajustes VALUES (?, ?)', (name, json.dumps(value)))
