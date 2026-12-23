import asyncio
import hashlib
import http.client
import io
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote, unquote

import cuentas
import guardado
import panel
import red
import test_padron


TMP = tempfile.TemporaryDirectory(prefix='panel-prueba-')


def setUpModule():
    panel.HOME, guardado.FILE = Path(TMP.name), Path(TMP.name) / 'mis-datos/panel.db'


def tearDownModule():
    TMP.cleanup()


class FakeRun:
    def __init__(self, output='', files=None):
        self.outputs = [*output] if isinstance(output, list) else [output]
        self.files, self.calls, self.missed, self.notice = files or {}, [], 0, ''
        self.area, self.search = panel.Area(), SimpleNamespace(stopped=False)
        self.tmp = Path(tempfile.mkdtemp(dir=TMP.name))

    @property
    def args(self):
        return self.calls[-1]

    def __call__(self, tool, *args, **kw):
        self.calls.append([str(a) for a in args])
        for name, text in self.files.items():
            (self.tmp / name).write_text(text, encoding='utf-8')
        return iter(self.outputs.pop(0).splitlines())


def recon_run(output, table, *rows):
    run = FakeRun(output)
    folder = panel.HOME / '.recon-ng/workspaces' / f'panel_{run.tmp.name}'
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder / 'data.db')) as db:
        db.execute(f'CREATE TABLE {table} ({", ".join(rows[0])})')
        for row in rows:
            db.execute(f'INSERT INTO {table} VALUES ({", ".join("?" * len(row))})', list(row.values()))
        db.commit()
    return run


def lite(*rows):
    return ''.join(f'''<a rel="nofollow" href="//duckduckgo.com/l/?uddg={quote(url, safe='')}&amp;rut=1" class='result-link'>{title}</a></td></tr>
        <tr><td class='result-snippet'>{about}</td></tr>''' for url, title, about in rows)


def titles(findings, group):
    return [f['titulo'] for f in findings if f['grupo'] == group]


def final_items(engines, value='octocat'):
    events = [json.loads(e) for e in panel.Search(engines, value) if e]
    return {e['titulo']: e for e in events if e['tipo'] == 'hallazgo'}


SHERLOCK = ['''[*] Checking username octocat on:
[-] 1337x: Blocked by bot detection (proxy may help)
[-] About.me: Not Found!
[+] GitHub: https://www.github.com/octocat
[-] HackerOne: Error Connecting
[-] Pinkbike: Illegal Username Format For This Site!
[+] TikTok: https://www.tiktok.com/@octocat
[*] Search completed with 2 results''', f'''[*] Checking username {panel.DECOY} on:
[-] GitHub: Error Connecting
[+] TikTok: https://www.tiktok.com/@{panel.DECOY}
[*] Search completed with 1 results''']

MAIGRET = ['''[-] Starting a search on top 510 sites from the Maigret database...
[*] Checking username octocat on:
[+] Substack: https://substack.com/@octocat
 ├─uid: 34899643
 ├─username: octocat
 ├─fullname: Octocat
 ├─created_at: 1505980814
 ├─is_verified: False
 ├─is_banned: False
 ├─is_pro: True
 ├─github_username: octo
 └─follower_count: 33
[+] Weebly: https://octocat.weebly.com/
[!] Too many errors of type "Bot protection" (10.0%)
[!] Too many errors of type "Access denied" (4.31%). It's recommended to use --cloudflare-bypass''', f'''[-] Starting a search on top 2 sites from the Maigret database...
[*] Checking username {panel.DECOY} on:
[!] Too many errors of type "Bot protection" (50.0%)
[*] Short text report:''']


class Usuarios(unittest.TestCase):
    def test_sitio_que_encuentra_al_usuario_inventado_queda_dudoso(self):
        items = final_items({'sherlock': lambda q, run: panel.sherlock(q, FakeRun(SHERLOCK))})
        self.assertFalse(items['GitHub']['dudoso'])
        self.assertTrue(items['TikTok']['dudoso'])

    def test_otra_herramienta_fiable_rescata_un_dudoso(self):
        good = '[*] Checking username octocat on:\n[+] TikTok: https://www.tiktok.com/@octocat'
        items = final_items({'sherlock': lambda q, run: panel.sherlock(q, FakeRun(SHERLOCK)),
                             'maigret': lambda q, run: panel.maigret(q, FakeRun(good))})
        self.assertFalse(items['TikTok']['dudoso'])
        self.assertEqual(items['TikTok']['por'], ['maigret'])

    def test_al_inventado_solo_se_le_busca_donde_aparecio_el_usuario(self):
        for engine, output, sites in ((panel.sherlock, SHERLOCK, ['GitHub', 'TikTok']), (panel.maigret, MAIGRET, ['Substack', 'Weebly'])):
            with self.subTest(engine=engine.__name__):
                run = FakeRun(output)
                list(engine('octocat', run))
                first, second = run.calls
                self.assertEqual((first[0], second[0]), ('octocat', panel.DECOY))
                self.assertNotIn(panel.DECOY, first)
                self.assertEqual([site for option, site in zip(second, second[1:]) if option == '--site'], sites)
                nobody = FakeRun('[*] Checking username octocat on:')
                list(engine('octocat', nobody))
                self.assertEqual(len(nobody.calls), 1, 'sin sitios que comprobar volvería a preguntar en todos')

    @unittest.skipUnless((panel.TOOLS / 'recon-ng').exists(), 'faltan las herramientas: construir.ps1')
    def test_whatsmyname_distingue_esta_no_esta_y_no_se_sabe(self):
        sys.path.append(str(panel.TOOLS / 'recon-ng/paquetes'))
        self.addCleanup(sys.path.pop)
        import sitios
        asked = []

        class Web(BaseHTTPRequestHandler):
            def do_GET(self):
                body = self.rfile.read(int(self.headers.get('Content-Length') or 0)).decode()
                _, site, user = f'{self.path}{body}'.split('/')
                asked.append((site, user))
                here, gone = (200, 'perfil'), (404, 'nadie')
                code, text = {'esta': here if user == 'ana.p' else gone, 'miente': here, 'otro-codigo': gone,
                              'mismo-codigo': (200, 'nadie'), 'bloquea': (403, 'perfil'), 'cambio': (200, 'página nueva'),
                              'formulario': here if self.headers['Content-Type'] == 'x/y' else gone,
                              'sin-puntos': here if user == 'anap' else gone, 'redirige': (302, 'nadie')}[site]
                self.send_response(code)
                self.send_header('Location', '/miente/x')
                self.end_headers()
                self.wfile.write(text.encode())
            do_POST = do_GET

            def log_message(self, *args):
                pass
        web = ThreadingHTTPServer(('127.0.0.1', 0), Web)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        root = f'http://127.0.0.1:{web.server_port}'
        entry = {'e_code': 200, 'e_string': 'perfil', 'm_code': 404, 'm_string': 'nadie', 'cat': 'social', 'known': ['a', 'b']}
        listed = [{**entry, 'name': name, 'uri_check': f'{root}/{name}/{{account}}'} for name in ('esta', 'miente', 'otro-codigo', 'bloquea', 'cambio', 'redirige')] + [
            {**entry, 'name': 'mismo-codigo', 'uri_check': f'{root}/mismo-codigo/{{account}}', 'm_code': 200},
            {**entry, 'name': 'formulario', 'uri_check': f'{root}/formulario', 'uri_pretty': 'https://example.com/{account}', 'post_body': '/{account}', 'headers': {'Content-Type': 'x/y'}},
            {**entry, 'name': 'sin-puntos', 'uri_check': f'{root}/sin-puntos/{{account}}', 'strip_bad_char': '.'},
            {**entry, 'name': 'caido', 'uri_check': 'http://127.0.0.1:9/{account}'},
            {**entry, 'name': 'retirado', 'uri_check': f'{root}/retirado/{{account}}', 'valid': False}]
        with mock.patch.object(sitios, 'sites', return_value=listed), redirect_stdout(io.StringIO()) as out:
            sitios.main('ana.p', 'nadie1')
        first, second = out.getvalue().split('[*] Checking username nadie1 on:\n')
        self.assertEqual(sorted(first.splitlines()), sorted([
            '[*] Checking username ana.p on:', f'[+] esta: {root}/esta/ana.p', f'[+] miente: {root}/miente/ana.p',
            '[+] formulario: https://example.com/ana.p', f'[+] sin-puntos: {root}/sin-puntos/anap',
            *(f'[-] {name}: no contestó' for name in ('bloquea', 'cambio', 'redirige', 'caido'))]))
        self.assertEqual(sorted(second.splitlines()), ['[+] formulario: https://example.com/nadie1', f'[+] miente: {root}/miente/nadie1'])
        self.assertEqual(sorted(site for site, user in asked if user == 'nadie1'), ['esta', 'formulario', 'miente', 'sin-puntos'])

    def test_cuenta_los_sitios_que_no_contestaron_por_el_usuario_real(self):
        for engine, run, missed in ((panel.sherlock, FakeRun(SHERLOCK), 2), (panel.maigret, FakeRun(MAIGRET), 73),
                                    (panel.whatsmyname, FakeRun(f'[*] Checking username octocat on:\n[-] A: no contestó\n[*] Checking username {panel.DECOY} on:\n[-] B: no contestó'), 1)):
            with self.subTest(engine=engine.__name__):
                list(engine('octocat', run))
                self.assertEqual(run.missed, missed)

    def test_mismo_sitio_con_direcciones_distintas_es_una_sola_ficha(self):
        def one(q, run):
            yield panel.profile('Flickr', 'https://www.flickr.com/people/octocat', q)
            yield panel.profile('Itch.io', 'https://octocat.itch.io/', q)

        def two(q, run):
            yield panel.profile('flickr', 'https://flickr.com/photos/octocat/', q)
            yield panel.profile('itch', 'https://itch.io/profile/octocat', q)
        events = [json.loads(e) for e in panel.Search({'uno': one, 'dos': two}, 'octocat') if e]
        last = {e['id']: e for e in events if e['tipo'] == 'hallazgo'}
        self.assertEqual(len(last), 2)
        self.assertTrue(all(sorted(e['por']) == ['dos', 'uno'] and len(e['urls']) == 2 for e in last.values()))

    def test_maigret_adjunta_los_datos_al_perfil_correcto(self):
        found = list(panel.maigret('octocat', FakeRun(MAIGRET)))
        self.assertEqual([f['titulo'] for f in found], ['Substack', 'Weebly'])
        self.assertEqual(found[0]['datos'], {'ID': '34899643', 'Nombre': 'Octocat', 'Cuenta creada': '2017-09-21 08:00 UTC',
                                             'Verificada': 'No', 'is pro': 'Sí', 'Usuario en github': 'octo', 'Seguidores': '33'})
        self.assertEqual(found[1]['datos'], {})

    def asking(self, engine, *answers, who='octocat'):
        self.run_ = FakeRun()
        with mock.patch.object(panel, 'fetch_json', side_effect=answers) as fetch:
            found = list(engine(who, self.run_))
        self.asked = [unquote(call.args[0]) for call in fetch.call_args_list]
        return found

    def test_duckduckgo_solo_confirma_la_cuenta_exacta(self):
        found = self.asking(
            panel.duck_user,
            lite(('https://www.instagram.com/octocat.adrie/', 'Adrie (@octocat.adrie) • Instagram photos', ''),
                 ('https://www.instagram.com/octocat/reels/', 'Octo (@octocat) • Instagram', 'x'),
                 ('https://www.instagram.com/octocat/', 'Octo Cat (@octocat) • Instagram photos and videos', '5 Followers, @<b>octocat</b>')),
            lite(), lite(('https://www.facebook.com/GitHub/videos/my-octocat/326304391510748/', 'Octocat - Facebook', '')),
            lite(('https://www.tiktok.com/@Octocat/video/77', 'Baile | TikTok', 'x')), lite(), lite())
        self.assertEqual([(f['clave'], f['url'], f['datos']) for f in found], [
            ('instagram.com', 'https://www.instagram.com/octocat', {'Nombre': 'Octo Cat', 'Descripción': '5 Followers, @octocat'}),
            ('tiktok.com', 'https://www.tiktok.com/@Octocat', {})], 'un video prueba que la cuenta existe, pero su título no es el nombre')
        self.assertEqual([url.partition('q=')[2] for url in self.asked], [
            '"octocat" site:instagram.com', '"octocat" site:facebook.com', 'site:facebook.com/octocat', '"octocat" site:tiktok.com',
            '"octocat" site:x.com', 'site:x.com/octocat'])

    def test_menciones_da_solo_las_paginas_que_llevan_el_dato(self):
        found = self.asking(
            panel.mentions('correo'),
            lite(('https://example.org/equipo', 'Equipo', 'Escribir a <b>ana@example.com</b>'), ('https://example.org/otra', 'Otra', 'ana en example')),
            lite(('https://example.org/equipo/', 'Equipo', 'ana@example.com'), ('https://example.org/a.pdf', 'Acta', 'ANA@example.com')), who='ana@example.com')
        self.assertEqual([(f['titulo'], f['url'], f['clave']) for f in found], [
            ('Equipo', 'https://example.org/equipo', 'example.org/equipo'), ('Equipo', 'https://example.org/equipo/', 'example.org/equipo'),
            ('Acta', 'https://example.org/a.pdf', 'example.org/a.pdf')])
        self.assertEqual([url.partition('q=')[2] for url in self.asked], ['"ana@example.com"', '"ana@example.com" filetype:pdf'])

    def test_menciones_de_un_telefono_lo_busca_como_se_escribe_en_el_pais(self):
        found = self.asking(panel.mentions('telefono'), lite(('https://example.org/', 'Taller', 'Tel. 2222-3333')),
                            lite(('https://example.org/b', 'Otro', '2222-3334')), lite(), who='+50622223333')
        self.assertEqual([f['titulo'] for f in found], ['Taller'])
        self.assertEqual([url.partition('q=')[2] for url in self.asked], ['"+50622223333"', '"2222-3333"', '"2222 3333"'])

    def test_menciones_de_un_nombre_usa_el_lugar_y_el_pais(self):
        run = FakeRun()
        run.area = panel.Area('CR', ('Costa Rica',), 'Heredia')
        with mock.patch.object(panel, 'fetch_json', return_value=lite(('https://example.org/', 'Pérez, Ana', 'x'), ('https://example.org/c', 'Ana Soto', 'x'))) as fetch:
            found = list(panel.mentions('nombre')('Ana Pérez', run))
        self.assertEqual({f['titulo'] for f in found}, {'Pérez, Ana'})
        self.assertTrue(all('"Ana Pérez" Heredia Costa Rica' in unquote(call.args[0]) for call in fetch.call_args_list))

    def test_duckduckgo_no_insiste_si_pide_un_captcha(self):
        with mock.patch.object(panel, 'fetch_json', return_value='<div class="anomaly-modal__title">') as fetch, self.assertRaisesRegex(panel.ToolError, 'robot'):
            list(panel.duck_user('octocat', FakeRun()))
        fetch.assert_called_once()

    def test_github_da_los_correos_con_los_que_publico(self):
        rows = [{'author': {'login': 'octocat'}, 'html_url': 'https://github.com/a/b/commit/1', 'commit': {'author': {'name': 'Octo Cat', 'email': mail}}}
                for mail in ('octo@example.com', '1+octocat@users.noreply.github.com', 'octocat@mac.local', 'sin arroba', 'octo@example.com')]
        with mock.patch.object(panel, 'fetch_json', return_value={'items': rows}) as fetch:
            items = final_items({'github': panel.github_user})
        self.assertTrue(fetch.call_args.args[0].endswith('q=author:octocat'))
        self.assertEqual({mail: (item['grupo'], item['urls'], item['datos']) for mail, item in items.items()}, {
            'octo@example.com': ('Correos', ['https://github.com/a/b/commit/1'], {'Nombre': 'Octo Cat', 'Usuario': 'octocat'})})
        self.assertEqual(self.asking(panel.github_user, None), [], 'GitHub responde 422 cuando ese usuario no existe')

    def test_correos_probables_solo_da_los_que_alguien_confirma(self):
        def answer(url, body=None, **options):
            if 'gravatar' in url:
                there = url.endswith(f'/{hashlib.md5(b"octocat@gmail.com").hexdigest()}.json')
                return {'entry': [{'displayName': 'Octo Cat', 'preferredUsername': 'octo', 'profileUrl': 'https://gravatar.com/octo'}]} if there else None
            mail = json.loads(body)['Username']
            return {'IfExistsResult': 5 if mail == 'octocat@outlook.com' else 1, 'ThrottleStatus': int(mail.endswith('@yahoo.com'))}
        run = FakeRun()
        with mock.patch.object(panel, 'fetch_json', side_effect=answer):
            found = list(panel.likely_mails('octocat', run))
        self.assertEqual([(f['grupo'], f['titulo'], f['url'], f['datos']) for f in found], [
            ('Correos posibles', 'octocat@gmail.com', 'https://gravatar.com/octo', {'Comprobado en': 'Gravatar', 'Nombre': 'Octo Cat', 'Usuario': 'octo'}),
            ('Correos posibles', 'octocat@outlook.com', None, {'Comprobado en': 'Microsoft'})])
        self.assertEqual(run.missed, 1, 'Microsoft avisa cuando su respuesta no es de fiar')

    def test_un_correo_escrito_en_un_perfil_es_un_resultado(self):
        bio = 'Escribir a Ana.P@example.com, no a @ana@mastodon.example ni a ana@mac.local'
        items = final_items({'x': lambda q, run: iter([
            panel.found('Perfiles', 'Red', 'https://red.example/ana', Biografía=bio),
            panel.found('Perfiles', 'Miente', 'https://otra.example/x', false=True, Biografía='nadie@example.com')])})
        self.assertEqual([(title, item['urls'], item['datos']) for title, item in items.items() if item['grupo'] == 'Correos'],
                         [('ana.p@example.com', ['https://red.example/ana'], {'Publicado en': 'Red'})])

    def test_las_fechas_del_perfil_se_leen_igual_vengan_como_vengan(self):
        for raw, shown in (('1505980814', '2017-09-21 08:00 UTC'), ('1505980814000', '2017-09-21 08:00 UTC'),
                           ('2023-11-10T21:32:06.154Z', '2023-11-10 21:32 UTC'),
                           ('2024-02-18T04:00:07.607-08:00', '2024-02-18 12:00 UTC'),
                           ('2016-08-02 20:33:16+00:00', '2016-08-02 20:33 UTC'),
                           ('2013-10-07T14:31:13', '2013-10-07 14:31'),
                           ('2012-05-30 19:46:58 UTC', '2012-05-30 19:46:58 UTC'),
                           ('2014-11-19', '2014-11-19'), ('Se unió el 19 nov 2014', 'Se unió el 19 nov 2014')):
            self.assertEqual(panel.moment(raw), shown)


