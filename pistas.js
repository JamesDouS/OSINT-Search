'use strict';

const plain = text => String(text).normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();

const isIdentity = text => /^(0?\d[\s-]\d{1,4}[\s-]\d{1,4}|0?\d{9})$/.test(text.trim());

function usernames(name) {
  if (isIdentity(name)) return [];
  const words = plain(name).split(/\s+/).map(word => word.replace(/[^a-z0-9]/g, '')).filter(Boolean);
  if (words.length < 2) return [];
  const first = words[0], last = words[words.length > 3 ? 2 : 1];
  return [first + last, `${first}.${last}`, `${first}_${last}`, first[0] + last, first + last[0], last + first];
}

const userOf = home => decodeURIComponent(home.match(/^https?:\/\/[^/]+\/(?!channel\/)(?:[^?]*\/)?@?([^/?]+)$/)?.[1] ?? '').replace('.bsky.social', '');

const EXTRA_NAMES = { US: ['USA', 'EE. UU.', 'EEUU'], GB: ['UK', 'England', 'Inglaterra', 'Scotland', 'Escocia'], HK: ['Hong Kong'] };
const COUNTRIES = Object.fromEntries((
  'AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR '
  + 'CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU '
  + 'ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ '
  + 'MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI '
  + 'SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW'
).split(' ').map(code => [code, [...new Set([...['es', 'en'].map(language => new Intl.DisplayNames(language, { type: 'region' }).of(code)), ...EXTRA_NAMES[code] ?? []])]]));
const PLACE_FACTS = ['País', 'Ubicación', 'Lugar', 'Zona', 'Ciudad', 'Provincia o estado'];
const ALSO_TOWNS = ['BL', 'GD', 'GE', 'GP', 'MF', 'MS', 'SH', 'SX'];

const whole = words => new RegExp(`(?<![\\p{L}\\p{N}])(?:${words.map(word => plain(word).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})(?![\\p{L}\\p{N}])`, 'gu');
const BY_NAME = Object.fromEntries(Object.entries(COUNTRIES).flatMap(([code, names]) => names.map(name => [plain(name), code])));
const ANY_COUNTRY = whole(Object.keys(BY_NAME).sort((a, b) => b.length - a.length));
const mentioned = text => (plain(text).match(ANY_COUNTRY) ?? []).map(name => BY_NAME[name]);

function whereabouts(text) {
  const [name, ...rest] = text.split(', ');
  const code = Object.keys(COUNTRIES).find(other => COUNTRIES[other][0] === rest.at(-1)) ?? '';
  if (code) rest.pop();
  return { name, place: rest.join(', '), code };
}

function nearness({ titulo, datos, paises = [] }, code, place) {
  const texts = [titulo, ...Object.values(datos)];
  if (place && texts.some(text => plain(text).match(whole([place])))) return 1;
  if (!code) return 0;
  const short = String(datos.País ?? '').trim().toUpperCase();
  const known = [...paises, ...COUNTRIES[short] ? [short] : [], ...PLACE_FACTS.flatMap(label => mentioned(datos[label] ?? '')).filter(other => !ALSO_TOWNS.includes(other))];
  if (known.includes(code) || texts.some(text => mentioned(text).includes(code))) return 1;
  return known.length ? -1 : 0;
}

const LEADS = {
  nombre: { from: ['Nombre', 'Posibles nombres', 'Padrón electoral de Costa Rica'], like: /\p{L}\s+\p{L}/u },
  usuario: { from: ['Usuario'], like: /^@?[\p{L}\p{N}_][\p{L}\p{N}_.-]{0,59}$/u },
  perfil: { from: ['Perfiles', 'Personas con ese nombre', 'Enlaces del perfil', 'Enlace de perfil', 'Cuentas registradas'], like: /^https?:\/\/(?!www\.wikidata|offshoreleaks)[^\s/]+\/[^\s/]/ },
  correo: { from: ['Correo', 'Correo de trabajo', 'Correos', 'Correos posibles'], like: /^[^\s@]+@[^\s@]+\.[^\s@]+$/ },
  telefono: { from: ['Teléfono'], like: /^(\+|00)[\d\s().-]{7,}$/ },
  dominio: { from: ['Dominio', 'Subdominios', 'Otros sitios en el mismo servidor'], like: /^([a-z0-9-]+\.)+[a-z][a-z0-9-]+$/i },
  ip: { from: ['IP', 'IPs', 'Dirección IP'], like: /^[\d.]+$|^[\da-f]*:[\da-f:.]+$/i },
  pagina: { from: ['Página web', 'Páginas de interés'], like: /^https?:\/\/\S+$/ },
};

