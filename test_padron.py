import tempfile
import unittest
import zipfile
from pathlib import Path

import padron

PEOPLE = [
    ('000010001', '101001', 'ANA', 'PEREZ', 'MORA'),
    ('000010002', '401002', 'ANA LUISA', 'PEREZ', 'MUÑOZ'),
    ('000010003', '401002', 'LUIS', 'MORA', 'PEREZ'),
    ('000010004', '101001', 'ANABEL', 'PEREZ', 'SOTO'),
]
PLACES = '101001,SAN JOSE,CENTRAL,HOSPITAL\r\n401002,HEREDIA,BARVA,SAN PEDRO'


def write(path, people=PEOPLE, places=PLACES):
    rows = ''.join(f'{number},{code}, ,20300101,00001,{name:<30},{first:<26},{last:<26}\r\n' for number, code, name, first, last in people)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('PADRON_COMPLETO.txt', rows.encode('latin-1'))
        z.writestr('Distelec.txt', places.encode('latin-1'))
        z.writestr('LEAME.TXT', b'Datos inventados.')
    return path


class Padron(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='padron-prueba-')
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / 'padron.zip'

    def names(self, wanted):
        return [name for _, name, _ in padron.find(write(self.file), wanted, lambda: False)]

    def test_encuentra_todas_las_palabras_enteras_en_cualquier_orden(self):
        self.assertEqual(self.names('ana pérez'), ['Ana Perez Mora', 'Ana Luisa Perez Muñoz'])
        self.assertEqual(self.names('Pérez Mora'), ['Ana Perez Mora', 'Luis Mora Perez'])
        self.assertEqual(self.names('Zoe Pérez'), [])
        self.assertEqual(self.names('李 小龙'), [])

    def test_la_ene_y_los_acentos_se_escriben_como_se_quiera(self):
        for wanted in ('Muñoz', 'munoz', 'MÚÑOZ'):
            with self.subTest(wanted=wanted):
                self.assertEqual(self.names(wanted), ['Ana Luisa Perez Muñoz'])

    def test_da_la_cedula_y_el_lugar_donde_vota(self):
        self.assertEqual(list(padron.find(write(self.file), 'Luis Mora', lambda: False)), [('0-0001-0003', 'Luis Mora Perez', 'San Pedro, Barva, Heredia')])

    def test_por_cedula_da_solo_a_esa_persona_se_escriba_como_se_escriba(self):
        for wanted in ('0-0001-0003', '000010003', '0 0001 0003', '0-1-3', '00-0001-0003'):
            with self.subTest(wanted=wanted):
                self.assertEqual(self.names(wanted), ['Luis Mora Perez'])
        self.assertEqual(self.names('0-0001-0009'), [])
        self.assertEqual([padron.identity(text) for text in ('Ana Pérez', '12345', '8888-8888', '1-02345-0567')], [''] * 4)

    def test_un_codigo_sin_lugar_no_lo_detiene(self):
        write(self.file, places='101001,SAN JOSE,CENTRAL,HOSPITAL')
        self.assertEqual(list(padron.find(self.file, 'Luis Mora', lambda: False)), [('0-0001-0003', 'Luis Mora Perez', '')])

    def test_se_puede_detener(self):
        self.assertEqual(list(padron.find(write(self.file), 'Pérez', lambda: True)), [])

    def test_solo_acepta_el_zip_del_tse(self):
        padron.check(write(self.file))
        self.file.write_bytes(b'no es un zip')
        with self.assertRaisesRegex(ValueError, 'ZIP'):
            padron.check(self.file)
        for files in ({'fotos.txt': b'hola'}, {'a.txt': b'000010001,101001, ,20300101,00001,ANA,PEREZ,MORA\r\n'}, {'Distelec.txt': PLACES.encode()}, {}):
            with zipfile.ZipFile(self.file, 'w') as z:
                for name, data in files.items():
                    z.writestr(name, data)
            with self.subTest(files=list(files)), self.assertRaisesRegex(ValueError, 'ZIP'):
                padron.check(self.file)


if __name__ == '__main__':
    unittest.main()
