import asyncio
import http.client
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cuentas
import guardado
import panel
import red


TMP = tempfile.TemporaryDirectory(prefix='panel-prueba-')


def setUpModule():
    panel.HOME, guardado.FILE = Path(TMP.name), Path(TMP.name) / 'mis-datos/panel.db'


def tearDownModule():
    TMP.cleanup()


class FakeRun:
    def __init__(self, output='', files=None):
        self.outputs = output if isinstance(output, list) else [output]
        self.files, self.args, self.missed = files or {}, None, 0
        self.tmp = Path(tempfile.mkdtemp(dir=TMP.name))

    def __call__(self, tool, *args, **kw):
        self.args = [str(a) for a in args]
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


def titles(findings, group):
    return [f['titulo'] for f in findings if f['grupo'] == group]


def final_items(engines, value='octocat'):
    events = [json.loads(e) for e in panel.Search(engines, value) if e]
    return {e['titulo']: e for e in events if e['tipo'] == 'hallazgo'}


SHERLOCK = f'''[*] Checking username octocat on:
[-] 1337x: Blocked by bot detection (proxy may help)
[-] About.me: Not Found!
[+] GitHub: https://www.github.com/octocat
[-] HackerOne: Error Connecting
[-] Pinkbike: Illegal Username Format For This Site!
[+] TikTok: https://www.tiktok.com/@octocat
[*] Search completed with 2 results
[*] Checking username {panel.DECOY} on:
[-] 1337x: Blocked by bot detection (proxy may help)
[+] TikTok: https://www.tiktok.com/@{panel.DECOY}
[*] Search completed with 1 results'''

MAIGRET = f'''[-] Starting a search on top 510 sites from the Maigret database...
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
[!] Too many errors of type "Access denied" (4.31%). It's recommended to use --cloudflare-bypass
[*] Checking username {panel.DECOY} on:
[!] Too many errors of type "Bot protection" (9.8%)
[*] Short text report:'''

RECON = f'''[*] Retrieving url...
  Looking Up Data For: Octocat
[*] Checking: ArtStation
[*] Checking: Bandcamp
[*] Category: art
[*] Category: music
[*] Notes: None
[!] HTTPSConnectionPool(host='beta.cent.co', port=443): Max retries exceeded
[*] Resource: ArtStation
[*] Url: https://www.artstation.com/octocat
[*] Username: octocat
[*] --------------------------------------------------
[*] Resource: Bandcamp
[*] --------------------------------------------------
  Looking Up Data For: Zqxv8K3Wj7Pf2T
[!] HTTPSConnectionPool(host='beta.cent.co', port=443): Max retries exceeded
[*] 3 total (3 new) profiles found.'''


def profiles_db(output=RECON):
    return recon_run(output, 'profiles', *({'username': u, 'resource': r, 'url': url} for u, r, url in (
        ('octocat', 'ArtStation', 'https://www.artstation.com/octocat'), ('octocat', 'Bandcamp', 'https://bandcamp.com/octocat'),
        (panel.DECOY, 'Sitio Mentiroso', f'https://mentiroso.example/{panel.DECOY}'))))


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

    def test_sitio_que_solo_encuentra_al_inventado_no_aparece(self):
        items = final_items({'whatsmyname': lambda q, run: panel.whatsmyname(q, profiles_db())})
        self.assertNotIn('Sitio Mentiroso', items)

    def test_whatsmyname_no_mezcla_filas_aunque_la_pantalla_si(self):
        items = final_items({'whatsmyname': lambda q, run: panel.whatsmyname(q, profiles_db())})
        self.assertEqual({t: i['urls'] for t, i in items.items()}, {
            'ArtStation': ['https://www.artstation.com/octocat'], 'Bandcamp': ['https://bandcamp.com/octocat']})

    def test_whatsmyname_sin_su_lista_de_sitios_avisa(self):
        with self.assertRaises(panel.ToolError):
            list(panel.whatsmyname('octocat', profiles_db('[*] Retrieving url...\n[!] HTTPSConnectionPool: Max retries exceeded')))

    def test_cuenta_los_sitios_que_no_contestaron_por_el_usuario_real(self):
        for engine, run, missed in ((panel.sherlock, FakeRun(SHERLOCK), 2), (panel.maigret, FakeRun(MAIGRET), 73),
                                    (panel.whatsmyname, profiles_db(), 1)):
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

    def test_las_fechas_del_perfil_se_leen_igual_vengan_como_vengan(self):
        for raw, shown in (('1505980814', '2017-09-21 08:00 UTC'), ('1505980814000', '2017-09-21 08:00 UTC'),
                           ('2023-11-10T21:32:06.154Z', '2023-11-10 21:32 UTC'),
                           ('2024-02-18T04:00:07.607-08:00', '2024-02-18 12:00 UTC'),
                           ('2016-08-02 20:33:16+00:00', '2016-08-02 20:33 UTC'),
                           ('2013-10-07T14:31:13', '2013-10-07 14:31'),
                           ('2012-05-30 19:46:58 UTC', '2012-05-30 19:46:58 UTC'),
                           ('2014-11-19', '2014-11-19'), ('Se unió el 19 nov 2014', 'Se unió el 19 nov 2014')):
            self.assertEqual(panel.moment(raw), shown)

    def test_whatsmyname_consulta_al_usuario_y_al_inventado(self):
        run = profiles_db()
        list(panel.whatsmyname('octocat', run))
        source = next(a for a in run.args if a.startswith('SOURCE='))[len('SOURCE='):]
        self.assertEqual((run.tmp / source).read_text().split(), ['octocat', panel.DECOY])


