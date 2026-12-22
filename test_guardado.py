import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import guardado

FOUND = [{'id': 'Perfiles|github.com', 'grupo': 'Perfiles', 'titulo': 'GitHub', 'urls': ['https://github.com/octocat'],
          'datos': {'Nombre': 'Ñandú'}, 'por': ['sherlock'], 'dudoso': False},
         {'id': 'Perfiles|tiktok.com', 'grupo': 'Perfiles', 'titulo': 'TikTok', 'urls': [], 'datos': {}, 'por': ['sherlock'], 'dudoso': True}]
ENDS = [{'herramienta': 'sherlock', 'total': 2, 'error': None, 'sin_respuesta': 3, 'segundos': 9}]


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='panel-guardado-')
        self.addCleanup(folder.cleanup)
        guardado.FILE = Path(folder.name) / 'mis-datos/panel.db'


class Historial(Base):
    def add(self, value='octocat', complete=True):
        number = guardado.start('usuario', value, True)
        guardado.finish(number, complete, ENDS, FOUND)
        return number

    def test_una_busqueda_vuelve_como_estaba(self):
        number = self.add()
        entry, = guardado.history()
        self.assertEqual({k: entry[k] for k in ('id', 'tipo', 'valor', 'oculta', 'guardada', 'completa', 'total')},
                         {'id': number, 'tipo': 'usuario', 'valor': 'octocat', 'oculta': 1, 'guardada': 0, 'completa': 1, 'total': 1})
        self.assertNotIn('hallazgos', entry, 'la lista no carga los resultados: un dominio trae miles')
        full = guardado.search(number)
        self.assertEqual((full['hallazgos'], full['herramientas']), (FOUND, ENDS))

    def test_si_el_panel_se_cierra_a_media_busqueda_queda_anotada(self):
        guardado.start('usuario', 'octocat', False)
        entry, = guardado.history()
        self.assertEqual((entry['completa'], entry['total']), (0, 0))
        self.assertEqual(guardado.search(entry['id'])['hallazgos'], [])

    def test_borrar_el_historial_respeta_lo_guardado_y_las_fichas(self):
        kept, _ = self.add('uno'), self.add('dos')
        guardado.keep(kept, True)
        guardado.save_person(None, 'Persona de prueba', '')
        guardado.clear_history()
        self.assertEqual([e['valor'] for e in guardado.history()], ['uno'])
        self.assertEqual(len(guardado.people()), 1)

    def test_lo_borrado_desaparece_del_archivo(self):
        guardado.forget(self.add('nombre-que-no-debe-quedar'))
        self.assertEqual(guardado.history(), [])
        self.assertNotIn(b'nombre-que-no-debe-quedar', guardado.FILE.read_bytes())

    def test_lo_que_solo_se_abre_en_el_navegador_se_anota_una_vez_seguida(self):
        for value in ('AM404', 'AM404', 'XA-AMX', 'AM404'):
            guardado.visit('vuelo', value, False)
        self.assertEqual([e['valor'] for e in guardado.history()], ['AM404', 'XA-AMX', 'AM404'])
        self.assertIsNone(guardado.history()[0]['total'])

    def test_la_anterior_es_la_ultima_completa_del_mismo_dato(self):
        self.assertIsNone(guardado.previous(self.add()))
        self.add('otro')
        self.add(complete=False)
        guardado.visit('usuario', 'octocat', False)
        found, tools = FOUND, ENDS + [{**ENDS[0], 'herramienta': 'maigret', 'error': 'El sitio no respondió.'}]
        number = guardado.start('usuario', 'octocat', True)
        self.assertEqual(guardado.previous(number)['ids'], [f['id'] for f in found])
        guardado.finish(number, True, tools, found[:1])
        last = guardado.previous(guardado.start('usuario', 'octocat', True))
        self.assertEqual((last['ids'], last['herramientas']), ([found[0]['id']], ['sherlock']), 'la que falló no sirve para comparar')
        self.assertEqual(guardado.search(number)['antes']['ids'], [f['id'] for f in found])

    def test_dos_archivos_con_el_mismo_nombre_no_se_comparan(self):
        for _ in range(2):
            number = guardado.start('archivo', 'imagen.png', True)
            guardado.finish(number, True, ENDS, FOUND)
        self.assertIsNone(guardado.previous(number))

    def test_pedir_una_que_ya_no_esta_lo_explica(self):
        with self.assertRaises(ValueError):
            guardado.search(99)


