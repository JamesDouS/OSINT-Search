'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { test } = require('node:test');
const vm = require('node:vm');

const short = url => url.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '');
const { plain, usernames, userOf, COUNTRIES, whereabouts, nearness, nextSearch, isNew, sheet, mindMap } = vm.runInNewContext(
  `${readFileSync(`${__dirname}/pistas.js`, 'utf8')}; ({ plain, usernames, userOf, COUNTRIES, whereabouts, nearness, nextSearch, isNew, sheet, mindMap })`, { short });
const same = (actual, expected) => assert.deepEqual(JSON.parse(JSON.stringify(actual)), expected);

test('al filtrar dan igual los acentos y las mayúsculas', () => {
  assert.equal(plain('Pérez ÑANDÚ'), 'perez nandu');
});

test('los usuarios probables salen del nombre y el primer apellido', () => {
  const expected = ['juanperez', 'juan.perez', 'juan_perez', 'jperez', 'juanp', 'perezjuan'];
  for (const name of ['Juan Pérez', ' juan  PÉREZ López ', 'Juan Carlos Pérez López']) same(usernames(name), expected);
  for (const nothing of ['', 'Juan', '李 小龙']) same(usernames(nothing), []);
});

test('del enlace de un perfil sale el usuario para buscarlo en otras redes', () => {
  for (const [url, user] of [['https://www.instagram.com/ana.p', 'ana.p'], ['https://www.tiktok.com/@anap', 'anap'], ['https://www.reddit.com/user/anap', 'anap'],
    ['https://es.linkedin.com/in/ana-p%C3%A9rez-1a2b', 'ana-pérez-1a2b'], ['https://bsky.app/profile/anap.bsky.social', 'anap'], ['https://www.facebook.com/profile.php?id=7', ''],
    ['https://www.youtube.com/channel/UC1', ''], ['https://anap.tumblr.com', '']]) assert.equal(userOf(url), user, url);
});

test('están todos los países, con su nombre en español y en inglés', () => {
  assert.equal(Object.keys(COUNTRIES).length, 249);
  same([COUNTRIES.CR, COUNTRIES.MX, COUNTRIES.GB.slice(0, 3)], [['Costa Rica'], ['México', 'Mexico'], ['Reino Unido', 'United Kingdom', 'UK']]);
});

test('de lo guardado se recuperan el nombre, el lugar y el país', () => {
  for (const [text, name, place, code] of [['Ana Pérez, Heredia, Costa Rica', 'Ana Pérez', 'Heredia', 'CR'], ['Ana Pérez, México', 'Ana Pérez', '', 'MX'],
    ['Ana Pérez, Barva', 'Ana Pérez', 'Barva', ''], ['Ana Pérez', 'Ana Pérez', '', '']]) same(whereabouts(text), { name, place, code });
});

test('separa lo que es del país elegido, lo que es de otro y lo que no se sabe', () => {
  const cases = [
    [1, { paises: ['CR'] }], [-1, { paises: ['RU'] }], [0, {}],
    [1, { datos: { Biografía: 'Vivo en COSTA RICA 🌴' } }], [1, { titulo: 'Ana Pérez - Costa Rica' }],
    [-1, { datos: { Ubicación: 'Berlin, Germany' } }], [0, { datos: { Ubicación: 'San José' } }], [0, { datos: { Biografía: 'Me gusta Alemania' } }],
    [-1, { datos: { País: 'DE' } }], [1, { datos: { País: 'CR' } }], [1, { datos: { País: 'cr' } }],
    [1, { paises: ['RU'], datos: { Ubicación: 'Costa Rica' } }], [0, { datos: { Ubicación: 'Guadalupe, Goicoechea' } }],
    [1, { datos: { 'Vota en': 'San Pedro, Barva, Heredia' } }, 'Barva'], [0, { datos: { Biografía: 'barvaria' } }, 'Barva'],
  ];
  for (const [expected, item, place = ''] of cases) assert.equal(nearness({ titulo: 'x', datos: {}, paises: [], ...item }, 'CR', place), expected, JSON.stringify(item));
  assert.equal(nearness({ titulo: 'x', datos: { Ubicación: 'Berlin, Germany' }, paises: ['RU'] }, '', ''), 0, 'sin país elegido no se aparta nada');
  assert.equal(nearness({ titulo: 'x', datos: {} }, 'CR', ''), 0, 'las búsquedas guardadas antes no traen países');
});