MEXICO = panel.Area('MX', ('México', 'Mexico'))


class Nombres(unittest.TestCase):
    def ask(self, engine, *answers, who='Ana Pérez', area=panel.Area()):
        run = FakeRun()
        run.area = area
        with mock.patch.object(panel, 'fetch_json', side_effect=answers) as fetch:
            self.found = list(engine(who, run))
        self.asked = [unquote(call.args[0]) for call in fetch.call_args_list]
        return [(f['titulo'], f['url'], f['datos']) for f in self.found], fetch.call_args_list[0].args[0]

    def test_la_forma_corta_es_el_nombre_y_el_primer_apellido(self):
        for full, short in {'Juan Pérez': None, 'Juan Pérez Mora': 'Juan Pérez', 'Juan Carlos Pérez': 'Juan Pérez', 'Juan Carlos Pérez Mora': 'Juan Pérez',
                            'María de los Ángeles Mora Solís': 'María Mora', 'Juan Xavi Pérez Mora': 'Juan Pérez', 'Juan': None}.items():
            with self.subTest(full=full):
                self.assertEqual(panel.short_name(full), short)

    def test_con_dos_apellidos_pregunta_tambien_por_la_forma_corta(self):
        def actors(*names):
            return {'actors': [{'handle': f'{plain}.example.com', 'displayName': name} for plain, name in names]}
        found, _ = self.ask(panel.bluesky, actors(('uno', 'Ana Pérez Mora')), actors(
            ('uno', 'Ana Pérez Mora'), ('dos', 'ANA PEREZ 🎨'), ('tres', 'Ana Pérez Ruiz'), ('cuatro', 'Ana M. Pérez'), ('cinco', 'Ana Z. Pérez')), who='Ana Pérez Mora')
        self.assertEqual({name for name, _, _ in found}, {'Ana Pérez Mora', 'ANA PEREZ 🎨', 'Ana M. Pérez'}, 'otro segundo apellido es otra persona')
        self.assertEqual([url[-9:] for url in self.asked], ['érez Mora', 'Ana Pérez'])

    def test_con_un_pais_solo_se_pide_gente_de_ese_pais(self):
        self.ask(panel.github_people, {'items': [{'login': 'anap', 'html_url': 'https://github.com/anap'}]}, area=MEXICO)
        self.assertIn('fullname:"Ana Pérez" location:"México" location:"Mexico"', self.asked[0])
        self.assertEqual(self.found[0]['paises'], ['MX'])
        row = {'orcid-id': '1', 'given-names': 'Ana', 'family-names': 'Pérez', 'credit-name': None, 'institution-name': []}
        self.ask(panel.orcid, {'expanded-result': [row]}, area=MEXICO)
        self.assertIn('"Ana Pérez" AND (text:"México" OR text:"Mexico")', self.asked[0])
        self.assertEqual(self.found[0]['paises'], ['MX'])

    def test_solo_con_el_lugar_se_pide_gente_de_ese_lugar(self):
        self.ask(panel.github_people, {'items': []}, area=panel.Area(place='Heredia'))
        self.assertIn('fullname:"Ana Pérez" location:"Heredia"', self.asked[0])

    def test_wikidata_filtra_por_nacionalidad(self):
        who = {'labels': {'es': {'value': 'Ana Pérez'}}, 'descriptions': {}, 'aliases': {}}
        self.ask(panel.wikidata, {'query': {'search': [{'title': 'Q96'}]}}, {'query': {'search': [{'title': 'Q1'}]}}, {'entities': {'Q1': who}}, area=MEXICO)
        self.assertIn('haswbstatement:P297=MX', self.asked[0])
        self.assertIn('haswbstatement:P27=Q96', self.asked[1])
        self.assertEqual(self.found[0]['paises'], ['MX'])

    def test_duckduckgo_da_la_cuenta_de_quien_se_llama_asi_y_no_publicaciones(self):
        found, _ = self.ask(
            panel.duck_people,
            lite(('https://www.instagram.com/anap/?hl=es', 'Ana Pérez (@anap) • Instagram photos and videos', '<b>Ana</b> <b>Pérez</b>, Heredia'),
                 ('https://www.instagram.com/p/DgYyjOUli02/', 'Ana Pérez | - Instagram', 'x'),
                 ('https://www.instagram.com/otra/', 'Eva Soto (@otra) • Instagram photos', 'Con Ana Pérez')),
            lite(('https://www.facebook.com/public/Ana-P%C3%A9rez/', 'Ana Pérez Profiles - Facebook', 'x'),
                 ('https://www.facebook.com/p/Ana-P%C3%A9rez-100083304252414/', 'Ana Pérez - Psicóloga - Facebook', '')),
            lite(('https://www.tiktok.com/@anap/video/75', 'Ofertas de Ana Pérez | TikTok', 'x'), ('https://www.tiktok.com/@ana.p', 'Ana Pérez (@ana.p) | TikTok', '')),
            lite(('https://x.com/anap/status/1', 'Ana Pérez on X: "Hola" / X', '')))
        self.assertEqual(found, [
            ('Ana Pérez', 'https://www.instagram.com/anap', {'Usuario': 'anap', 'Descripción': 'Ana Pérez, Heredia'}),
            ('Ana Pérez - Psicóloga', 'https://www.facebook.com/profile.php?id=100083304252414', {}),
            ('Ana Pérez', 'https://www.tiktok.com/@ana.p', {'Usuario': 'ana.p'})])
        self.assertEqual([url.partition('q=')[2] for url in self.asked], [f'"Ana Pérez" site:{site}' for site in ('instagram.com', 'facebook.com', 'tiktok.com', 'x.com')])

    def test_duckduckgo_pregunta_antes_con_lo_que_distingue_a_la_persona(self):
        page = lite(('https://www.instagram.com/anap/', 'Ana Pérez Mora (@anap) • Instagram', ''), ('https://www.instagram.com/anar/', 'Ana Pérez Ruiz (@anar) • Instagram', ''))
        found, _ = self.ask(panel.duck_people, *[page] * 8, who='Ana Pérez Mora', area=panel.Area('CR', ('Costa Rica',), 'Heredia'))
        self.assertEqual({name for name, _, _ in found}, {'Ana Pérez Mora'}, 'otro segundo apellido es otra persona')
        self.assertEqual([url.partition('q=')[2] for url in self.asked[:2]],
                         ['"Ana Pérez" Mora Heredia Costa Rica site:instagram.com', '"Ana Pérez" site:instagram.com'])

    def test_youtube_da_los_canales_con_ese_nombre(self):
        def channel(name, address, about=()):
            return {'channelRenderer': {'title': {'simpleText': name}, 'navigationEndpoint': {'browseEndpoint': {'canonicalBaseUrl': address}},
                                        **({'descriptionSnippet': {'runs': [{'text': part} for part in about]}} if about else {}), 'videoCountText': {'simpleText': '12 suscriptores'}}}
        answer = json.dumps({'kinds': ['channelRenderer'], 'contents': [{'items': [channel('Ana Pérez', '/@anap', ('Bió', 'loga')), channel('Eva Soto', '/@eva')]},
                                                                      {'items': [channel('Ana Pérez', '/channel/UC1')]}]})
        with mock.patch.object(panel, 'fetch_json', side_effect=lambda url, read, **options: read(io.StringIO(answer))) as fetch:
            found = list(panel.youtube('Ana Pérez', FakeRun()))
        self.assertEqual(json.loads(fetch.call_args.kwargs['body'])['query'], 'Ana Pérez')
        self.assertEqual([(f['titulo'], f['url'], f['datos']) for f in found], [
            ('Ana Pérez', 'https://www.youtube.com/@anap', {'Usuario': 'anap', 'Biografía': 'Bióloga', 'Seguidores': '12 suscriptores'}),
            ('Ana Pérez', 'https://www.youtube.com/channel/UC1', {'Seguidores': '12 suscriptores'})])

    def test_substack_y_flickr_solo_dan_a_quien_se_llama_asi(self):
        row = {'name': 'Ana Pérez', 'handle': 'anap', 'bio': 'Bióloga', 'profile_set_up_at': '2023-06-13T10:00:00.000Z'}
        found, _ = self.ask(panel.substack, {'results': [row, {**row, 'name': 'Eva Soto', 'handle': 'eva', 'bio': None}]})
        self.assertEqual(found, [('Ana Pérez', 'https://substack.com/@anap', {'Usuario': 'anap', 'Biografía': 'Bióloga', 'Cuenta creada': '2023-06-13'})])
        page = ''.join(f'"pathAlias":{alias},"username":"{user}","realname":"{name}","iconfarm":5,' for alias, user, name in (
            ('"anap"', 'Ana \\"P\\"', 'Ana P\\u00e9rez'), ('null', 'Sin direcci\\u00f3n', 'Ana P\\u00e9rez'), ('"eva"', 'eva', 'Eva Soto')))
        found, _ = self.ask(panel.flickr, page)
        self.assertEqual(found, [('Ana Pérez', 'https://www.flickr.com/people/anap/', {'Usuario': 'anap'})])

    def test_las_claves_pgp_dan_el_correo_de_quien_se_llama_asi(self):
        page = ('info:1:2\npub:3706385AD7A440276CF6313E6813FD4CD510A868:1:4096:1463431518::\nuid:Ana P%C3%A9rez <ana@example.com>:1362012255::\n'
                'uid:Ana P%C3%A9rez (trabajo) <ana@example.org>:1362012255::\nuid:Eva Soto <eva@example.com>:1::\nuid:Ana P%C3%A9rez:1::')
        found, _ = self.ask(panel.pgp, page)
        self.assertEqual(found, [('ana@example.com', None, {'Nombre': 'Ana Pérez'}), ('ana@example.org', None, {'Nombre': 'Ana Pérez (trabajo)'})])
        self.assertEqual({f['grupo'] for f in self.found}, {'Correos'})
        self.assertEqual(self.ask(panel.pgp, None)[0], [])

    def test_github_da_tambien_los_correos_publicados_con_ese_nombre(self):
        def commit(name, mail, author=None):
            return {'author': author, 'html_url': 'https://github.com/a/b/commit/1', 'commit': {'author': {'name': name, 'email': mail}}}
        found, _ = self.ask(panel.github_mails, {'items': [commit('Ana Pérez', 'ana@example.com', {'login': 'anap'}), commit('ana perez', 'perez@example.com'),
                                                           commit('Eva Soto', 'eva@example.com')]})
        self.assertEqual([(name, data) for name, _, data in found], [
            ('ana@example.com', {'Nombre': 'Ana Pérez', 'Usuario': 'anap'}), ('perez@example.com', {'Nombre': 'ana perez'})])
        self.assertTrue(self.asked[0].endswith('q=author-name:"Ana Pérez"'), self.asked[0])

    def test_tesis_solo_si_una_misma_persona_se_llama_asi(self):
        def work(number, primary, secondary=()):
            return {'id': f'CR_{number}', 'title': f'Obra {number}', 'authors': {'primary': dict.fromkeys(primary) or [], 'secondary': dict.fromkeys(secondary) or [], 'corporate': []},
                    'formats': ['masterThesis'], 'urls': [{'url': f'https://repositorio.example/{number}'}], 'publicationDates': ['2011'], 'institutions': ['Universidad A']}
        found, _ = self.ask(panel.theses, {'resultCount': 2, 'records': [work(1, ['Pérez Mora, Ana']), work(2, ['Gómez, Ana'], ['Pérez, Luis']), work(3, [], ['Pérez, Ana'])]},
                            area=panel.Area('CR', ('Costa Rica',)))
        self.assertEqual(found, [
            ('Obra 1', 'https://repositorio.example/1', {'Nombre': 'Ana Pérez Mora', 'Tipo': 'Tesis de maestría', 'Fecha': '2011', 'Institución': 'Universidad A'}),
            ('Obra 3', 'https://repositorio.example/3', {'Nombre': 'Ana Pérez', 'Tipo': 'Tesis de maestría', 'Fecha': '2011', 'Institución': 'Universidad A'})])
        self.assertIn('filter[]=network_acronym_str:"CR"', self.asked[0])
        self.assertEqual(self.found[0]['paises'], ['CR'])
        self.assertEqual(self.ask(panel.theses, {'resultCount': 0})[0], [])
        loose = work(4, ['Pérez, Ana'])
        del loose['urls']
        self.assertEqual([url for _, url, _ in self.ask(panel.theses, {'records': [loose]})[0]], [None], 'algunas obras no traen enlace')

    def test_stack_overflow_dice_donde_vive(self):
        row = {'display_name': 'Ana P&#233;rez', 'link': 'https://stackoverflow.com/users/1/ana', 'location': 'Heredia, Costa Rica', 'reputation': 12}
        found, _ = self.ask(panel.stack_overflow, {'items': [row, {**row, 'display_name': 'Ana Gómez'}]})
        self.assertEqual(found, [('Ana Pérez', 'https://stackoverflow.com/users/1/ana', {'Ubicación': 'Heredia, Costa Rica', 'Reputación': '12'})])

    def test_offshore_solo_da_a_quien_se_llama_asi(self):
        rows = [{'id': '1', 'name': 'PEREZ - ANA', 'description': 'Officer node extracted from the Panama Papers data.'}, {'id': '2', 'name': 'ANA GOMEZ', 'description': 'x'}]
        found, _ = self.ask(panel.offshore, {'result': rows})
        self.assertEqual(found, [('PEREZ - ANA', 'https://offshoreleaks.icij.org/nodes/1', {'Fuente': 'Panama Papers'})])

    def test_bluesky_solo_da_a_quien_se_llama_asi(self):
        found, url = self.ask(panel.bluesky, {'actors': [
            {'handle': 'anap.bsky.social', 'displayName': 'Ana PEREZ', 'description': 'Bióloga.\nEscribe', 'createdAt': '2024-11-06T12:47:31.285Z'},
            {'handle': 'perez-ana.example.com', 'displayName': ''},
            {'handle': 'otra.bsky.social', 'displayName': 'Luis Gómez', 'description': 'Trabaja con Ana Pérez', 'createdAt': '2024-11-06T12:47:31.285Z'}]})
        self.assertTrue(url.endswith('q=Ana%20P%C3%A9rez'), url)
        self.assertEqual(found, [
            ('Ana PEREZ', 'https://bsky.app/profile/anap.bsky.social', {'Usuario': 'anap', 'Biografía': 'Bióloga. Escribe', 'Cuenta creada': '2024-11-06'}),
            ('perez-ana.example.com', 'https://bsky.app/profile/perez-ana.example.com', {'Usuario': 'perez-ana.example.com'})])

    def test_mastodon_lee_la_biografia_sin_etiquetas(self):
        row = {'username': 'anap', 'display_name': 'Ana Pérez :gato:', 'url': 'https://red.example/@anap', 'created_at': '2023-04-12T00:00:00.000Z',
               'note': '<p>Bi&oacute;loga.</p><p>Vive en <b>Lima</b></p>'}
        found, _ = self.ask(panel.mastodon, {'accounts': [row, {**row, 'display_name': 'Otra persona', 'username': 'otra'}]})
        self.assertEqual(found, [('Ana Pérez :gato:', 'https://red.example/@anap', {'Usuario': 'anap', 'Biografía': 'Bióloga. Vive en Lima', 'Cuenta creada': '2023-04-12'})])

    def test_github_busca_en_el_nombre_completo(self):
        named = {'login': 'anap', 'html_url': 'https://github.com/anap', 'text_matches': [{'property': 'login', 'fragment': 'anap'}, {'property': 'name', 'fragment': 'Ana Pérez'}]}
        found, url = self.ask(panel.github_people, {'total_count': 2, 'items': [named, {'login': 'otra', 'html_url': 'https://github.com/otra'}]})
        self.assertIn('fullname%3A%22Ana%20P%C3%A9rez%22', url)
        self.assertEqual(found, [('Ana Pérez', 'https://github.com/anap', {'Usuario': 'anap'}), ('otra', 'https://github.com/otra', {'Usuario': 'otra'})])

    def test_wikidata_dice_quien_es_y_no_mezcla_cosas_que_se_llaman_igual(self):
        def entity(name, what, *aliases):
            return {'labels': {'es': {'value': name}} if name else {}, 'descriptions': {'es': {'value': what}} if what else {},
                    'aliases': {'es': [{'value': other} for other in aliases]} if aliases else {}}
        found, url = self.ask(panel.wikidata, {'query': {'search': [{'title': f'Q{n}'} for n in range(1, 5)]}}, {'entities': {
            'Q1': entity('A. P. Ruiz', '', 'Ana Pérez Ruiz'), 'Q2': entity('Ana Pérez', 'atleta peruana'),
            'Q3': entity('Luis Gómez', 'marido de Ana Pérez'), 'Q4': entity('', '')}})
        self.assertIn('haswbstatement%3AP31%3DQ5', url, 'P31=Q5 deja solo a seres humanos')
        self.assertEqual(found, [('A. P. Ruiz', 'https://www.wikidata.org/wiki/Q1', {}),
                                 ('Ana Pérez', 'https://www.wikidata.org/wiki/Q2', {'Descripción': 'atleta peruana'})])
        self.assertEqual(self.ask(panel.wikidata, {'query': {'search': []}})[0], [])

    def test_wikidata_reintenta_cuando_su_buscador_esta_saturado(self):
        busy, nobody = {'error': {'code': 'cirrussearch-too-busy-error'}}, {'query': {'search': []}}
        with mock.patch.object(panel.time, 'sleep'):
            self.assertEqual(self.ask(panel.wikidata, busy, busy, nobody)[0], [])
            with self.assertRaisesRegex(panel.ToolError, 'saturado'):
                self.ask(panel.wikidata, busy, busy, busy)

    def test_orcid_busca_en_el_nombre_y_da_sus_instituciones(self):
        row = {'orcid-id': '0000-0001', 'given-names': 'Ana', 'family-names': 'Pérez', 'credit-name': None, 'institution-name': ['Universidad A', 'Universidad B']}
        found, url = self.ask(panel.orcid, {'expanded-result': [row, {**row, 'orcid-id': '0000-0002', 'family-names': None, 'credit-name': 'A. Pérez', 'institution-name': []}]})
        self.assertIn('given-and-family-names%3A%22Ana%20P%C3%A9rez%22', url)
        self.assertEqual(found, [('Ana Pérez', 'https://orcid.org/0000-0001', {'Instituciones': 'Universidad A, Universidad B'}),
                                 ('A. Pérez', 'https://orcid.org/0000-0002', {})])
        self.assertEqual(self.ask(panel.orcid, {'expanded-result': None, 'num-found': 0})[0], [])

    def test_dos_personas_con_el_mismo_nombre_son_dos_resultados(self):
        rows = [{'login': login, 'html_url': f'https://github.com/{login}'} for login in ('uno', 'dos')]
        with mock.patch.object(panel, 'fetch_json', return_value={'items': rows}):
            events = [json.loads(e) for e in panel.Search({'github': panel.github_people}, 'Ana') if e]
        self.assertEqual(events[-1]['total'], 2)