class Fichas(Base):
    def person(self):
        return guardado.save_person(None, ' Persona de prueba ', '')

    def fact(self, person, **changes):
        return guardado.add_fact(**{'persona': person, 'tipo': 'Perfiles', 'valor': 'GitHub', 'url': 'https://github.com/octocat',
                                    'detalles': {'Nombre': 'Ñandú'}, 'origen': 'Sherlock, al buscar octocat', **changes})

    def test_un_dato_nuevo_entra_sin_confirmar_y_con_su_origen(self):
        self.fact(self.person())
        person, = guardado.people()
        self.assertEqual(person['nombre'], 'Persona de prueba')
        fact, = person['datos']
        self.assertEqual((fact['estado'], fact['origen'], fact['detalles']),
                         ('sin confirmar', 'Sherlock, al buscar octocat', {'Nombre': 'Ñandú'}))

    def test_se_puede_confirmar_descartar_y_anotar(self):
        number = self.fact(self.person())
        guardado.update_fact(number, 'descartado', 'es otra persona')
        fact, = guardado.people()[0]['datos']
        self.assertEqual((fact['estado'], fact['nota']), ('descartado', 'es otra persona'))
        with self.assertRaises(ValueError):
            guardado.update_fact(number, 'seguro', '')

    def test_no_repite_el_mismo_dato_en_la_misma_ficha(self):
        one, two = self.person(), self.person()
        self.fact(one)
        with self.assertRaisesRegex(ValueError, 'ya está'):
            self.fact(one)
        self.fact(two)
        for _ in range(2):
            if _:
                self.assertRaises(ValueError, self.fact, one, tipo='Correo', valor='test@example.com', url=None)
            else:
                self.fact(one, tipo='Correo', valor='test@example.com', url=None)

    def test_rechaza_nombres_vacios_y_enlaces_que_no_son_web(self):
        with self.assertRaises(ValueError):
            guardado.save_person(None, '  ', '')
        with self.assertRaises(ValueError):
            self.fact(self.person(), url='file:///C:/x')
        with self.assertRaises(ValueError):
            self.fact(999)

    def test_borrar_una_ficha_borra_sus_datos_del_archivo(self):
        person, other = self.person(), self.person()
        self.fact(person, valor='dato-que-no-debe-quedar')
        guardado.delete_person(person)
        self.assertEqual([p['id'] for p in guardado.people()], [other])
        self.assertNotIn(b'dato-que-no-debe-quedar', guardado.FILE.read_bytes())

    def test_editar_una_ficha_no_crea_otra(self):
        number = self.person()
        self.assertEqual(guardado.save_person(number, 'Otro nombre', 'unas notas'), number)
        person, = guardado.people()
        self.assertEqual((person['nombre'], person['notas']), ('Otro nombre', 'unas notas'))


class Ajustes(Base):
    def test_recuerda_la_eleccion(self):
        self.assertTrue(guardado.setting('ocultar', True))
        guardado.set_setting('ocultar', False)
        self.assertFalse(guardado.setting('ocultar', True))