test('cada resultado sabe con qué búsqueda sigue', () => {
  const cases = [
    ['Correos', 'ana@example.com', ['correo', 'ana@example.com']],
    ['Subdominios', 'www.example.com', ['dominio', 'www.example.com']],
    ['Otros sitios en el mismo servidor', 'example.org', ['dominio', 'example.org']],
    ['IPs', '1.1.1.1', ['ip', '1.1.1.1']],
    ['IP', '1.1.1.1', ['ip', '1.1.1.1']],
    ['Posibles nombres', 'Ana Pérez', ['nombre', 'Ana Pérez']],
    ['Nombre', 'Ana Pérez', ['nombre', 'Ana Pérez']],
    ['Personas con ese nombre', 'Ana Pérez', undefined],
    ['Usuario', 'ana.p', ['usuario', 'ana.p']],
    ['Usuario en GitHub', 'anap', ['usuario', 'anap']],
    ['Usuario', 'dos palabras', undefined],
    ['Contactos (WHOIS)', 'ana@example.com', ['correo', 'ana@example.com']],
    ['Contactos (WHOIS)', 'Ana Pérez', ['nombre', 'Ana Pérez']],
    ['Páginas de interés', 'https://example.com/a', ['pagina', 'https://example.com/a']],
    ['Teléfono', '+12025550123', ['telefono', '+12025550123']],
    ['Teléfono', '555-1234', undefined],
    ['Cuentas que enlazó esa persona', 'Twitter: https://twitter.com/anap/', ['usuario', 'anap']],
    ['Cuentas que enlazó esa persona', 'https://example.com/', undefined],
    ['Cuentas que enlazó esa persona', 'Telegram: @anap', undefined],
    ['Biografía', 'Ana Pérez', undefined],
    ['Correos posibles', 'ana@example.com', ['correo', 'ana@example.com']],
    ['Padrón electoral de Costa Rica', 'Ana Pérez Mora', ['nombre', 'Ana Pérez Mora']],
    ['Enlace de perfil', 'https://x.com/anap', ['perfil', 'https://x.com/anap']],
    ['Perfiles', 'Instagram', ['perfil', 'https://www.instagram.com/anap'], 'https://www.instagram.com/anap'],
    ['Personas con ese nombre', 'Ana Pérez', ['perfil', 'https://bsky.app/profile/anap'], 'https://bsky.app/profile/anap'],
    ['Personas con ese nombre', 'Ana Pérez', undefined, 'https://www.wikidata.org/wiki/Q1'],
    ['Enlaces del perfil', 'x.com/anap', ['perfil', 'https://x.com/anap'], 'https://x.com/anap'],
    ['Enlaces del perfil', 'example.com', undefined, 'https://example.com/'],
    ['Cuentas registradas', 'github.com', ['perfil', 'https://github.com/anap'], 'https://github.com/anap'],
    ['Cuentas registradas', 'spotify.com', undefined, 'https://spotify.com'],
    ['Enlace de perfil', 'https://x.com/anap', ['perfil', 'https://x.com/anap'], ''],
  ];
  for (const [label, value, expected, url] of cases) same([label, value, nextSearch(label, value, url)], [label, value, expected ?? null]);
});

test('solo es nuevo lo que faltaba y su herramienta sí funcionó entonces', () => {
  const before = { ids: ['a'], herramientas: ['sherlock'] };
  const item = (id, ...por) => ({ id, por, dudoso: false });
  assert.equal(isNew(item('b', 'sherlock', 'maigret'), before), true);
  assert.equal(isNew(item('a', 'sherlock'), before), false);
  assert.equal(isNew(item('b', 'maigret'), before), false);
  assert.equal(isNew({ ...item('b', 'sherlock'), dudoso: true }, before), false);
  assert.equal(isNew(item('b', 'sherlock'), null), false);
});

test('la tabla la entiende Excel y no puede ejecutar fórmulas ajenas', () => {
  const bytes = sheet([['Grupo', 'Ñandú 🎉'], ['=1+1', 'con "comillas"'], ['+12025550123', 'dos\nlíneas\ty tabulador'], ['-x', '@y']]);
  const text = Buffer.from(bytes.buffer).toString('utf16le');
  assert.equal(text, '\ufeff"Grupo"\t"Ñandú 🎉"\r\n"\'=1+1"\t"con ""comillas"""\r\n"\'+12025550123"\t"dos líneas y tabulador"\r\n"\'-x"\t"\'@y"');
});

test('en un mapa grande ninguna flecha pasa por detrás de otro cuadro', () => {
  const datos = Array.from({ length: 60 }, (_, i) => ({ tipo: `Tipo ${i % 7 ? 1 : i}`, valor: `Dato ${i}`, estado: 'confirmado', url: '', nota: '' }));
  const { nodes, edges } = JSON.parse(mindMap({ nombre: 'Persona', notas: 'Nota', datos }));
  const middle = id => nodes.filter(n => n.id === id).map(n => [n.x + n.w / 2, n.y + n.h / 2])[0];
  for (const { from, to } of edges) {
    const [[x1, y1], [x2, y2]] = [middle(from), middle(to)];
    assert.ok(x2 - x1 >= Math.abs(y2 - y1), `${from} → ${to} saldría en vertical`);
  }
});

test('el mapa de una ficha se abre en IdeTREE sin cuadros encimados', () => {
  const fact = (tipo, valor, estado, url = '', nota = '') => ({ tipo, valor, estado, url, nota });
  const map = JSON.parse(mindMap({ nombre: 'Vendedor', notas: 'Falta llamar', datos: [
    fact('Perfiles', 'GitHub', 'confirmado', 'https://github.com/octocat', 'misma foto'), fact('Perfiles', 'x'.repeat(200), 'sin confirmar'), fact('Correo', 'a@example.com', 'descartado')] }));
  same([map.title, map.edgeStyle, map.view], ['Vendedor', 'elbow', { x: 0, y: 0, z: 1 }]);
  const node = text => map.nodes.find(n => n.text.startsWith(text));
  assert.equal(node('GitHub').text, 'GitHub\ngithub.com/octocat\nmisma foto');
  same(['GitHub', 'xxx', 'a@'].map(text => node(text).color), ['green', 'yellow', 'gray']);
  const parents = Object.fromEntries(map.edges.map(e => [e.to, e.from]));
  assert.equal(parents[node('GitHub').id], node('Perfiles').id);
  assert.equal(parents[node('Perfiles').id], node('Vendedor').id);
  assert.equal(parents[node('Notas').id], node('Vendedor').id);
  assert.equal(map.edges.length, map.nodes.length - 1);
  assert.equal(new Set([...map.nodes, ...map.edges].map(x => x.id)).size, map.nodes.length + map.edges.length);
  for (const x of new Set(map.nodes.map(n => n.x))) {
    const column = map.nodes.filter(n => n.x === x).sort((a, b) => a.y - b.y);
    column.slice(1).forEach((n, i) => assert.ok(n.y >= column[i].y + column[i].h, `${n.text} pisa a ${column[i].text}`));
  }
});