class Votantes(unittest.TestCase):
    def ask(self, who, place='', people=test_padron.PEOPLE):
        panel.voters_file().parent.mkdir(parents=True, exist_ok=True)
        test_padron.write(panel.voters_file(), people)
        self.addCleanup(panel.voters_file().unlink, missing_ok=True)
        self.run_ = FakeRun()
        self.run_.area = panel.Area(place=place)
        return [(f['titulo'], f['datos']) for f in panel.voters(who, self.run_)]

    def test_primero_quien_se_llama_justo_asi(self):
        self.assertEqual([name for name, _ in self.ask('Mora Pérez')], ['Ana Perez Mora', 'Luis Mora Perez'])
        self.assertEqual([name for name, _ in self.ask('Ana Pérez')], ['Ana Perez Mora', 'Ana Luisa Perez Muñoz'])
        self.assertEqual(self.run_.notice, '')

    def test_da_cedula_y_donde_vota(self):
        self.assertEqual(self.ask('Luis Mora'), [('Luis Mora Perez', {'Cédula': '0-0001-0003', 'Vota en': 'San Pedro, Barva, Heredia'})])

    def test_con_lugar_solo_los_de_ahi_y_dice_cuantos_quedan_fuera(self):
        self.assertEqual([name for name, _ in self.ask('Ana Pérez', 'Heredia')], ['Ana Luisa Perez Muñoz'])
        self.assertIn('1', self.run_.notice)

    def test_si_son_demasiados_avisa_y_dice_como_acotar(self):
        many = [(f'{n:09}', '101001', 'ANA', 'PEREZ', f'M{n:05}') for n in range(panel.MOST_VOTERS + 5)]
        self.assertEqual(len(self.ask('Ana Pérez', people=many)), panel.MOST_VOTERS)
        self.assertIn(str(panel.MOST_VOTERS + 5), self.run_.notice)
        self.assertIn('segundo apellido', self.run_.notice)

    def test_por_cedula_el_lugar_no_esconde_a_la_persona(self):
        self.assertEqual([name for name, _ in self.ask('0-0001-0003', 'Limón')], ['Luis Mora Perez'])

    def test_sin_el_archivo_lo_dice(self):
        with self.assertRaisesRegex(panel.ToolError, 'Falta el archivo'):
            list(panel.voters('Ana Pérez', FakeRun()))