class OtrosDatos(unittest.TestCase):
    def test_holehe_no_confunde_la_leyenda_con_un_sitio(self):
        out = ('**********************\n   test@example.com\n[x] about.me\n[-] adobe.com\n[+] spotify.com\n[x] ebay.com\n'
               '[+] office365.com\n\n[+] Email used, [-] Email not used, [x] Rate limit\n121 websites checked in 2.33 seconds')
        run = FakeRun(out)
        self.assertEqual([f['titulo'] for f in panel.holehe('test@example.com', run)], ['spotify.com', 'office365.com'])
        self.assertEqual(run.missed, 2)
        self.assertIn('-NP', run.args, 'sin -NP inicia recuperaciones de contraseña reales y puede avisar al dueño')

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
        commit = {'author': {'name': 'Octocat'}}
        rows = [{'author': None, 'commit': commit}, {'author': {'login': 'invalid-email-address'}, 'commit': commit},
                {'author': {'login': 'octocat'}, 'commit': commit}, {'author': {'login': 'octocat'}, 'commit': commit}]
        with mock.patch.object(panel, 'fetch_json', return_value={'total_count': 4, 'items': rows}) as fetch:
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
        self.assertEqual({g: titles(found, f'Google: {g}') for g in ('redes sociales', 'reputación', 'toda la web')}, {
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
        self.assertEqual((list(panel.whois_contacts('example.org', run)), run.missed), ([], 0))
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
                                ('lugar', 'Zócalo, Ciudad de México', 'Zócalo, Ciudad de México')):
            with self.subTest(raw=raw):
                self.assertEqual(panel.clean(kind, raw), want)

    def test_rechaza_datos_que_la_terminal_leeria_como_opciones_o_no_validos(self):
        for kind, raw in (('usuario', '--output=C:/x'), ('usuario', '-rf'), ('usuario', 'dos palabras'), ('usuario', ''),
                          ('usuario', 'a{?}b'), ('correo', '-x@example.com'), ('correo', 'sin-arroba'), ('telefono', '5512345678'),
                          ('telefono', '+52abc'), ('dominio', 'localhost'), ('dominio', '-d.com'), ('dominio', 'a b.com'),
                          ('ip', '999.1.1.1'), ('ip', '192.168.1.1'), ('pagina', 'file:///C:/x'), ('imagen', 'javascript:alert(1)'),
                          ('lugar', '   '), ('inexistente', 'x')):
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

    def test_catalogo_tiene_las_24_del_excel_y_4_mas_sin_filtrar_rutas(self):
        catalog = self.get('/api/catalogo')
        self.assertEqual(len(catalog), 28)
        self.assertNotIn('.exe', json.dumps(catalog))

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
        self.assertEqual(saved['herramientas'][0]['herramienta'], 'crtsh')
        self.assertNotIn('registro', saved['herramientas'][0])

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
        guardado.set_setting('ocultar', True)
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
                               ('/api/buscar', {'tipo': 'dominio', 'valor': 'example.com', 'herramientas': ['crtsh']}), ('/api/imagen', {}),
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

    def test_mientras_tor_no_este_listo_no_sale_nada(self):
        self.hide(progress=45)
        engine = mock.Mock()
        with mock.patch.dict(next(t for t in panel.CATALOG if t['id'] == 'crtsh'), motores={'dominio': engine}), \
                mock.patch.object(panel.webbrowser, 'open') as opened, mock.patch.object(panel.subprocess, 'Popen') as popen, \
                mock.patch.object(panel.urllib.request.OpenerDirector, 'open') as asked:
            for path, body in (('/api/buscar', {'tipo': 'dominio', 'valor': 'example.com', 'herramientas': ['crtsh']}),
                               ('/api/abrir', {'urls': ['https://example.com/']}), ('/api/lanzar', {'id': 'spiderfoot'}),
                               ('/api/lanzar', {'id': 'recon-ng'}), ('/api/mi-ip', {})):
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
        self.assertEqual({t['id'] for t in rejected}, {'shodan', 'hibp'})
        for tool in rejected:
            other = by_name[tool['sin_tor']]
            self.assertNotIn('sin_tor', other)
            self.assertLessEqual({*tool.get('motores', {}), *tool.get('enlaces', {})}, set(other['motores']), tool['id'])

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
            self.assertTrue(guardado.setting('ocultar', False), 'se recuerda para la próxima vez')
            self.post('/api/ocultar', {'activo': False})
            self.assertEqual(self.get('/api/estado')['oculta'], False)


if __name__ == '__main__':
    unittest.main()
