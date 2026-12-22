import os
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import requests

LIST = 'https://raw.githubusercontent.com/WebBreacher/WhatsMyName/main/wmn-data.json'
AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0'
AT_ONCE = 40 if 'HTTPS_PROXY' in os.environ else 10


def sites():
    with requests.Session() as session:
        session.mount('https://', requests.adapters.HTTPAdapter(max_retries=3))
        return session.get(LIST, timeout=60).json()['sites']


def ask(site, user):
    body = site.get('post_body')
    try:
        r = requests.request('POST' if body else 'GET', site['uri_check'].replace('{account}', quote(user)),
                             data=body and body.replace('{account}', user).encode(), headers={'User-Agent': AGENT, **site.get('headers', {})},
                             timeout=15, allow_redirects=False)
        text = r.content.decode(r.encoding or 'utf-8', 'replace')
    except Exception:
        return None
    if r.status_code == site['e_code'] and site['e_string'] in text:
        return True
    if r.status_code == site['m_code'] and (site['m_code'] != site['e_code'] or site['m_string'] in text):
        return False
    return None


def main(user, decoy):
    pending = [site for site in sites() if site.get('valid', True)]
    for name in (user, decoy):
        print(f'[*] Checking username {name} on:', flush=True)

        def look(site):
            account = ''.join(c for c in name if c not in site.get('strip_bad_char', ''))
            there = ask(site, account)
            if there:
                print(f'[+] {site["name"]}: {site.get("uri_pretty", site["uri_check"]).replace("{account}", account)}\n', end='', flush=True)
            elif there is None:
                print(f'[-] {site["name"]}: no contestó\n', end='', flush=True)
            return there
        with ThreadPoolExecutor(AT_ONCE) as pool:
            pending = [site for site, there in zip(pending, pool.map(look, pending)) if there]


if __name__ == '__main__':
    main(*sys.argv[1:])
