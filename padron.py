import io
import re
import unicodedata
import zipfile
from itertools import islice

WRONG = 'No es el padrón de Costa Rica. Tiene que ser el ZIP que se descarga del TSE, sin descomprimir.'
ROW = re.compile(rb'\d{9},\d{6},(?:[^,]*,){5}')


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c)).upper()


FOLD = bytes(ord(c) if len(c := fold(chr(i))) == 1 and ord(c) < 256 else i for i in range(256))


def identity(text):
    m = re.fullmatch(r'0?(\d)[\s-](\d{1,4})[\s-](\d{1,4})|0?(\d{9})', text.strip())
    return '' if not m else m[4] or m[1] + m[2].zfill(4) + m[3].zfill(4)


def words(raw):
    return re.findall(rb'[A-Z0-9]+', raw)


def parts(z):
    files = [f for f in z.infolist() if f.filename.lower().endswith('.txt')]
    places = next((f for f in files if 'distelec' in f.filename.lower()), None)
    return max((f for f in files if f is not places), key=lambda f: f.file_size, default=None), places


def check(path):
    try:
        with zipfile.ZipFile(path) as z:
            people, places = parts(z)
            good = people and places and any(map(ROW.match, islice(z.open(people), 5)))
    except (zipfile.BadZipFile, RuntimeError):
        good = False
    if not good:
        raise ValueError(WRONG)


def find(path, name, stopped):
    card = identity(name).encode()
    wanted = [card] if card else words(fold(name).encode('latin-1', 'ignore'))
    if not wanted:
        return
    longest = max(wanted, key=len)
    with zipfile.ZipFile(path) as z:
        people, places = parts(z)
        towns = {}
        for line in z.read(places).decode('latin-1').splitlines():
            code, *town = (part.strip() for part in line.split(','))
            towns[code] = ', '.join(reversed(town)).title()
        with io.BufferedReader(z.open(people), 1 << 20) as rows:
            for row in rows:
                folded = row.translate(FOLD)
                if longest not in folded:
                    continue
                if stopped():
                    return
                fields = folded.split(b',')
                known = fields[:1] if card else words(b' '.join(fields[-3:]))
                if all(word in known for word in wanted):
                    number, code, *_, given, first, last = row.decode('latin-1').split(',')
                    yield f'{number[0]}-{number[1:5]}-{number[5:]}', ' '.join(f'{given} {first} {last}'.split()).title(), towns.get(code, '')