class OtrosDatos(unittest.TestCase):
    def test_holehe_no_confunde_la_leyenda_con_un_sitio(self):
        out = ('**********************\n   test@example.com\n[x] about.me\n[-] adobe.com\n[+] spotify.com\n[x] ebay.com\n'
               '[+] office365.com\n\n[+] Email used, [-] Email not used, [x] Rate limit\n121 websites checked in 2.33 seconds')
        run = FakeRun(out)
        self.assertEqual([f['titulo'] for f in panel.holehe('test@example.com', run)], ['spotify.com', 'office365.com'])
        self.assertEqual(run.missed, 2)
        self.assertIn('-NP', run.args, 'sin -NP inicia recuperaciones de contraseña reales y puede avisar al dueño')

    def test_holehe_solo_pregunta_en_los_sitios_que_aun_contestan(self):
        fake = Path(tempfile.mkdtemp(dir=TMP.name)) / 'holehe'
        fake.mkdir()
        (fake / '__init__.py').touch()
        (fake / 'core.py').write_text('def amazon(): pass\ndef ebay(): pass\ndef get_functions(modules, args): return [amazon, ebay]\n'
                                      'def main(): print([f.__name__ for f in get_functions(1, 2)])')
        out = subprocess.run([sys.executable, *panel.PROGRAMS['holehe'][1:]], capture_output=True, text=True, env={**os.environ, 'PYTHONPATH': str(fake.parent)})
        self.assertEqual(out.stdout.strip(), "['amazon']", out.stderr)

    @unittest.skipUnless((panel.TOOLS / 'holehe').exists(), 'faltan las herramientas: construir.ps1')
    def test_los_sitios_de_holehe_existen_y_ninguno_avisa_al_dueno(self):
        there = {path.stem for path in (panel.TOOLS / 'holehe/paquetes/holehe/modules').rglob('*.py')}
        self.assertLessEqual(set(panel.HOLEHE), there)
        self.assertTrue(set(panel.HOLEHE).isdisjoint({'adobe', 'mail_ru', 'odnoklassniki', 'samsung'}))

    def test_user_scanner_entrega_los_sitios_donde_esta_el_correo(self):
        run = FakeRun('[-] duolingo.com\n[+] dropbox.com\n[x] espn.com')
        self.assertEqual([(f['clave'], f['url']) for f in panel.user_scanner('test@example.com', run)], [('dropbox.com', 'https://dropbox.com')])
        self.assertEqual((run.args, run.missed), (['test@example.com'], 1))

    def test_un_sitio_que_se_rompe_no_impide_preguntar_a_los_demas(self):
        async def answer(status):
            return SimpleNamespace(status=SimpleNamespace(name=status))

        def load(name):
            status = {'si': 'TAKEN', 'no': 'AVAILABLE', 'calla': 'ERROR'}[name.rpartition('.')[2]]
            return SimpleNamespace(validate_x=lambda email: answer(status))

        sites = {f'{name}.com': f'a.{name}' for name in ('roto', 'si', 'no', 'calla')}
        with mock.patch.object(cuentas, 'import_module', load), mock.patch.object(cuentas, 'SITES', sites), redirect_stdout(io.StringIO()) as out:
            asyncio.run(cuentas.main('test@example.com'))
        self.assertEqual(sorted(out.getvalue().splitlines()), ['[+] si.com', '[-] no.com', '[x] calla.com', '[x] roto.com'])

    @unittest.skipUnless((panel.TOOLS / 'user-scanner').exists(), 'faltan las herramientas: construir.ps1')
    def test_user_scanner_no_avisa_al_dueno_del_correo_ni_esquiva_al_guardia(self):
        scanner = panel.TOOLS / 'user-scanner/paquetes/user_scanner'
        loud = (scanner / 'core/helpers.py').read_text('utf-8').split('"email": [')[1].split(']')[0]
        self.assertEqual(len(cuentas.SITES), 44)
        for site, module in cuentas.SITES.items():
            with self.subTest(site=site):
                self.assertNotIn(f'"{module.split(".")[1]}"', loud)
                self.assertNotIn('curl_cffi', (scanner / 'email_scan' / f'{module.replace(".", "/")}.py').read_text('utf-8'))

    def test_xposedornot_dice_de_que_sitio_cuando_y_que_datos_salieron(self):
        leaks = [{'breach': 'Doordash-2026', 'domain': 'doordash.com', 'xposed_date': '2026',
                  'xposed_data': 'Email addresses;Names;Physical addresses;Phone numbers'},
                 {'breach': 'Collection-1', 'domain': '', 'xposed_date': '2019', 'xposed_data': 'Email addresses;Passwords;Licence plates'}]
        with mock.patch.object(panel, 'fetch_json', return_value={'ExposedBreaches': {'breaches_details': leaks}}) as fetch:
            found = list(panel.xposedornot('a+b@example.com', None))
        self.assertTrue(fetch.call_args.args[0].endswith('?email=a%2Bb%40example.com'))
        self.assertEqual([(f['titulo'], f['url'], f['datos']) for f in found], [
            ('Doordash-2026', 'https://doordash.com', {'Fecha': '2026', 'Datos filtrados': 'nombres, direcciones, teléfonos'}),
            ('Collection-1', None, {'Fecha': '2019', 'Datos filtrados': 'contraseñas, licence plates'})])

    def test_xposedornot_sin_filtraciones_no_es_un_fallo(self):
        for answer in ({'BreachesSummary': {'site': ''}, 'ExposedBreaches': None}, None):
            with self.subTest(answer=answer), mock.patch.object(panel, 'fetch_json', return_value=answer):
                self.assertEqual(list(panel.xposedornot('test@example.com', None)), [])

    def test_github_solo_da_la_cuenta_que_tiene_ese_correo(self):
        commit, other = ({'author': {'name': 'Octocat', 'email': mail}} for mail in ('Octocat@github.com', 'octocat@github.com.example'))
        rows = [{'author': None, 'commit': commit}, {'author': {'login': 'invalid-email-address'}, 'commit': commit}, {'author': {'login': 'otra'}, 'commit': other},
                {'author': {'login': 'octocat'}, 'commit': commit}, {'author': {'login': 'octocat'}, 'commit': commit}]
        with mock.patch.object(panel, 'fetch_json', return_value={'total_count': 5, 'items': rows}) as fetch:
            item = final_items({'github': panel.github}, 'octocat@github.com')
        self.assertTrue(fetch.call_args.args[0].endswith('author-email:octocat%40github.com'))
        self.assertEqual(list(item), ['github.com'])
        self.assertEqual((item['github.com']['urls'], item['github.com']['datos']),
                         (['https://github.com/octocat'], {'Usuario': 'octocat', 'Nombre': 'Octocat'}))

    def netlas(self, answer, target='example.com'):
        with mock.patch.object(panel, 'fetch_json', return_value=answer) as fetch:
            return list(panel.netlas(target, None)), fetch

    def test_netlas_da_puertos_y_vulnerabilidades_de_una_ip(self):
        cve = {'name': 'CVE-2026-93546', 'severity': 'HIGH', 'match_product': 'Apache 2.4.7'}
        found, _ = self.netlas({'type': 'ip', 'ip': '45.33.32.156', 'ptr': ['scanme.nmap.org'], 'organization': 'Linode (LINOD)',
                                'ports': [{'port': 22, 'prot4': 'tcp', 'protocol': 'ssh'}, {'port': 123, 'prot4': 'udp', 'protocol': 'ntp'}],
                                'software': [{'uri': 'http://45.33.32.156:80/', 'cve': [cve, cve]}, {'uri': 'ssh://45.33.32.156:22'}]}, '45.33.32.156')
        self.assertEqual([(f['titulo'], f['datos']) for f in found if f['grupo'] == 'IPs'],
                         [('45.33.32.156', {'Nombres': 'scanme.nmap.org', 'Organización': 'Linode (LINOD)'})])
        self.assertEqual([(f['titulo'], f['datos']) for f in found if f['grupo'] == 'Puertos abiertos'],
                         [('45.33.32.156:22', {'Servicio': 'ssh'}), ('45.33.32.156:123', {'Servicio': 'ntp'})])
        self.assertEqual([(f['titulo'], f['datos']) for f in found if f['grupo'] == 'Vulnerabilidades posibles'],
                         [('CVE-2026-93546', {'Programa': 'Apache 2.4.7', 'Gravedad': 'alta'})] * 2)

    def test_netlas_de_un_dominio_gasta_una_sola_consulta(self):
        found, fetch = self.netlas({'type': 'domain', 'domain': 'example.com', 'dns': {'a': ['104.20.23.154', '172.66.147.243']},
                                    'ports': [{'port': 443, 'prot4': 'tcp', 'protocol': 'https'}], 'software': []})
        fetch.assert_called_once()
        self.assertEqual(titles(found, 'IPs'), ['104.20.23.154', '172.66.147.243'])
        self.assertEqual(titles(found, 'Puertos abiertos'), ['example.com:443'])
        self.assertEqual(self.netlas(None)[0], [], 'no tener ficha no es un fallo')

    def test_netlas_respeta_el_tope_diario_aunque_cada_consulta_salga_por_otra_ip(self):
        panel.guardado.set_setting('netlas', ['2000-01-01', 10])
        for _ in range(10):
            self.netlas(None)
        with self.assertRaisesRegex(panel.ToolError, '10 consultas'):
            self.netlas(None)
        panel.guardado.set_setting('netlas', ['2000-01-01', 10])

    def test_phoneinfoga_separa_datos_y_busquedas(self):
        out = '''Running scan for phone number +12025550123...

Results for googlesearch
Social media:
\tURL: https://www.google.com/search?q=site%3Afacebook.com+intext%3A%2212025550123%22

Reputation:
\tURL: https://www.google.com/search?q=intitle%3A%22Phone+Fraud%22+intext%3A%2212025550123%22

General:
\tURL: https://www.google.com/search?q=intext%3A%2212025550123%22
\tURL: https://www.google.com/search?q=%28ext%3Adoc+%7C+ext%3Apdf%29+intext%3A%2212025550123%22

Results for local
Raw local: 2025550123
Local: (202) 555-0123
Country: US

2 scanner(s) succeeded'''
        found = list(panel.phoneinfoga('+12025550123', FakeRun(out)))
        self.assertEqual(found[0]['grupo'], 'Datos del número')
        self.assertIn('País: US', titles(found, 'Datos del número'))
        self.assertEqual({g: titles(found, f'Búsquedas en {g}') for g in ('redes sociales', 'reputación', 'toda la web')}, {
            'redes sociales': ['facebook.com'], 'reputación': ['Avisos de fraude'],
            'toda la web': ['Páginas que lo mencionan', 'Documentos publicados']})

    def test_spiderfoot_traduce_tipos_y_descarta_ruido(self):
        out = '\n'.join(('SpiderFoot UI                 \tUsername                                     \toctocat',
                         "sfp_venmo                     \tRaw Data from RIRs/APIs                      \t{'date_joined': '2021'}",
                         'sfp_venmo                     \tHuman Name                                   \tSophia Arnold',
                         'sfp_keybase                   \tSocial Media Presence                        \tgithub: https://github.com/otra-persona'))
        found = list(panel.spiderfoot('usuario')('octocat', FakeRun(out)))
        self.assertEqual(titles(found, 'Posibles nombres'), ['Sophia Arnold'])
        self.assertEqual(len(found), 2)
        linked = next(f for f in found if f['titulo'].startswith('github'))
        self.assertEqual(linked['url'], 'https://github.com/otra-persona')
        self.assertNotEqual(linked['grupo'], 'Perfiles', 'es otro nombre de usuario: no debe sumarse al perfil buscado')

    def test_spiderfoot_que_no_arranca_se_reintenta_y_si_sigue_igual_avisa(self):
        failed = 'Process Process-1:\nValueError: Could not update TLD list'
        good = 'SpiderFoot UI\tEmail Address\ttest@example.com\nsfp_pgp\tPGP Public Key\t-----BEGIN PGP'
        engine = panel.spiderfoot('correo')
        self.assertEqual(titles(list(engine('test@example.com', FakeRun([failed, good]))), 'Claves PGP'), ['Tiene una clave PGP pública'])
        with self.assertRaises(panel.ToolError):
            list(engine('test@example.com', FakeRun([failed] * 3)))

    def test_whois_entrega_contactos(self):
        run = recon_run('[*] URL: http://whois.arin.net/rest/pocs;domain=example.com', 'contacts', {
            'first_name': 'Ana', 'last_name': 'Prueba', 'email': 'ana@example.com', 'region': 'Los Angeles, CA', 'country': 'United States', 'phone': None})
        contact, = panel.whois_contacts('example.com', run)
        self.assertEqual((contact['titulo'], contact['datos']), ('ana@example.com', {
            'Nombre': 'Ana Prueba', 'Zona': 'Los Angeles, CA', 'País': 'United States'}))

    def test_whois_distingue_no_hay_contactos_de_no_contesto(self):
        none = 'SOURCE => example.org\n[!] Expecting value: line 1 column 1 (char 0).\n[!] Something broken? See https://github.com/x.'
        run = recon_run(none, 'contacts', {'email': None, 'first_name': None, 'last_name': None})
        self.assertEqual(list(panel.whois_contacts('example.org', run)), [])
        down = "[!] HTTPConnectionPool(host='whois.arin.net', port=80): Max retries exceeded.\n[!] Something broken? See https://github.com/x."
        with self.assertRaises(panel.ToolError):
            list(panel.whois_contacts('example.org', recon_run(down, 'contacts', {'email': None, 'first_name': None, 'last_name': None})))

    def test_theharvester_limpia_y_no_repite_subdominios(self):
        report = json.dumps({'hosts': ['*.example.com', '.example.com', 'www.example.com:45.32.89.96', 'www.example.com'],
                             'emails': ['admin@example.com'], 'ips': ['104.18.7.178'], 'asns': ['AS13335'],
                             'interesting_urls': [], 'shodan': [], 'cmd': ''})
        items = final_items({'theharvester': lambda q, run: panel.theharvester(q, FakeRun(files={'harvester.json': report}))}, 'example.com')
        self.assertEqual({t for t, i in items.items() if i['grupo'] == 'Subdominios'}, {'example.com', 'www.example.com'})
        self.assertEqual(items['www.example.com']['datos'], {'IP': '45.32.89.96'})
        self.assertIn('admin@example.com', items)

    def test_theharvester_sin_informe_avisa(self):
        with self.assertRaises(panel.ToolError):
            list(panel.theharvester('example.com', FakeRun('algo fallo')))

    def test_crtsh_separa_correos_comodines_y_nombres_de_certificado(self):
        rows = [{'name_value': '*.example.com\nwww.example.com'}, {'name_value': 'www.example.com\nana@example.com'},
                {'name_value': 'AS207960 Test Intermediate - example.com'}]
        with mock.patch.object(panel, 'fetch_json', return_value=rows):
            found = list(panel.crtsh('example.com', None))
        self.assertEqual(titles(found, 'Subdominios'), ['example.com', 'www.example.com'])
        self.assertEqual(titles(found, 'Correos'), ['ana@example.com'])

    def test_exiftool_convierte_el_gps_en_enlaces(self):
        out = '''[{
  "SourceFile": "C:/x/imagen",
  "IFD0:Make": "Camara de prueba",
  "ExifIFD:DateTimeOriginal": "2024:05:01 12:30:00",
  "JFIF:JFIFVersion": 1.01,
  "Composite:GPSPosition": "+19.432600, -99.133200"
}]'''
        found = list(panel.exiftool('C:/x/imagen', FakeRun(out)))
        places = [f['url'] for f in found if f['grupo'] == 'Dónde se tomó']
        self.assertTrue(places and all('19.4326' in u and '-99.1332' in u for u in places), places)
        self.assertIn('Marca de la cámara: Camara de prueba', titles(found, 'Lo más revelador'))
        self.assertFalse(any('SourceFile' in f['titulo'] for f in found))

    def test_exiftool_en_un_pdf_creator_es_el_programa_y_en_word_el_autor(self):
        out = '[{"PDF:Creator": "Procesador de prueba", "XML:Creator": "Ana Prueba", "XML:LastModifiedBy": "Luis Prueba"}]'
        self.assertEqual(titles(panel.exiftool('C:/x/imagen', FakeRun(out)), 'Lo más revelador'),
                         ['Programa: Procesador de prueba', 'Autor: Ana Prueba', 'Modificado por: Luis Prueba'])