class Clave(Base):
    WORD = 'una contraseña de prueba'

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(guardado, 'COST', 2 ** 10))
        self.enterContext(mock.patch.object(guardado, 'key', None))

    def add(self, value='octocat'):
        number = guardado.start('usuario', value, True)
        guardado.finish(number, True, ENDS, FOUND)
        return number

    def reopen(self, word=WORD):
        guardado.key = None
        self.assertTrue(guardado.locked())
        guardado.unlock(word)

    def test_lo_que_ya_habia_queda_cifrado_y_vuelve_al_escribirla(self):
        number = self.add()
        guardado.save_person(None, 'Persona de prueba', '')
        self.assertFalse(guardado.locked())
        guardado.protect('', self.WORD)
        for text in (b'octocat', b'Persona de prueba', b'SQLite', b'busquedas'):
            self.assertNotIn(text, guardado.FILE.read_bytes())
        self.assertEqual([f.name for f in guardado.FILE.parent.iterdir()], ['panel.db'], 'no deja al lado una copia sin cifrar')
        self.reopen()
        self.assertEqual(guardado.search(number)['hallazgos'], FOUND)
        self.assertEqual(guardado.people()[0]['nombre'], 'Persona de prueba')

    def test_sin_la_correcta_no_se_abre_ni_se_estropea(self):
        self.add()
        guardado.protect('', self.WORD)
        guardado.key, before = None, guardado.FILE.read_bytes()
        for word in ('otra contraseña', ''):
            with self.assertRaisesRegex(ValueError, 'incorrecta'):
                guardado.unlock(word)
        self.assertTrue(guardado.locked())
        self.assertRaises(Exception, guardado.history)
        self.assertRaises(Exception, self.add)
        self.assertEqual(guardado.FILE.read_bytes(), before)

    def test_lo_nuevo_y_lo_borrado_tambien_se_conservan(self):
        guardado.protect('', self.WORD)
        kept, _ = self.add('uno'), self.add('dos')
        guardado.keep(kept, True)
        guardado.set_setting('ocultar', False)
        full = guardado.FILE.stat().st_size
        self.reopen()
        self.assertEqual([e['valor'] for e in guardado.history()], ['dos', 'uno'])
        self.assertFalse(guardado.setting('ocultar', True))
        for i in range(40):
            guardado.start('usuario', f'{i}-' + 'x' * 2000, True)
        guardado.clear_history()
        self.assertLessEqual(guardado.FILE.stat().st_size, full, 'borrar el historial devuelve el espacio')
        self.reopen()
        self.assertEqual([e['valor'] for e in guardado.history()], ['uno'])

    def test_cambiarla_o_quitarla_pide_la_actual(self):
        self.add()
        guardado.protect('', self.WORD)
        for new in ('otra contraseña', ''):
            with self.assertRaisesRegex(ValueError, 'incorrecta'):
                guardado.protect('no es esta', new)
        self.reopen()
        guardado.protect(self.WORD, 'otra contraseña')
        self.assertRaises(ValueError, self.reopen)
        self.reopen('otra contraseña')
        guardado.protect('otra contraseña', '')
        self.assertFalse(guardado.locked())
        self.assertIsNone(guardado.key)
        self.assertEqual(guardado.history()[0]['valor'], 'octocat')

    def test_no_acepta_una_corta(self):
        with self.assertRaisesRegex(ValueError, '8'):
            guardado.protect('', '1234567')
        self.assertIsNone(guardado.key)

    def test_si_no_se_puede_escribir_el_archivo_todo_sigue_como_estaba(self):
        self.add()
        guardado.protect('', self.WORD)
        with mock.patch.object(guardado.os, 'replace', side_effect=PermissionError('en uso')), mock.patch.object(guardado.time, 'sleep'):
            self.assertRaises(PermissionError, guardado.protect, self.WORD, 'otra contraseña')
            self.assertRaises(PermissionError, guardado.protect, self.WORD, '')
            self.assertRaises(PermissionError, self.add, 'dos')
        self.assertEqual([f.name for f in guardado.FILE.parent.iterdir()], ['panel.db'], 'la copia a medias, al quitarla, iría sin cifrar')
        self.assertEqual([e['valor'] for e in guardado.history()], ['octocat'])
        self.reopen()

    def test_espera_si_el_antivirus_tiene_el_archivo_abierto(self):
        guardado.protect('', self.WORD)
        replace, busy = os.replace, [PermissionError('en uso')] * 3
        with mock.patch.object(guardado.os, 'replace', side_effect=lambda *a: replace(*a) if not busy else self.fail_with(busy.pop())), \
                mock.patch.object(guardado.time, 'sleep'):
            self.add()
        self.reopen()
        self.assertEqual(len(guardado.history()), 1)

    def fail_with(self, error):
        raise error

    def test_varias_busquedas_a_la_vez_no_se_pisan(self):
        for word in ('', self.WORD):
            with self.subTest(word=word):
                before = len(guardado.history())
                threads = [threading.Thread(target=self.add) for _ in range(12)]
                [t.start() for t in threads]
                guardado.protect('', word)
                [t.join() for t in threads]
                self.assertEqual(len(guardado.history()), before + 12)
        self.reopen()
        self.assertEqual(len(guardado.history()), 24)


if __name__ == '__main__':
    unittest.main()
