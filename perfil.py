import html
import json
import re
import sys

import requests
from socid_extractor import extract
from socid_extractor.cli import jsonify_info
from socid_extractor.main import HEADERS, mutate_url

WALL = re.compile(r'\b(?:log ?in|sign ?(?:in|up)|inici(?:a|ar) sesi|not found|just a moment|access denied|error)\b', re.I)


def meta(page, name):
    for tag in re.findall(r'<meta\b[^>]*>', page):
        if re.search(rf'(?:property|name)=["\']{name}["\']', tag) and (text := re.search(r'content=(["\'])(.*?)\1', tag, re.S)):
            return html.unescape(text[2]).strip()
    return ''


def summary(page):
    title = meta(page, 'og:title')
    if not title or title == meta(page, 'og:site_name') or WALL.search(title):
        return {}
    name = re.search(r'class="p-name\b[^>]*>\s*([^<\s][^<]*?)\s*<', page)
    return {'fullname': html.unescape(name[1]) if name else re.split(r' \(@| [•|-] ', title)[0], 'bio': meta(page, 'og:description')}


def own_links(url, page):
    tags = [tag for tag in re.findall(r'<a\b[^>]*>', page) if re.search(r'\brel="[^"]*\bme\b', tag)]
    links = [html.unescape(link[1]) for tag in tags if (link := re.search(r'\bhref="(https?://[^"]+)', tag))]
    if 'linktr.ee/' in url and (data := re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)):
        links += [row['url'] for row in json.loads(data[1])['props']['pageProps'].get('links') or [] if row.get('url')]
    return {'own_links': links} if links else {}


def read(address, headers):
    try:
        answer = requests.get(address, headers={**HEADERS, **headers}, timeout=30, params={'ucbcb': 1} if 'youtube.com' in address else None)
        if 'charset' not in answer.headers.get('content-type', ''):
            answer.encoding = 'utf-8'
        return answer.status_code, answer.text
    except requests.RequestException:
        return 0, ''


def show(address, state, info):
    print(json.dumps({'url': address, 'estado': state, 'info': info}), flush=True)


def main(url):
    first, known = None, False
    for address, headers in [(url, {}), *((to, dict(extra)) for to, extra in mutate_url(url) if 'facebook' not in to)]:
        state, page = read(address, headers)
        first = first or (state, page)
        info = {} if '/api/' in address and page[:1] not in '{[' else jsonify_info(extract(page, request_url=address))
        known = known or bool(info)
        show(address, state, info)
    state, page = first
    if state == 200:
        show(url, state, {**({} if known else summary(page)), **own_links(url, page)})


if __name__ == '__main__':
    main(sys.argv[1])