class Perfiles(unittest.TestCase):
    PERSON = 'https://www.facebook.com/profile.php?id=100083304252414'

    def test_reconoce_de_quien_es_un_enlace(self):
        for url, user, home in (
                ('https://www.instagram.com/ana.p/?igsh=abc', 'ana.p', 'https://www.instagram.com/ana.p'),
                ('https://www.instagram.com/ana.p/reels/', 'ana.p', 'https://www.instagram.com/ana.p'),
                ('https://www.instagram.com/p/DgYyjOUli02/', '', ''), ('https://x.com/hashtag/nasa', '', ''), ('https://example.com/', '', ''),
                ('https://www.tiktok.com/@ana.p/video/123', 'ana.p', 'https://www.tiktok.com/@ana.p'),
                ('https://X.com/anap/status/1', 'anap', 'https://x.com/anap'),
                ('https://es.linkedin.com/in/ana-p%C3%A9rez-1a2b/', 'ana-pérez-1a2b', 'https://es.linkedin.com/in/ana-p%C3%A9rez-1a2b'),
                ('https://www.youtube.com/channel/UC1/videos', '', 'https://www.youtube.com/channel/UC1'),
                ('https://www.reddit.com/user/anap/comments/', 'anap', 'https://www.reddit.com/user/anap'),
                ('https://anap.tumblr.com/', 'anap', 'https://anap.tumblr.com'),
                ('https://m.facebook.com/profile.php?id=100083304252414&sk=about', '', self.PERSON),
                ('https://www.facebook.com/people/Ana-P%C3%A9rez/100083304252414/', '', self.PERSON),
                ('https://www.facebook.com/p/Ana-P%C3%A9rez-100083304252414/', '', self.PERSON)):
            with self.subTest(url=url):
                self.assertEqual(panel.account(url), (user, home))

    def test_lee_los_datos_del_perfil_sus_enlaces_y_sus_correos(self):
        info = {'uid': '7', 'username': 'anap', 'fullname': 'Ana Pérez', 'bio': 'Escribir a ana@example.com o ver https://anaperez.example.com/blog', 'is_family_safe': 'True',
                '_extractor': 'X', 'image': 'https://cdn.example.com/a.jpg', 'links': ['https://x.com/anap', 'https://red.example.com/@anap/'], 'instagram_username': 'ana.p',
                'is_private': 'False', 'created_at': '1505980814', 'mastodon_id': 'anap@red.example.com', 'youtube_channel_id': 'UC1', 'follower_count': '15.2M subscribers',
                'digg_count': '0', 'social_links': {'EMAIL': 'mailto:taller@example.com', 'INSTAGRAM': 'https://www.instagram.com/ana.p'}}
        run = FakeRun('un aviso cualquiera\n' + json.dumps({'url': 'https://red.example.com/@anap', 'estado': 200, 'info': info}))
        items = final_items({'lector': lambda q, _: panel.read_profile(q, run)}, 'https://red.example.com/@anap')
        self.assertEqual(items['red.example.com/@anap']['datos'], {
            'Usuario': 'anap', 'ID': '7', 'Nombre': 'Ana Pérez', 'Biografía': info['bio'], 'Foto': info['image'], 'Usuario en instagram': 'ana.p', 'Privada': 'No',
            'Cuenta creada': '2017-09-21 08:00 UTC', 'ID de youtube': 'UC1', 'Seguidores': '15.2M'})
        self.assertEqual({title: item['urls'] for title, item in items.items() if item['grupo'] == 'Enlaces del perfil'}, {
            'x.com/anap': ['https://x.com/anap'], 'anaperez.example.com/blog': ['https://anaperez.example.com/blog'],
            'instagram.com/ana.p': ['https://www.instagram.com/ana.p']}, 'el enlace a sí mismo no aporta')
        self.assertEqual({title for title, item in items.items() if item['grupo'] == 'Correos'}, {'ana@example.com', 'taller@example.com'},
                         'un usuario de Mastodon se escribe como un correo y no lo es')
        self.assertEqual(run.notice, '')

    def test_las_fechas_se_leen_igual_vengan_como_vengan(self):
        for text, expected in (('Mon, 05 Mar 2012 16:37:07 +0000', '2012-03-05 16:37 UTC'), ('2011-01-25T18:44:36Z', '2011-01-25 18:44 UTC'), ('1505980814', '2017-09-21 08:00 UTC'),
                               ('2026-12-21', '2026-12-21'), ('ayer, por la tarde', 'ayer, por la tarde')):
            self.assertEqual(panel.moment(text), expected)

    def test_si_la_red_no_ensena_el_perfil_lo_dice(self):
        for state, reason in ((404, 'no existe'), (200, 'pide una cuenta')):
            run = FakeRun(json.dumps({'url': 'https://red.example.com/@anap', 'estado': state, 'info': {}}))
            with self.subTest(state=state):
                self.assertEqual(list(panel.read_profile('https://red.example.com/@anap', run)), [])
                self.assertIn(reason, run.notice)

    def test_duckduckgo_tiene_lo_que_las_redes_no_ensenan_sin_sesion(self):
        for url, number, page in (('https://www.instagram.com/anap', 'anap', ('https://www.instagram.com/anap/', 'Ana Pérez (@anap) • Instagram photos', 'Bióloga')),
                                  (self.PERSON, '100083304252414', ('https://www.facebook.com/p/Ana-P%C3%A9rez-100083304252414/', 'Ana Pérez - Facebook', 'Bióloga'))):
            run = FakeRun()
            with self.subTest(url=url), mock.patch.object(panel, 'fetch_json', return_value=lite(page)) as fetch:
                card, = panel.duck_profile(url, run)
                self.assertEqual((card['titulo'], card['url'], card['datos']['Nombre'], card['datos']['Descripción']), (panel.short(url), url, 'Ana Pérez', 'Bióloga'))
                self.assertIn(f'"{number}" site:', unquote(fetch.call_args.args[0]))
        for url, title, name in (('https://github.com/anap', 'Ana Pérez - GitHub', 'Ana Pérez'), ('https://www.youtube.com/@anap', 'Ana - Cocina - YouTube', 'Ana - Cocina'),
                                 ('https://www.instagram.com/anap', '(@anap) • Instagram photos and videos', None), ('https://www.instagram.com/anap', 'Instagram', None),
                                 ('https://www.facebook.com/anap', 'Ana Pérez', 'Ana Pérez'), ('https://www.pinterest.com/anap', 'Ana Pérez (anap) - Profile | Pinterest', 'Ana Pérez'),
                                 ('https://soundcloud.com/anap', 'Stream Ana Pérez | Listen to podcast episodes online for free on SoundCloud', None)):
            with self.subTest(title=title), mock.patch.object(panel, 'fetch_json', return_value=lite((url, title, 'x'))):
                self.assertEqual(next(panel.duck_profile(url, run))['datos'].get('Nombre'), name)
        with mock.patch.object(panel, 'fetch_json', return_value=lite()):
            self.assertEqual(list(panel.duck_profile('https://www.instagram.com/anap', run)), [])
        self.assertIn('DuckDuckGo', run.notice)

    def test_una_pestana_del_perfil_vale_como_el_perfil_y_una_publicacion_no(self):
        tab = ('https://www.instagram.com/anap/reels/', 'Ana Pérez (@anap) • Instagram photos and videos', '104 Followers')
        post = ('https://www.instagram.com/anap/reel/D1/', 'Ana | Baile en Heredia - Instagram', '9 likes')
        run = FakeRun()
        with mock.patch.object(panel, 'fetch_json', return_value=lite(post, tab)):
            card, = panel.duck_profile('https://www.instagram.com/anap', run)
            self.assertEqual((card['datos'], run.notice), ({'Nombre': 'Ana Pérez', 'Descripción': '104 Followers'}, ''))
        with mock.patch.object(panel, 'fetch_json', return_value=lite(post)):
            self.assertEqual(list(panel.duck_profile('https://www.instagram.com/anap', run)), [])
        self.assertIn('no tiene guardado', run.notice)


@unittest.skipUnless((panel.TOOLS / 'maigret').exists(), 'faltan las herramientas: construir.ps1')
class Lector(unittest.TestCase):
    PAGE = """<meta property="og:title" content="anap - Overview"/><meta content="Bi&oacute;loga" property="og:description"><span class="p-name vcard-fullname">
        Ana P&eacute;rez </span><a class="x" rel="nofollow me" href="https://anaperez.example.com/?a=1&amp;b=2">web</a><a rel="nofollow" href="https://otra.example.com">x</a>"""

    @classmethod
    def setUpClass(cls):
        sys.path.append(str(panel.TOOLS / 'maigret/paquetes'))
        cls.addClassCleanup(sys.path.pop)
        import perfil
        cls.perfil = perfil

    def read(self, url, pages):
        self.asked = []

        def get(address, headers, timeout, params=None):
            self.asked.append((address, params, headers['User-Agent']))
            if address not in pages:
                raise self.perfil.requests.ConnectionError
            answer = self.perfil.requests.Response()
            answer.status_code, answer._content, answer.encoding = pages[address][0], pages[address][1].encode(), 'ISO-8859-1'
            return answer
        with mock.patch.object(self.perfil.requests, 'get', get), redirect_stdout(io.StringIO()) as out:
            self.perfil.main(url)
        rows, info = [json.loads(line) for line in out.getvalue().splitlines()], {}
        for row in rows:
            info = {**row['info'], **info}
        return rows[0]['estado'], info

    def test_no_se_hace_pasar_por_facebook_y_lee_el_titulo_de_las_redes_que_no_conoce(self):
        url, page = 'https://www.facebook.com/anap', '<meta property="og:title" content="Ana Pérez | Facebook"/><meta content="Bi&oacute;loga" property="og:description">'
        self.assertEqual(self.read(url, {}), (0, {}))
        self.assertEqual(self.read(url, {url: (200, page)}), (200, {'fullname': 'Ana Pérez', 'bio': 'Bióloga'}))
        self.assertEqual([(address, params) for address, params, _ in self.asked], [(url, None)])
        self.assertNotIn('facebookexternalhit', self.asked[0][2])
        self.assertEqual(self.read(url, {url: (200, page.replace('Ana Pérez', 'Log in'))}), (200, {}))

    def test_los_datos_buenos_ganan_al_titulo_de_la_pagina_que_sirve_si_la_api_no_contesta(self):
        url, api = 'https://github.com/anap', json.dumps({'id': 7, 'login': 'anap', 'name': 'Ana Pérez Mora', 'gists_url': 'x', 'received_events_url': 'x'})
        links = ['https://anaperez.example.com/?a=1&b=2']
        _, info = self.read(url, {url: (200, self.PAGE), 'https://api.github.com/users/anap': (200, api)})
        self.assertEqual((info['fullname'], info['uid'], info['own_links'], 'bio' in info), ('Ana Pérez Mora', '7', links, False))
        self.assertEqual(self.read(url, {url: (200, self.PAGE), 'https://api.github.com/users/anap': (403, '{"message": "API rate limit exceeded"}')}),
                         (200, {'fullname': 'Ana Pérez', 'bio': 'Bióloga', 'own_links': links}))

    def test_linktree_reune_las_demas_cuentas(self):
        url, own = 'https://linktr.ee/anap', [{'url': 'https://x.com/anap'}, {'title': 'Título'}, {'url': 'https://anaperez.example.com/'}]
        data = {'username': 'anap', 'links': own, 'account': {'id': 7}, 'socialLinks': [{'type': 'INSTAGRAM', 'url': 'https://www.instagram.com/ana.p'}]}
        for props, links in ((data, ['https://x.com/anap', 'https://anaperez.example.com/']), ({**data, 'links': None}, None)):
            page = f'<link href="https://linktr.ee"/><script id="__NEXT_DATA__" type="application/json">{json.dumps({"props": {"pageProps": props}})}</script>'
            _, info = self.read(url, {url: (200, page)})
            self.assertEqual((info['username'], info.get('own_links'), info['social_links']), ('anap', links, {'instagram': 'https://www.instagram.com/ana.p'}))

    def test_otra_red_que_menciona_linktree_no_se_lee_como_linktree(self):
        url, data = 'https://red.example.com/anap', json.dumps({'props': {'pageProps': {'links': ['/ayuda']}}})
        page = f'{self.PAGE}<a href="https://linktr.ee/anap">x</a><script id="__NEXT_DATA__" type="application/json">{data}</script>'
        self.assertEqual(self.read(url, {url: (200, page)})[1]['fullname'], 'Ana Pérez')

    def test_no_mezcla_otra_cuenta_y_youtube_no_exige_aceptar_cookies(self):
        url = 'https://www.youtube.com/@anap'
        with mock.patch.object(self.perfil, 'extract', lambda page, request_url: {'fullname': page} if page else {}):
            _, info = self.read(url, {url: (200, ''), 'https://www.youtube.com/api/v1/accounts/lookup?acct=anap': (200, 'el canal «api»')})
        self.assertEqual(info, {})
        self.assertEqual({str(params) for _, params, _ in self.asked}, {"{'ucbcb': 1}"})
        self.assertIn('https://www.youtube.com/api/v1/accounts/lookup?acct=anap', [address for address, *_ in self.asked])


class Validacion(unittest.TestCase):
    def test_normaliza_lo_que_la_gente_pega(self):
        for kind, raw, want in (('usuario', ' @juan.perez99 ', 'juan.perez99'),
                                ('correo', ' test@example.com ', 'test@example.com'),
                                ('telefono', '+52 (55) 1234-5678', '+525512345678'),
                                ('telefono', '0052 55 1234 5678', '+525512345678'),
                                ('dominio', 'https://www.Example.com/ruta?x=1', 'example.com'),
                                ('dominio', 'blog.example.com', 'blog.example.com'), ('dominio', 'www.com', 'www.com'),
                                ('ip', ' 1.1.1.1 ', '1.1.1.1'),
                                ('pagina', 'example.com/noticia', 'https://example.com/noticia'),
                                ('nombre', ' Ana  "Pérez", Mora ', 'Ana Pérez Mora'),
                                ('perfil', ' www.tiktok.com/@ana.p/video/123?lang=es ', 'https://www.tiktok.com/@ana.p'),
                                ('lugar', 'Zócalo, Ciudad de México', 'Zócalo, Ciudad de México')):
            with self.subTest(raw=raw):
                self.assertEqual(panel.clean(kind, raw), want)

    def test_rechaza_datos_que_la_terminal_leeria_como_opciones_o_no_validos(self):
        for kind, raw in (('usuario', '--output=C:/x'), ('usuario', '-rf'), ('usuario', 'dos palabras'), ('usuario', ''),
                          ('usuario', 'a{?}b'), ('correo', '-x@example.com'), ('correo', 'sin-arroba'), ('telefono', '5512345678'),
                          ('telefono', '+52abc'), ('dominio', 'localhost'), ('dominio', '-d.com'), ('dominio', 'a b.com'),
                          ('ip', '999.1.1.1'), ('ip', '192.168.1.1'), ('pagina', 'file:///C:/x'), ('imagen', 'javascript:alert(1)'),
                          ('perfil', 'https://www.instagram.com/p/DgYyjOUli02/'), ('perfil', 'https://example.com'), ('perfil', 'ana.p'), ('perfil', 'javascript:alert(1)'),
                          ('perfil', 'file:///C:/x'), ('perfil', 'https://192.168.1.1/admin'), ('nombre', ' "," '), ('lugar', '   '), ('inexistente', 'x')):
            with self.subTest(kind=kind, raw=raw), self.assertRaises(ValueError):
                panel.clean(kind, raw)


