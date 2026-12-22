import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import red

TOOLS = Path(__file__).parent / 'herramientas'
PYTHONS = [p for p in (TOOLS / 'python311/python.exe', TOOLS / 'python314/python.exe') if p.exists()] or [Path(sys.executable)]
OUTSIDE = '192.0.2.1'


class Guardia(unittest.TestCase):
    def guarded(self, code):
        env = {**os.environ, 'PYTHONPATH': str(red.GUARD), 'PYTHONUTF8': '1', 'HTTPS_PROXY': ''}
        runs = [subprocess.run([p, '-c', code], env=env, capture_output=True, encoding='utf-8', timeout=60) for p in PYTHONS]
        return [r.stdout + ''.join(r.stderr.splitlines()[-1:]) for r in runs]

    def test_bloquea_toda_conexion_directa(self):
        for name, code in {
            'normal': f'import socket; socket.create_connection(("{OUTSIDE}", 80), 3)',
            'asyncio': f'import asyncio; asyncio.run(asyncio.open_connection("{OUTSIDE}", 80))',
            'udp': f'import socket; socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("{OUTSIDE}", 53))',
        }.items():
            for output in self.guarded(code):
                self.assertIn(f'Conexión directa bloqueada: {OUTSIDE}', output, name)

    def test_deja_hablar_con_este_equipo_que_es_donde_escucha_tor(self):
        with socket.create_server(('127.0.0.1', 0)) as server:
            port = server.getsockname()[1]
            for code in (f'import socket; socket.create_connection(("127.0.0.1", {port}), 3); print("llegó")',
                         f'import asyncio; asyncio.run(asyncio.open_connection("127.0.0.1", {port})); print("llegó")'):
                for output in self.guarded(code):
                    self.assertEqual(output.strip(), 'llegó')

    def test_los_nombres_se_preguntan_por_https_y_no_al_proveedor_de_internet(self):
        code = '''
import io, json, socket, sitecustomize
def fake(url, timeout):
    print(url.split("?")[1])
    kind = 12 if "PTR" in url else 28 if "AAAA" in url else 1
    data = {12: "uno.example.", 28: "2001:db8::7", 1: "192.0.2.7"}[kind]
    return io.BytesIO(json.dumps({"Answer": [{"type": 5, "data": "alias.example."}, {"type": kind, "data": data}]}).encode())
sitecustomize.urlopen = fake
print(socket.gethostbyname_ex("ejemplo.test"))
print(socket.gethostbyaddr("192.0.2.7"))
print([a[4][0] for a in socket.getaddrinfo("ejemplo.test", None, socket.AF_INET6)])
'''
        for output in self.guarded(code):
            self.assertEqual(output.splitlines(), [
                'name=ejemplo.test&type=A', "('ejemplo.test', [], ['192.0.2.7'])",
                'name=7.2.0.192.in-addr.arpa&type=PTR', "('uno.example', [], ['192.0.2.7'])",
                'name=ejemplo.test&type=AAAA', "['2001:db8::7']"])

    def test_sin_tor_tampoco_resuelve_nombres(self):
        for call in ('gethostbyname_ex("example.com")', 'gethostbyname("example.com")', 'getaddrinfo("example.com", 443)',
                     'gethostbyaddr("192.0.2.7")', 'create_connection(("example.com", 443), 3)'):
            for output in self.guarded(f'import socket; print("SALIÓ", socket.{call})'):
                self.assertNotIn('SALIÓ', output)
                self.assertIn('Error', output)


class Conexion(unittest.TestCase):
    def tor(self, code):
        folder = tempfile.TemporaryDirectory(prefix='panel-tor-', ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        script = Path(folder.name) / 'falso.py'
        script.write_text(code, encoding='utf-8')
        tor = red.Tor([sys.executable, str(script)], Path(folder.name) / 'estado')
        self.addCleanup(tor.stop)
        return tor

    def wait(self, condition):
        for _ in range(100):
            if condition():
                return
            time.sleep(.05)
        self.fail('no ocurrió en 5 segundos')

    LINE = 'print("Dec 21 10:00:00.000 [notice] Bootstrapped {}", flush=True)\n'

    def test_solo_esta_lista_al_completar_la_conexion(self):
        half, done = self.LINE.format('45% (loading_descriptors): Loading'), self.LINE.format('100% (done): Done')
        tor = self.tor('import time\n' + half + 'time.sleep(30)')
        self.assertFalse(tor.hidden)
        tor.start()
        self.wait(lambda: tor.progress == 45)
        self.assertTrue(tor.hidden)
        self.assertFalse(tor.ready)
        tor.stop()
        self.assertFalse(tor.hidden)

        tor = self.tor('import time\n' + done + 'time.sleep(30)')
        tor.start()
        self.wait(lambda: tor.ready)

    def test_si_se_atasca_lo_arranca_otra_vez_sin_dejar_de_ocultar(self):
        half, done = self.LINE.format('50% (loading_descriptors): Loading'), self.LINE.format('100% (done): Done')
        tor = self.tor('import pathlib, time\nbefore = pathlib.Path(__file__).with_name("ya")\n'
                       'if not before.exists():\n    before.touch()\n    ' + half + '    time.sleep(30)\n' + done + 'time.sleep(30)')
        with mock.patch.object(tor, 'stop') as stop:
            tor.start(patience=.5)
            self.wait(lambda: tor.ready)
            stop.assert_not_called()
        process = tor.process
        time.sleep(1.5)
        self.assertTrue(tor.ready and tor.process is process, 'una vez conectado no hay que reiniciarlo')

    def test_si_tor_se_cae_sigue_pidiendo_ocultar_pero_ya_no_esta_lista(self):
        tor = self.tor(self.LINE.format('100% (done): Done') + 'print("[err] Reading config failed", flush=True)')
        tor.start()
        self.wait(lambda: tor.problem)
        self.assertEqual((tor.hidden, tor.ready), (True, False))
        self.assertIn('Reading config failed', tor.problem)

    def test_si_tor_no_puede_ni_arrancar_tampoco_se_sale_directo(self):
        tor = self.tor('')
        tor.command = [str(TOOLS / 'no-existe.exe')]
        tor.start()
        self.assertEqual((tor.hidden, tor.ready), (True, False))
        self.assertIn('no pudo arrancar', tor.problem)

    def test_cada_busqueda_va_por_su_propio_circuito_y_con_el_guardia(self):
        tor = self.tor('')
        tor.tunnel, tor.socks = 1111, 2222
        one, two = tor.env('uno'), tor.env('dos')
        self.assertEqual(one['HTTPS_PROXY'], 'http://uno:x@127.0.0.1:1111')
        self.assertEqual(one['HTTP_PROXY'], 'socks5h://uno:x@127.0.0.1:2222', 'socks5h: el nombre del sitio también lo resuelve Tor')
        self.assertNotEqual(one['HTTPS_PROXY'], two['HTTPS_PROXY'])
        self.assertEqual(one['PYTHONPATH'], str(red.GUARD))


if __name__ == '__main__':
    unittest.main()