function nextSearch(label, value, url) {
  let kind = Object.keys(LEADS).find(name => LEADS[name].from.includes(label));
  if (kind === 'perfil') value = url || value;
  if (label.startsWith('Usuario en ')) kind = 'usuario';
  if (label === 'Contactos (WHOIS)') kind = value.includes('@') ? 'correo' : 'nombre';
  if (label === 'Cuentas que enlazó esa persona') {
    kind = 'usuario';
    value = value.match(/https?:\/\/[^/\s]+\/(?:\S*\/)?([^/\s?#]+)\/?$/)?.[1] ?? '';
  }
  return kind && LEADS[kind].like.test(value) ? [kind, value] : undefined;
}

const isNew = (item, before) => Boolean(before) && !item.dudoso && !before.ids.includes(item.id)
  && item.por.some(id => before.herramientas.includes(id));

const PAGES = 'Páginas que lo mencionan';
const SHARED_BOXES = ['info', 'contacto', 'contact', 'admin', 'ventas', 'sales', 'hola', 'hello', 'support', 'soporte', 'office', 'mail', 'email'];
const bare = text => plain(text).replace(/[^\p{L}\p{N}]/gu, '');

function clues({ titulo, urls, datos }, name, accounts) {
  const found = new Map(), { Usuario = '', ...rest } = datos;
  const texts = [titulo, ...Object.values(rest)].map(String), names = [name, datos.Nombre || titulo];
  const obvious = new Set(names.flatMap(text => [...usernames(text), text, ...text.split(/\s+/)]).map(bare));
  const town = PLACE_FACTS.map(label => plain(datos[label] ?? '').trim()).find(text => text && !BY_NAME[text]);
  const mails = texts.flatMap(text => text.toLowerCase().match(/[\w.+-]+@(?:[\w-]+\.)+[a-z]{2,}/g) ?? []);
  const others = Object.entries(rest).filter(([label]) => label.startsWith('Usuario en ')).map(([, value]) => String(value));
  for (const mail of mails) if (!SHARED_BOXES.includes(mail.split('@')[0])) found.set(`correo ${mail}`, `mismo correo «${mail}»`);
  for (const raw of [Usuario, ...others, ...mails.map(mail => mail.split('@')[0])]) {
    const user = raw.toLowerCase().replace(/^@/, '').split('@')[0].replace('.bsky.social', '');
    if (bare(user).length < 4 || SHARED_BOXES.includes(user)) continue;
    if (!obvious.has(bare(user))) found.set(`usuario ${user}`, `mismo usuario «${user}»`);
    else if (town) found.set(`usuario ${user} ${town}`, `mismo usuario «${user}» y mismo lugar «${town}»`);
  }
  for (const url of [...urls.filter(url => !titulo.includes('@') || accounts.has(short(url))), ...texts.flatMap(text => text.match(/https?:\/\/[^\s"'<>()]+/g) ?? [])]) {
    const address = short(url).toLowerCase();
    if (address.includes('/')) found.set(`enlace ${address}`, `mismo enlace «${address}»`);
  }
  return found;
}

function samePerson(items, name) {
  const first = new Map(), groups = new Map(), usable = items.filter(item => !item.dudoso && item.grupo !== PAGES);
  const accounts = new Set(usable.filter(item => !item.titulo.includes('@')).flatMap(item => item.urls.map(short)));
  for (const item of usable) {
    const own = { items: [item], reasons: new Set() };
    groups.set(item, own);
    for (const [clue, reason] of clues(item, name, accounts)) {
      if (!first.has(clue)) {
        first.set(clue, item);
        continue;
      }
      const group = groups.get(first.get(clue)), mine = groups.get(item);
      group.reasons.add(reason);
      if (group === mine) continue;
      group.items.push(...mine.items);
      mine.reasons.forEach(other => group.reasons.add(other));
      mine.items.forEach(moved => groups.set(moved, group));
    }
  }
  return [...new Set(groups.values())].filter(group => group.items.length > 1)
    .map(({ items: together, reasons }) => ({ items: together, reasons: [...reasons] })).sort((a, b) => b.items.length - a.items.length);
}

function proposals({ nombre, datos }, found) {
  const known = new Set(datos.flatMap(({ valor, url }) => [valor, short(valor), url && short(url)]).filter(Boolean).map(plain));
  const seen = item => item.urls.some(url => known.has(plain(short(url)))) || (!item.urls.length || item.titulo.includes('@')) && known.has(plain(item.titulo));
  const sure = datos.filter(fact => fact.estado === 'confirmado').map(({ tipo, valor, url, detalles }) => ({ titulo: valor, urls: url ? [url] : [], propio: true,
    datos: { ...detalles, Usuario: tipo === 'Usuario' ? valor : detalles.Usuario || userOf(url || valor) } }));
  const tied = new Set(samePerson([...sure, ...found], nombre).filter(group => group.items.some(item => item.propio)).flatMap(group => group.items));
  return found.filter(item => !item.dudoso && item.grupo !== PAGES && !seen(item) && (item.exacto || tied.has(item)));
}

function sheet(rows) {
  const cell = value => `"${String(value).replace(/\s+/g, ' ').trim().replace(/^[=+@-]/, "'$&").replaceAll('"', '""')}"`;
  const text = `\ufeff${rows.map(row => row.map(cell).join('\t')).join('\r\n')}`;
  return new Uint16Array(text.length).map((_, i) => text.charCodeAt(i));
}

function mindMap({ nombre, notas, datos }) {
  const columns = [[], [], []], colors = { confirmado: 'green', 'sin confirmar': 'yellow', descartado: 'gray' };
  const middle = node => node.y + node.h / 2;
  let free = 0, x = 0;
  function add(text, color, column, from) {
    const lines = text.split('\n').reduce((sum, line) => sum + Math.ceil(line.length / 26 || 1), 0);
    const node = { id: `n${columns.flat().length}`, x, y: free, w: 300, h: 24 + 24 * lines, shape: 'rounded', color, text, size: 16, bold: column < 2 };
    columns[column].push({ node, from });
    return node;
  }
  const root = add(nombre, 'dark', 0);
  for (const [type, facts] of Map.groupBy(datos, fact => fact.tipo)) {
    const top = free, group = add(type, 'blue', 1, root);
    for (const { valor, url, nota, estado } of facts) {
      const text = [valor, url && short(url) !== valor && short(url), nota].filter(Boolean).join('\n');
      free += add(text, colors[estado], 2, group).h + 16;
    }
    free = Math.max(free, top + group.h + 16);
    group.y = (top + free - 16 - group.h) / 2;
  }
  if (notas) free += add(`Notas: ${notas}`, 'purple', 1, root).h + 16;
  root.y = (free - 16 - root.h) / 2;
  for (const column of columns.slice(1)) {
    x += Math.max(400, ...column.map(({ node, from }) => Math.abs(middle(node) - middle(from))));
    for (const { node } of column) node.x = x;
  }
  const boxes = columns.flat();
  return JSON.stringify({ title: nombre, edgeStyle: 'elbow', view: { x: 0, y: 0, z: 1 }, nodes: boxes.map(box => box.node),
    edges: boxes.filter(box => box.from).map(({ node, from }, i) => ({ id: `e${i}`, from: from.id, to: node.id, style: 'elbow', arrow: true })) });
}