class Enlaces(unittest.TestCase):
    def urls(self, kind, value):
        return {link['id'].split(':')[0]: link for link in panel.links(kind, value)}

    def test_el_dato_va_codificado_en_la_direccion(self):
        self.assertEqual(self.urls('correo', 'a+b@example.com')['hibp']['url'], 'https://haveibeenpwned.com/account/a%2Bb%40example.com')

    def test_sitio_que_no_acepta_el_dato_pide_copiarlo(self):
        found = self.urls('dominio', 'example.com')
        self.assertTrue(found['dnsdumpster']['copiar'])
        self.assertFalse(found['censys']['copiar'])

    def test_copernicus_solo_con_coordenadas(self):
        self.assertIn('lat=19.4326&lng=-99.1332', self.urls('lugar', '19.4326, -99.1332')['copernicus']['url'])
        self.assertNotIn('copernicus', self.urls('lugar', 'Zócalo, Ciudad de México'))

    def test_los_enlaces_de_un_nombre_se_acotan_al_pais_y_al_lugar(self):
        def urls(*area):
            return {link['texto']: unquote(link['url']) for link in panel.links('nombre', 'Ana Pérez', panel.Area(*area))}
        near, anywhere = urls('CR', ('Costa Rica',), 'Heredia'), urls()
        self.assertTrue(near['Menciones exactas'].endswith('q="Ana Pérez" "Heredia"&cr=countryCR'), near['Menciones exactas'])
        self.assertTrue(near['En LinkedIn'].endswith('q="Ana Pérez" "Heredia" "Costa Rica" site:linkedin.com/in'), 'LinkedIn no está en Costa Rica: el país va como palabra')
        self.assertIn('site:go.cr', near['En sitios del gobierno'])
        self.assertIn('site:gov.uk', urls('GB', ('Reino Unido',))['En sitios del gobierno'])
        self.assertTrue(anywhere['Menciones exactas'].endswith('q="Ana Pérez"'), anywhere['Menciones exactas'])
        self.assertNotIn('En sitios del gobierno', anywhere, 'sin país no se sabe cuáles son')

    def test_google_avanzado_tambien_se_acota_al_pais(self):
        link, = panel.links('google', 'informe anual', panel.Area('CR', ('Costa Rica',)))
        self.assertTrue(link['url'].endswith('q=informe%20anual&cr=countryCR'), link['url'])

    def test_de_un_perfil_se_busca_quien_lo_enlaza(self):
        self.assertIn('"instagram.com/ana.p"', unquote(self.urls('perfil', 'https://www.instagram.com/ana.p')['dorks']['url']))

    def picture(self, answer):
        with mock.patch.object(panel, 'fetch_json', side_effect=answer if isinstance(answer, Exception) else lambda url, read, **options: read(io.BytesIO(answer))):
            return panel.picture('https://example.com/p/1')

    def test_de_una_pagina_se_busca_su_foto_principal(self):
        page = b'<!DOCTYPE html><html><head><meta content="/fotos/a.jpg?x=1&amp;y=2" property="og:image"></head>'
        self.assertEqual(self.picture(page), 'https://example.com/fotos/a.jpg?x=1&y=2')
        self.assertEqual(self.picture(b'\xff\xd8\xff\xe0 foto'), 'https://example.com/p/1')
        self.assertEqual(self.picture(panel.ToolError('403')), 'https://example.com/p/1', 'si no se puede mirar, se deja como estaba')
        for bad in (b'<html><title>Iniciar</title></html>', b'<html><meta property="og:image" content="javascript:alert(1)">'):
            with self.assertRaisesRegex(ValueError, 'página'):
                self.picture(bad)

    def test_barco_por_imo_mmsi_o_nombre(self):
        self.assertTrue(self.urls('barco', '9811000')['marinetraffic']['url'].endswith('/details/ships/imo:9811000'))
        self.assertTrue(self.urls('barco', '353136000')['marinetraffic']['url'].endswith('/details/ships/mmsi:353136000'))
        self.assertTrue(self.urls('barco', 'EVER GIVEN')['marinetraffic']['copiar'])


class Procesos(unittest.TestCase):
    def finish(self, search):
        return [json.loads(e) for e in search if e][-1]

    def program(self, *command):
        patch = mock.patch.dict(panel.PROGRAMS, x=[*command])
        patch.start()
        self.addCleanup(patch.stop)

    def test_si_falta_una_herramienta_lo_dice(self):
        self.program(panel.TOOLS / 'no-existe.exe')
        end = self.finish(panel.Search({'x': lambda q, run: run('x', q)}, 'octocat'))
        self.assertIn('volver a instalar', end['error'])

    @unittest.skipUnless((panel.TOOLS / 'sherlock').exists(), 'faltan las herramientas: construir.ps1')
    def test_las_herramientas_arrancan_sin_rutas_fijas_para_poder_mover_la_carpeta(self):
        for tool, command in panel.PROGRAMS.items():
            with self.subTest(tool=tool):
                self.assertTrue(all(p.is_relative_to(panel.ROOT) and p.exists() for p in command if isinstance(p, Path)))
        self.assertFalse(list(panel.TOOLS.glob('*/pyvenv.cfg')), 'un entorno virtual guarda la ruta de este equipo')

    def test_un_fallo_conserva_lo_ya_encontrado(self):
        self.program(Path(sys.executable), '-c', 'import sys; print("dato", flush=True); print("se rompió"); sys.exit(3)')

        def engine(q, run):
            for line in run('x'):
                if line == 'dato':
                    yield panel.found('Datos', line)
        events = [json.loads(e) for e in panel.Search({'x': engine}, 'octocat') if e]
        self.assertEqual([e['tipo'] for e in events], ['hallazgo', 'fin'])
        self.assertIn('se rompió', events[-1]['error'])
        self.assertIn('dato', events[-1]['registro'])

    def test_detener_mata_tambien_a_los_procesos_hijos(self):
        code = ('import subprocess, sys, time; p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]);'
                'print(p.pid, flush=True); time.sleep(60)')
        self.program(Path(sys.executable), '-c', code)
        search = panel.Search({'x': lambda q, run: (panel.found('Pid', line) for line in run('x'))}, 'octocat')
        child = json.loads(next(e for e in search if e))['titulo']
        search.cancel()
        for _ in range(50):
            alive = child.encode() in subprocess.run(['tasklist', '/FI', f'PID eq {child}', '/NH'], capture_output=True).stdout
            if not alive:
                break
            time.sleep(.1)
        self.assertFalse(alive, 'el proceso hijo siguió vivo tras detener')

    def test_una_busqueda_detenida_no_lanza_nada_mas(self):
        self.program(Path(sys.executable), '-c', 'pass')
        gate = threading.Event()

        def engine(q, run):
            gate.wait(5)
            yield from run('x')
        search = panel.Search({'x': engine}, 'octocat')
        search.cancel()
        with mock.patch.object(panel.subprocess, 'Popen') as popen:
            gate.set()
            self.assertEqual(self.finish(search)['error'], 'Detenida.')
        popen.assert_not_called()

    def test_lo_buscado_no_deja_rastro_ni_tras_un_cierre_brusco(self):
        places = []

        def engine(q, run):
            (run.tmp / 'nota.txt').write_text(q)
            places.append(run.tmp)
            yield panel.found('Datos', q)
        self.finish(panel.Search({'x': engine}, 'octocat'))
        self.assertTrue(places[0].is_relative_to(panel.HOME), 'debe quedar dentro del proyecto, no en la carpeta temporal de Windows')
        self.assertFalse(places[0].exists())

        left = [panel.HOME / name for name in ('temporal/abc', '.recon-ng/workspaces/panel_abc', '.local/share/theHarvester', 'privada')]
        kept = panel.HOME / '.recon-ng/workspaces/mio'
        for folder in (*left, kept):
            folder.mkdir(parents=True)
        panel.stop_all()
        self.assertEqual([f.exists() for f in (*left, kept)], [False] * 4 + [True])

    def test_borra_lo_que_dejo_un_programa_aunque_windows_tarde_en_soltarlo(self):
        left = [panel.HOME / name for name in ('privada', 'temporal/abc')]
        for folder in left:
            folder.mkdir(parents=True)
            held = open(folder / 'en-uso', 'w')
            threading.Timer(.5, held.close).start()
        panel.stop_all()
        self.assertEqual([f.exists() for f in left], [False, False])

    @unittest.skipUnless((panel.TOOLS / 'spiderfoot').exists(), 'SpiderFoot no está instalado')
    def test_la_interfaz_de_spiderfoot_arranca_donde_estan_sus_plantillas(self):
        self.addCleanup(panel.RUNNING.clear)
        with mock.patch.object(panel.subprocess, 'Popen') as popen, mock.patch.object(panel.time, 'sleep'), \
                self.assertRaises(panel.ToolError):
            panel.open_spiderfoot()
        self.assertTrue((Path(popen.call_args.kwargs['cwd']) / 'spiderfoot/templates').is_dir(), 'respondería «Error 500»')

    def answering(self, *answers):
        answers = list(answers)

        class Flaky(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(answers.pop(0))
                self.end_headers()
                self.wfile.write(b'{"ok": true}')

            def log_message(self, *a):
                pass
        server = HTTPServer(('127.0.0.1', 0), Flaky)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_port}/', answers

    def test_reintenta_cuando_el_sitio_responde_502(self):
        url, _ = self.answering(502, 502, 200)
        with mock.patch.object(panel.time, 'sleep'):
            self.assertEqual(panel.fetch_json(url, tries=3), {'ok': True})

    def test_no_insiste_por_otra_salida_si_el_sitio_dice_que_no(self):
        for code in (403, 429):
            url, unused = self.answering(code, 200)
            with self.subTest(code=code), mock.patch.object(panel.time, 'sleep'), self.assertRaisesRegex(panel.ToolError, str(code)):
                panel.fetch_json(url, tries=2)
            self.assertEqual(unused, [200])


class Servidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = panel.Server(('127.0.0.1', 0), panel.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        self.addCleanup(c.close)
        c.request(method, path, json.dumps(body) if body is not None else None, headers or {})
        r = c.getresponse()
        return r.status, r.read().decode()

    def post(self, path, body):
        return self.request('POST', path, body, {'X-Panel': '1'})

    def get(self, path):
        status, body = self.request('GET', path, headers={'X-Panel': '1'})
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_rechaza_un_nombre_de_servidor_ajeno(self):
        self.assertEqual(self.request('GET', '/', headers={'Host': 'atacante.example'})[0], 403)
        self.assertEqual(self.request('GET', '/')[0], 200)

    def test_otra_pagina_web_no_puede_leer_lo_guardado(self):
        for path in ('/api/historial', '/api/fichas', '/api/estado', '/api/catalogo'):
            with self.subTest(path=path):
                self.assertEqual(self.request('GET', path)[0], 403)
                self.assertEqual(self.request('GET', path, headers={'X-Panel': '1'})[0], 200)

    def test_otra_pagina_web_no_puede_dar_ordenes(self):
        with mock.patch.object(panel.webbrowser, 'open') as opened:
            status, _ = self.request('POST', '/api/abrir', {'urls': ['https://example.com/']})
        self.assertEqual(status, 403)
        opened.assert_not_called()

    def test_solo_abre_direcciones_web(self):
        with mock.patch.object(panel.webbrowser, 'open') as opened:
            status, _ = self.post('/api/abrir', {'urls': ['https://example.com/', 'file:///C:/Windows/System32/calc.exe']})
            self.assertEqual(status, 400)
            opened.assert_not_called()
            self.assertEqual(self.post('/api/abrir', {'urls': ['https://example.com/']})[0], 200)
            opened.assert_called_once_with('https://example.com/')

    def test_dato_invalido_explica_como_escribirlo(self):
        status, body = self.post('/api/buscar', {'tipo': 'telefono', 'valor': '5512345678', 'herramientas': ['phoneinfoga']})
        self.assertEqual(status, 400)
        self.assertIn('código de país', json.loads(body)['error'])

    def test_entrega_los_enlaces_sin_abrirlos_para_poder_copiar_antes_el_dato(self):
        with mock.patch.object(panel.webbrowser, 'open') as opened:
            status, body = self.post('/api/enlaces', {'tipo': 'dominio', 'valor': 'https://Example.com/x'})
        self.assertEqual((status, json.loads(body)['valor']), (200, 'example.com'))
        self.assertIn('dnsdumpster:0', [link['id'] for link in json.loads(body)['enlaces'] if link['copiar']])
        opened.assert_not_called()

    def test_no_entrega_otros_archivos(self):
        for path in ('/panel.py', '/../panel.py', '/herramientas/datos', '/style.css/../panel.py'):
            with self.subTest(path=path):
                self.assertEqual(self.request('GET', path)[0], 404)

    def test_catalogo_tiene_las_24_del_excel_y_25_mas_sin_filtrar_rutas(self):
        catalog = self.get('/api/catalogo')
        self.assertEqual((len(catalog), len({tool['id'] for tool in catalog})), (49, 49))
        self.assertNotIn('.exe', json.dumps(catalog))
        self.assertNotIn('.zip', json.dumps(catalog))

    def test_recuerda_que_herramienta_fallo_hasta_que_vuelve_a_funcionar(self):
        chosen = next(t for t in panel.CATALOG if t['id'] == 'orcid')

        def failure():
            return next(t for t in self.get('/api/catalogo') if t['id'] == 'orcid')['fallo']

        def search(engine):
            with mock.patch.dict(chosen, motores={'nombre': engine}):
                self.post('/api/buscar', {'tipo': 'nombre', 'valor': 'Ana Pérez', 'herramientas': ['orcid']})
        self.assertIsNone(failure())
        search(mock.Mock(side_effect=panel.ToolError('El sitio no respondió.')))
        self.assertEqual(failure()['problema'], 'El sitio no respondió.')
        search(mock.Mock(side_effect=panel.ToolError('Detenida.')))
        search(lambda q, run: iter([]))
        self.assertIsNotNone(failure(), 'no encontrar a nadie no prueba que funcione')
        search(lambda q, run: iter([panel.found('Personas con ese nombre', 'Ana Pérez')]))
        self.assertIsNone(failure())
        with mock.patch.object(panel, 'samples', return_value={'orcid': lambda q, run: iter([])}):
            self.post('/api/comprobar', {})
        self.assertIn('ejemplo', failure()['problema'])

    def test_la_compilacion_fija_las_versiones(self):
        build = (panel.ROOT / 'construir.ps1').read_text('utf-8')
        for tool in ('sherlock', 'maigret', 'holehe', 'user-scanner', 'theharvester', 'spiderfoot', 'recon-ng'):
            lines = (panel.ROOT / f'versiones/{tool}.txt').read_text('utf-8').split()
            self.assertTrue(lines and all(re.fullmatch(r'[\w.-]+==[\w.+!-]+', line) for line in lines), tool)
        self.assertRegex(build, r'Install-Python 3\.11\.\d+ python311; Install-Python 3\.14\.\d+ python314')

    def test_una_cedula_no_sale_de_la_computadora(self):
        outside, inside, chosen = mock.Mock(return_value=iter([])), mock.Mock(return_value=iter([])), {t['id']: t for t in panel.CATALOG}
        body = {'tipo': 'nombre', 'valor': '0-0001-0003', 'herramientas': ['orcid', 'padron']}
        with mock.patch.dict(chosen['orcid'], motores={'nombre': outside}), mock.patch.dict(chosen['padron'], motores={'nombre': inside}):
            self.assertEqual(self.post('/api/buscar', body)[0], 200)
            status, answer = self.post('/api/buscar', {**body, 'herramientas': ['orcid']})
        inside.assert_called_once()
        outside.assert_not_called()
        self.assertEqual(status, 400)
        self.assertIn('padrón', json.loads(answer)['error'])

    def test_el_pais_y_el_lugar_quedan_en_el_historial_y_a_las_herramientas_llega_solo_el_nombre(self):
        asked, body = [], {'tipo': 'nombre', 'valor': 'Ana Pérez, Mora', 'herramientas': ['orcid'], 'pais': 'CR', 'nombres': ['Costa Rica', 'Costa "Rica"'], 'lugar': ' Heredia, '}

        def engine(q, run):
            asked.append((q, run.area))
            return iter([])
        with mock.patch.dict(next(t for t in panel.CATALOG if t['id'] == 'orcid'), motores={'nombre': engine}):
            first = json.loads(self.post('/api/buscar', body)[1].splitlines()[0])
            self.assertEqual(self.post('/api/buscar', {**body, 'pais': 'Costa Rica'})[0], 400)
        self.assertEqual(asked, [('Ana Pérez Mora', panel.Area('CR', ('Costa Rica', 'Costa Rica'), 'Heredia'))])
        self.assertEqual((first['valor'], self.get('/api/historial')[0]['valor']), ('Ana Pérez Mora, Heredia, Costa Rica',) * 2)
        links = json.loads(self.post('/api/enlaces', body)[1])
        self.assertEqual(links['valor'], 'Ana Pérez Mora', 'es lo que se copia para pegarlo en el sitio')
        self.assertIn('cr=countryCR', next(link['url'] for link in links['enlaces'] if link['id'] == 'dorks:0'))
        self.assertEqual(self.get('/api/historial')[0]['valor'], 'Ana Pérez Mora, Heredia, Costa Rica')

    def test_recuerda_el_ultimo_pais(self):
        self.assertEqual(self.get('/api/pais'), '')
        self.assertEqual(self.post('/api/pais', {'pais': 'CR'})[0], 200)
        self.assertEqual(self.get('/api/pais'), 'CR')
        self.assertEqual(self.post('/api/pais', {'pais': 'cr'})[0], 400)
        self.post('/api/pais', {'pais': ''})
        self.assertEqual(self.get('/api/pais'), '')

    def test_el_padron_se_carga_se_busca_y_se_quita(self):
        def tool():
            entry = next(t for t in self.get('/api/catalogo') if t['id'] == 'padron')
            return entry['pais'], entry['archivo'], entry['instalada']

        def send(data):
            c = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
            self.addCleanup(c.close)
            c.request('POST', '/api/padron', data, {'X-Panel': '1'})
            return c.getresponse().status
        self.assertEqual(tool(), ('CR', True, False))
        self.assertEqual((send(b'otra cosa'), tool()[2]), (400, False))
        self.assertEqual((send(test_padron.write(Path(tempfile.mkdtemp(dir=TMP.name)) / 'padron.zip').read_bytes()), tool()[2]), (200, True))
        self.assertIn('0-0001-0003', self.post('/api/buscar', {'tipo': 'nombre', 'valor': 'Luis Mora', 'herramientas': ['padron']})[1])
        self.assertEqual((send(b'otra cosa'), tool()[2]), (400, True), 'un archivo equivocado no borra el bueno')
        self.assertEqual((self.post('/api/padron/quitar', {})[0], tool()[2]), (200, False))

    def test_la_pagina_del_padron_se_abre_en_el_navegador_de_siempre_porque_rechaza_tor(self):
        self.hide()
        with mock.patch.object(panel.webbrowser, 'open', return_value=True) as opened, mock.patch.object(panel.subprocess, 'Popen') as popen:
            self.assertEqual(self.post('/api/padron/pagina', {'url': 'https://example.com/'})[0], 200)
        opened.assert_called_once_with('https://www.tse.go.cr/descarga_padron.html')
        popen.assert_not_called()

    def test_cada_busqueda_queda_en_el_historial_con_sus_resultados(self):
        with mock.patch.dict(next(t for t in panel.CATALOG if t['id'] == 'crtsh'), motores={
                'dominio': lambda q, run: iter([panel.found('Subdominios', 'www.' + q)])}):
            _, body = self.post('/api/buscar', {'tipo': 'dominio', 'valor': 'Example.com', 'herramientas': ['crtsh']})
        first = json.loads(body.splitlines()[0])
        entry = self.get('/api/historial')[0]
        self.assertEqual((first['tipo'], first['id']), ('inicio', entry['id']))
        self.assertEqual((entry['valor'], entry['total'], entry['completa']), ('example.com', 1, 1))
        saved = json.loads(self.post('/api/busqueda', {'id': entry['id']})[1])
        self.assertEqual([f['titulo'] for f in saved['hallazgos']], ['www.example.com'])
        self.assertIsNone(first['antes'], 'es la primera vez que se busca')
        self.assertIsNone(saved['antes'])
        self.assertEqual(saved['herramientas'][0]['herramienta'], 'crtsh')
        self.assertNotIn('registro', saved['herramientas'][0])

    def test_al_repetir_una_busqueda_dice_que_habia_la_vez_anterior(self):
        with mock.patch.dict(next(t for t in panel.CATALOG if t['id'] == 'crtsh'), motores={
                'dominio': lambda q, run: iter([panel.found('Subdominios', 'www.' + q)])}):
            _, body = [self.post('/api/buscar', {'tipo': 'dominio', 'valor': 'repetida.example', 'herramientas': ['crtsh']}) for _ in range(2)][1]
        first = json.loads(body.splitlines()[0])
        self.assertEqual((first['antes']['ids'], first['antes']['herramientas']), (['Subdominios|www.repetida.example'], ['crtsh']))
        self.assertEqual(json.loads(self.post('/api/busqueda', {'id': first['id']})[1])['antes'], first['antes'])

    def test_comprobar_prueba_cada_herramienta_sin_dejarlo_en_el_historial(self):
        before, asked = self.get('/api/historial'), {}

        def engine(tool):
            def run(value, runner):
                asked[tool] = value
                if tool == 'crtsh':
                    raise panel.ToolError('No respondió.')
                return iter([panel.found('Datos', tool)] if tool != 'holehe' else [])
            return run
        tools = [t for t in panel.CATALOG if t.get('motores') and t['id'] != 'padron']
        for tool in tools:
            self.enterContext(mock.patch.dict(tool, motores=dict.fromkeys(tool['motores'], engine(tool['id']))))
        status, body = self.post('/api/comprobar', {})
        ends = {e['herramienta']: e for e in map(json.loads, body.splitlines()) if e['tipo'] == 'fin'}
        self.assertEqual((status, set(ends)), (200, {t['id'] for t in tools}))
        self.assertEqual([(ends[t]['total'], ends[t]['error']) for t in ('sherlock', 'holehe', 'crtsh')], [(1, None), (0, None), (0, 'No respondió.')])
        self.assertEqual((asked['sherlock'], asked['holehe'], asked['github']), ('octocat', 'test@example.com', 'John Smith'))
        self.assertEqual(asked['pgp'], 'Ada Lovelace', 'con un nombre muy común ese servidor falla')
        self.assertTrue(asked['exiftool'].exists())
        self.assertEqual(self.get('/api/historial'), before)
        self.hide()
        ends = [json.loads(line).get('herramienta') for line in self.post('/api/comprobar', {})[1].splitlines()]
        self.assertNotIn('shodan', ends, 'rechaza Tor: no se le pregunta con la IP oculta')

    def test_la_copia_de_seguridad_es_el_archivo_tal_cual(self):
        self.post('/api/ficha', {'id': None, 'nombre': 'Persona de prueba', 'notas': ''})
        c = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        self.addCleanup(c.close)
        c.request('GET', '/api/copia', headers={'X-Panel': '1'})
        copy = c.getresponse().read()
        self.assertEqual(copy, guardado.FILE.read_bytes())
        self.assertIn('Persona de prueba'.encode(), copy)
        self.assertEqual(self.request('GET', '/api/copia')[0], 403, 'otra página web no puede llevársela')

    def test_lo_que_se_abre_en_el_navegador_tambien_consta(self):
        self.post('/api/enlaces', {'tipo': 'vuelo', 'valor': ' AM404 '})
        entry = self.get('/api/historial')[0]
        self.assertEqual((entry['tipo'], entry['valor'], entry['total']), ('vuelo', 'AM404', None))

    def test_la_api_de_fichas_y_limpieza(self):
        person = json.loads(self.post('/api/ficha', {'id': None, 'nombre': 'Persona de prueba', 'notas': ''})[1])
        status, body = self.post('/api/dato', {'persona': person, 'tipo': 'Correo', 'valor': 'test@example.com', 'url': None,
                                               'detalles': {}, 'origen': 'A mano'})
        self.assertEqual(status, 200)
        self.post('/api/dato/estado', {'id': json.loads(body), 'estado': 'confirmado', 'nota': ''})
        self.assertEqual(self.get('/api/fichas')[0]['datos'][0]['estado'], 'confirmado')
        (panel.HOME / 'cache-spiderfoot').mkdir(exist_ok=True)
        (panel.HOME / 'cache-spiderfoot/lista').write_bytes(b'x' * 5000)
        freed = json.loads(self.post('/api/limpiar', {'que': 'cache'})[1])
        self.assertGreaterEqual(freed, 5000)
        self.assertFalse((panel.HOME / 'cache-spiderfoot').exists())
        self.assertEqual(len(self.get('/api/fichas')), 1, 'limpiar la caché no toca las fichas')
        self.assertEqual(self.post('/api/limpiar', {'que': 'historial'})[0], 200)
        self.assertEqual((self.get('/api/historial'), len(self.get('/api/fichas'))), ([], 1))
        self.assertEqual(self.post('/api/ficha/borrar', {'id': person})[0], 200)
        self.assertEqual(self.get('/api/fichas'), [])

    def test_sin_escribir_la_contrasena_no_entrega_nada_ni_sale_a_internet(self):
        self.enterContext(mock.patch.object(guardado, 'COST', 2 ** 10))
        self.enterContext(mock.patch.object(guardado, 'key', None))
        self.addCleanup(guardado.FILE.unlink)
        tor = self.enterContext(mock.patch.object(panel, 'TOR', mock.Mock(hidden=False, ready=False, progress=0, problem='')))
        self.post('/api/ficha', {'id': None, 'nombre': 'Persona de prueba', 'notas': ''})
        self.assertEqual(self.post('/api/clave', {'actual': '', 'nueva': 'corta'})[0], 400)
        self.assertEqual(self.post('/api/clave', {'actual': '', 'nueva': 'una contraseña de prueba'})[0], 200)
        self.assertEqual([self.get('/api/estado')[k] for k in ('bloqueado', 'clave')], [False, True])
        guardado.key = None
        self.assertEqual([self.get('/api/estado')[k] for k in ('bloqueado', 'clave')], [True, False])
        self.assertEqual(self.request('GET', '/')[0], 200, 'la ventana sí se abre, para poder escribirla')
        with mock.patch.object(panel.webbrowser, 'open') as opened, mock.patch.object(panel, 'Search') as search:
            for path in ('/api/historial', '/api/fichas', '/api/catalogo'):
                self.assertEqual(self.request('GET', path, headers={'X-Panel': '1'})[0], 403, path)
            for path, body in (('/api/abrir', {'urls': ['https://example.com/']}), ('/api/ocultar', {'activo': False}),
                               ('/api/buscar', {'tipo': 'dominio', 'valor': 'example.com', 'herramientas': ['crtsh']}), ('/api/imagen', {}), ('/api/padron', {}),
                               ('/api/clave', {'actual': '', 'nueva': ''}), ('/api/limpiar', {'que': 'historial'})):
                self.assertEqual(self.post(path, body)[0], 403, path)
        opened.assert_not_called()
        search.assert_not_called()
        status, body = self.post('/api/entrar', {'clave': 'no es esta'})
        self.assertEqual((status, json.loads(body)['error']), (400, 'Contraseña incorrecta.'))
        tor.start.assert_not_called()
        self.assertEqual(self.post('/api/entrar', {'clave': 'una contraseña de prueba'})[0], 200)
        tor.start.assert_called_once()
        self.assertEqual(self.get('/api/fichas')[0]['nombre'], 'Persona de prueba')

    def hide(self, progress=100, tunnel=1):
        tor = red.Tor([], panel.HOME / 'tor')
        tor.hidden, tor.process, tor.progress, tor.tunnel, tor.socks = True, mock.Mock(poll=lambda: None), progress, tunnel, 2222
        patch = mock.patch.object(panel, 'TOR', tor)
        patch.start()
        self.addCleanup(patch.stop)

    def test_siempre_se_abre_con_la_ip_oculta_aunque_la_ultima_vez_se_apagara(self):
        guardado.set_setting('ocultar', False)
        tor = self.enterContext(mock.patch.object(panel, 'TOR', mock.Mock(hidden=True)))
        for name in ('Server', 'open_window', 'stop_all'):
            self.enterContext(mock.patch.object(panel, name))
        panel.main()
        tor.start.assert_called_once()

    def test_mientras_tor_no_este_listo_no_sale_nada(self):
        self.hide(progress=45)
        engine = mock.Mock()
        with mock.patch.dict(next(t for t in panel.CATALOG if t['id'] == 'crtsh'), motores={'dominio': engine}), \
                mock.patch.object(panel.webbrowser, 'open') as opened, mock.patch.object(panel.subprocess, 'Popen') as popen, \
                mock.patch.object(panel.urllib.request.OpenerDirector, 'open') as asked:
            for path, body in (('/api/buscar', {'tipo': 'dominio', 'valor': 'example.com', 'herramientas': ['crtsh']}),
                               ('/api/abrir', {'urls': ['https://example.com/']}), ('/api/lanzar', {'id': 'spiderfoot'}),
                               ('/api/lanzar', {'id': 'recon-ng'}), ('/api/mi-ip', {}), ('/api/comprobar', {})):
                with self.subTest(path=path):
                    status, answer = self.post(path, body)
                    self.assertEqual(status, 400)
                    self.assertIn('Tor', json.loads(answer)['error'])
            for untouched in (engine, opened, popen, asked):
                untouched.assert_not_called()

    def test_con_la_ip_oculta_los_enlaces_se_abren_por_tor(self):
        self.hide()
        self.addCleanup(panel.RUNNING.clear)
        with mock.patch.object(panel.webbrowser, 'open') as opened, mock.patch.object(panel.subprocess, 'Popen') as popen:
            self.assertEqual(self.post('/api/abrir', {'urls': ['https://example.com/', 'https://example.org/']})[0], 200)
        opened.assert_not_called()
        command = popen.call_args.args[0]
        self.assertIn('--proxy-server=socks5://127.0.0.1:2222', command)
        self.assertEqual(command[-2:], ['https://example.com/', 'https://example.org/'])

    def test_con_la_ip_oculta_las_busquedas_de_google_van_a_duckduckgo(self):
        self.hide()
        self.addCleanup(panel.RUNNING.clear)
        with mock.patch.object(panel.subprocess, 'Popen') as popen:
            self.post('/api/abrir', {'urls': ['https://www.google.com/search?q=%28ext%3Adoc+%7C+ext%3Apdf%29+intext%3A%2212025550123%22', 'https://www.google.com/maps']})
        search, other = popen.call_args.args[0][-2:]
        self.assertEqual(search, f'{panel.DUCK}/?q=%28filetype%3Adoc+OR+filetype%3Apdf%29+%2212025550123%22')
        self.assertEqual(other, 'https://www.google.com/maps')
        link, = panel.links('google', 'informe anual', panel.Area('CR', ('Costa Rica',)))
        self.assertTrue(unquote(link['url']).endswith('q=informe anual "Costa Rica"'), 'DuckDuckGo no tiene el filtro de país de Google')

    def test_la_consola_de_recon_no_manda_estadisticas_a_google(self):
        with mock.patch.object(panel, 'launch') as launch:
            panel.open_recon()
        self.assertIn('--no-analytics', launch.call_args.args)

    def test_ninguna_ventana_abre_con_el_aviso_de_opcion_no_admitida(self):
        with mock.patch.object(panel.subprocess, 'Popen') as popen:
            panel.browser('ventana')
        self.assertIn('--test-type', popen.call_args.args[0])

    def test_la_ventana_del_panel_no_guarda_la_contrasena_ni_lo_que_se_escribe(self):
        with mock.patch.object(panel.subprocess, 'Popen') as popen:
            panel.open_window()
        self.assertLessEqual({'--incognito', '--inprivate'}, set(popen.call_args.args[0]), 'la primera la entiende Chrome; la segunda, Edge')

    def test_abierto_desde_un_instalador_no_cree_que_cerraron_la_ventana(self):
        with mock.patch.dict(os.environ, __COMPAT_LAYER='Installer'), mock.patch.object(panel.subprocess, 'Popen') as popen:
            panel.open_window()
            self.assertIsNone(popen.call_args.kwargs.get('env', os.environ).get('__COMPAT_LAYER'))

    def test_ninguna_ventana_busca_aparatos_en_la_red_de_casa(self):
        with mock.patch.object(panel.subprocess, 'Popen') as popen:
            panel.browser('ventana')
        off = next(a for a in popen.call_args.args[0] if a.startswith('--disable-features='))
        self.assertIn('MediaRouter', off.split('=')[1].split(','))

    def test_una_videollamada_no_ensena_la_ip_real(self):
        asked = threading.Event()

        class Page(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Type', 'text/html')
                self.end_headers()
                self.wfile.write(b"""<script>(async () => {
                    const pc = new RTCPeerConnection({ iceServers: [{ urls: 'stun:127.0.0.1:%d' }] });
                    pc.createDataChannel('x');
                    await pc.setLocalDescription(await pc.createOffer());
                    setTimeout(() => fetch('/listo', { method: 'POST' }), 2000);
                })()</script>""" % udp.getsockname()[1])

            def do_POST(self):
                asked.set()
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        def leaks(open_page):
            asked.clear()
            process = open_page(f'http://127.0.0.1:{web.server_port}/')
            loaded = asked.wait(30)
            panel.kill(process)
            process.wait()
            self.assertTrue(loaded, 'la página no llegó a cargar')
            try:
                return bool(udp.recvfrom(2048))
            except BlockingIOError:
                return False

        def private(url):
            real = subprocess.Popen
            with mock.patch.object(panel.subprocess, 'Popen', lambda args, **kw: real([*args, '--headless=new'], **kw)):
                panel.open_urls([url])
            return panel.RUNNING.pop()

        self.hide()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp, HTTPServer(('127.0.0.1', 0), Page) as web:
            udp.bind(('127.0.0.1', 0))
            udp.setblocking(False)
            threading.Thread(target=web.serve_forever, daemon=True).start()
            try:
                self.assertFalse(leaks(private))
                self.assertTrue(leaks(lambda url: panel.browser('sin-proteger', '--headless=new', '--incognito', url)), 'la prueba no mide nada')
            finally:
                web.shutdown()

    def test_edge_no_abre_enlaces_con_la_ip_oculta(self):
        self.hide()
        with tempfile.TemporaryDirectory() as pc:
            edge = Path(pc) / 'Microsoft/Edge/Application/msedge.exe'
            edge.parent.mkdir(parents=True)
            edge.touch()
            with mock.patch.dict(os.environ, {'ProgramFiles': '', 'LOCALAPPDATA': '', 'ProgramFiles(x86)': pc}), \
                    mock.patch.object(panel.subprocess, 'Popen') as popen:
                status, answer = self.post('/api/abrir', {'urls': ['https://example.com/']})
                self.assertEqual(status, 400)
                self.assertIn('Chrome', json.loads(answer)['error'])
                popen.assert_not_called()
                panel.open_window()
        self.assertEqual(popen.call_args.args[0][0], str(edge))

    def test_la_ventana_del_panel_no_puede_preguntar_afuera_por_los_enlaces_que_muestra(self):
        with mock.patch.object(panel.subprocess, 'Popen') as popen:
            panel.open_window()
        self.assertLessEqual({'--proxy-server=127.0.0.1:9', '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1'},
                             set(popen.call_args.args[0]))

    def test_lo_que_rechaza_tor_no_se_consulta_con_la_ip_oculta(self):
        self.hide()
        engine = mock.Mock()
        with mock.patch.dict(next(t for t in panel.CATALOG if t['id'] == 'shodan'), motores={'ip': engine}):
            status, body = self.post('/api/buscar', {'tipo': 'ip', 'valor': '1.1.1.1', 'herramientas': ['shodan']})
        self.assertEqual(status, 400)
        self.assertIn('Tor', json.loads(body)['error'])
        engine.assert_not_called()

    def test_con_la_ip_oculta_no_se_abre_lo_que_rechaza_tor(self):
        def offered():
            return {link['id'] for link in json.loads(self.post('/api/enlaces', {'tipo': 'correo', 'valor': 'test@example.com'})[1])['enlaces']}
        self.assertLess({'hibp:0', 'dorks:0'}, offered())
        self.hide()
        self.assertNotIn('hibp:0', offered())
        self.assertIn('dorks:0', offered())

    def test_lo_que_rechaza_tor_tiene_quien_lo_sustituya(self):
        by_name = {t['nombre']: t for t in panel.CATALOG}
        rejected = [t for t in panel.CATALOG if 'sin_tor' in t]
        self.assertEqual({t['id'] for t in rejected}, {'shodan', 'hibp', 'registro-civil', 'censys', 'yandex', 'earth', 'flightradar'})
        for tool in rejected:
            other = by_name[tool['sin_tor']]
            self.assertNotIn('sin_tor', other)
            self.assertLessEqual({*tool.get('motores', {}), *tool.get('enlaces', {})}, {*other.get('motores', {}), *other.get('enlaces', {})}, tool['id'])

    def test_el_primer_enlace_de_cada_pagina_acepta_tor(self):
        for kind in ('lugar', 'vuelo', 'barco', 'imagen', 'google'):
            first = next(t for t in panel.CATALOG if kind in t.get('enlaces', {}))
            self.assertNotIn('sin_tor', first, f'{kind}: Enter abre el primero')

    def test_las_consultas_del_propio_panel_van_por_el_tunel(self):
        lines = []

        class Tunnel(BaseHTTPRequestHandler):
            def do_CONNECT(self):
                lines.append((self.path, self.headers.get('Proxy-Authorization')))
                self.send_error(502)
            do_GET = do_CONNECT

            def log_message(self, *a):
                pass
        server = HTTPServer(('127.0.0.1', 0), Tunnel)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.hide(tunnel=server.server_port)
        with mock.patch.object(panel.time, 'sleep'), mock.patch('urllib.request.proxy_bypass_registry', return_value=True):
            for url in ('https://example.com/a', 'http://example.com/sin-cifrar'):
                with self.assertRaises(panel.ToolError):
                    panel.fetch_json(url, tries=2)
        self.assertEqual([path for path, _ in lines], ['example.com:443'] * 2 + ['http://example.com/sin-cifrar'] * 2)
        self.assertEqual(len({login for _, login in lines}), 4, 'cada consulta, por su propio circuito')

    def test_si_cambian_de_modo_a_media_consulta_no_se_reintenta_por_la_otra_via(self):
        for before in (True, False):
            with self.subTest(oculta=before):
                self.hide()
                panel.TOR.hidden = before
                with mock.patch.object(panel.time, 'sleep', lambda _: setattr(panel.TOR, 'hidden', not before)), \
                        mock.patch.object(panel, 'opener', side_effect=OSError) as opener, \
                        self.assertRaisesRegex(panel.ToolError, 'Detenida'):
                    panel.fetch_json('https://example.com/', tries=3)
                opener.assert_called_once_with(before)

    def test_una_herramienta_hereda_el_tunel_y_el_guardia(self):
        self.hide()
        code = 'import os; print(os.environ["HTTPS_PROXY"]); print(os.environ["PYTHONPATH"])'
        with mock.patch.dict(panel.PROGRAMS, x=[Path(sys.executable), '-c', code]):
            events = [json.loads(e) for e in panel.Search({'x': lambda q, run: (panel.found('Env', s) for s in run('x'))}, 'q') if e]
        proxy, path = (e['titulo'] for e in events[:2])
        self.assertRegex(proxy, r'^http://\w+:x@127\.0\.0\.1:1$')
        self.assertEqual(path.split(os.pathsep), [str(red.GUARD), str(panel.TOOLS / 'x/paquetes')])

    def test_maigret_solo_abre_muchas_conexiones_por_tor(self):
        def at_once():
            run = FakeRun('')
            list(panel.maigret('octocat', run))
            return run.args[run.args.index('--max-connections') + 1]
        self.assertEqual(at_once(), '10', 'con más, el DNS de una red de casa se satura')
        self.hide()
        self.assertEqual(at_once(), '40')

    def test_theharvester_solo_usa_fuentes_que_pasan_por_tor(self):
        report = {'harvester.json': '{}'}
        run = FakeRun(files=report)
        list(panel.theharvester('example.com', run))
        self.assertIn('thc', run.args[run.args.index('-b') + 1].split(','))
        self.assertNotIn('-p', run.args)
        self.hide()
        run = FakeRun(files=report)
        list(panel.theharvester('example.com', run))
        self.assertNotIn('thc', run.args[run.args.index('-b') + 1].split(','), 'esa fuente ignora el proxy')
        self.assertIn('-p', run.args)
        self.assertIn('@127.0.0.1:1', (panel.HOME / '.theHarvester/proxies.yaml').read_text())

    def test_cambiar_de_modo_detiene_lo_que_ya_corria(self):
        tor = red.Tor([sys.executable, '-c', 'import time; time.sleep(60)'], panel.HOME / 'tor')
        self.addCleanup(tor.stop)
        with mock.patch.object(panel, 'TOR', tor), \
                mock.patch.dict(panel.PROGRAMS, x=[Path(sys.executable), '-c', 'import time; print("ya", flush=True); time.sleep(60)']):
            search = panel.Search({'x': lambda q, run: (panel.found('Datos', s) for s in run('x'))}, 'q')
            next(e for e in search if e)
            self.assertEqual(self.post('/api/ocultar', {'activo': True})[0], 200)
            end = [json.loads(e) for e in search if e][-1]
            self.assertEqual(end['error'], 'Detenida.')
            self.assertEqual(self.get('/api/estado')['oculta'], True)
            self.post('/api/ocultar', {'activo': False})
            self.assertEqual(self.get('/api/estado')['oculta'], False)


if __name__ == '__main__':
    unittest.main()
