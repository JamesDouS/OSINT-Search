'use strict';

const TYPES = {
  usuario: { icon: '👤', name: 'Usuario', title: 'Buscar un nombre de usuario', label: 'Nombre de usuario', example: 'juan.perez99' },
  correo: { icon: '✉️', name: 'Correo', title: 'Buscar un correo electrónico', label: 'Correo electrónico', example: 'nombre@ejemplo.com',
    help: 'Sitios donde está registrado, filtraciones y publicaciones.' },
  telefono: { icon: '📞', name: 'Teléfono', title: 'Buscar un número de teléfono', label: 'Número con su código de país', example: '+52 55 1234 5678',
    help: 'País del número y dónde se ha publicado. No revela al dueño.' },
  dominio: { icon: '🌐', name: 'Dominio', title: 'Investigar un dominio', label: 'Dominio', example: 'ejemplo.com',
    help: 'Subdominios, correos, servidores, registro y versiones antiguas.' },
  ip: { icon: '🖥️', name: 'Dirección IP', title: 'Investigar una dirección IP', label: 'Dirección IP', example: '1.1.1.1',
    help: 'Administrador, red, puertos abiertos y sitios alojados.' },
  pagina: { icon: '📄', name: 'Página web', title: 'Ver versiones antiguas de una página', label: 'Dirección de la página', example: 'ejemplo.com/noticia',
    help: 'Cómo era en otros años, aunque haya cambiado o ya no exista.' },
  imagen: { icon: '🖼️', name: 'Imagen', title: 'Investigar una imagen',
    help: 'Datos ocultos del archivo y otros sitios donde aparece la foto.' },
  lugar: { icon: '📍', name: 'Lugar', title: 'Ver un lugar desde arriba', label: 'Nombre del lugar o coordenadas', example: '19.4326, -99.1332',
    help: 'Vista satelital. Con coordenadas, también imágenes de distintas fechas.' },
  vuelo: { icon: '✈️', name: 'Vuelo', title: 'Rastrear un vuelo', label: 'Número de vuelo o matrícula del avión', example: 'AM404 o XA-AMX',
    help: 'Posición actual y vuelos recientes.' },
  barco: { icon: '🚢', name: 'Barco', title: 'Rastrear un barco', label: 'Número IMO (7 cifras), MMSI (9 cifras) o nombre', example: '9811000',
    help: 'Posición actual y ficha. El IMO o el MMSI llevan directo a ella.' },
  google: { icon: '🔎', name: 'Google avanzado', title: 'Búsqueda avanzada en Google',
    help: 'La búsqueda se escribe sola con los campos rellenos.' },
  todas: { icon: '🧰', name: 'Todas las herramientas', title: 'Todas las herramientas',
    help: 'Qué hace cada una y dónde se usa.' },
  historial: { icon: '🕘', name: 'Historial', title: 'Historial de búsquedas',
    help: 'Las búsquedas se conservan con sus resultados.' },
  fichas: { icon: '🗂️', name: 'Fichas', title: 'Fichas de personas',
    help: 'Datos reunidos por persona. Entran como «sin confirmar»: una coincidencia no prueba que sea la misma.' },
  privacidad: { icon: '🛡️', name: 'Privacidad y limpieza', title: 'Privacidad y limpieza',
    help: 'Qué ven los sitios consultados y cómo borrar lo guardado.' },
};
const SECTIONS = {
  Guardado: ['historial', 'fichas'], Personas: ['usuario', 'correo', 'telefono'], 'Sitios web': ['dominio', 'ip', 'pagina'],
  'Imágenes y lugares': ['imagen', 'lugar'], Transporte: ['vuelo', 'barco'], Más: ['google', 'todas', 'privacidad'],
};
const DOUBTFUL = 'Dudosos';
const MISSING = 'Falta esta herramienta. Se recupera al volver a instalar OSINT Search.';
const SHOWN = 60;

let catalog, names;

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}

const link = (url, text) => /^https?:\/\//.test(url) ? el('a', { href: url, textContent: text }) : el('span', { textContent: text });
const short = url => url.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '');
const count = (n, one, many) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

async function request(path, options) {
  let r;
  try {
    r = await fetch(`/api/${path}`, { ...options, headers: { 'X-Panel': '1', ...options?.headers } });
  } catch (e) {
    throw e.name === 'AbortError' ? e : Error('OSINT Search no responde. Hay que cerrarlo y volver a abrirlo.');
  }
  if (!r.ok) throw Error((await r.json()).error);
  return r;
}

const get = async path => (await request(path)).json();
const api = async (path, data) => (await request(path, { method: 'POST', body: JSON.stringify(data) })).json();

async function* events(response) {
  let rest = '';
  for await (const chunk of response.body.pipeThrough(new TextDecoderStream())) {
    const lines = (rest + chunk).split('\n');
    rest = lines.pop();
    for (const line of lines) if (line) yield JSON.parse(line);
  }
}

const noTor = tool => `No acepta la red Tor. Con la IP oculta la sustituye ${tool.sin_tor}.`;

function messages() {
  const node = el('p', { className: 'message', role: 'alert' });
  const attempt = task => async event => {
    event?.preventDefault();
    node.textContent = '';
    try {
      await task(event);
    } catch (e) {
      if (e.name !== 'AbortError') node.textContent = e.message;
    }
  };
  return { node, attempt };
}

const compare = new Intl.Collator('es', { numeric: true }).compare;
const rank = (a, b) => b.por.length - a.por.length || compare(a.titulo, b.titulo);

const factsLine = data => Object.keys(data).length > 0 && el('p', { className: 'facts' }, ...Object.entries(data).map(([name, value]) =>
  el('span', {}, `${name}: `, /^https?:\/\//.test(value) ? link(value, 'abrir') : el('b', { textContent: value }))));

function itemRow(item, showWho, searched) {
  const [url, ...others] = new Map(item.urls.map(u => [short(u), u])).values();
  const origin = `Según ${item.por.map(id => names[id]).join(', ')}, al buscar «${searched}»${item.dudoso ? '. Marcado como dudoso' : ''}`;
  return el('li', {},
    el('div', { className: 'what' },
      url ? link(url, item.titulo) : el('b', { textContent: item.titulo }),
      url && short(url) !== item.titulo && !url.startsWith('https://www.google.com/search') && el('small', { textContent: short(url) }),
      ...others.map(other => link(other, `También: ${short(other)}`))),
    el('div', { className: 'who' }, ...(showWho ? item.por.map(id => el('span', { textContent: names[id] })) : []),
      personButton(() => ({ tipo: item.grupo, valor: item.titulo, url: url ?? '', detalles: item.datos, origen: origin }))),
    factsLine(item.datos));
}

function groupView(name, row) {
  const title = el('h3'), list = el('ul');
  const more = el('button', { type: 'button', onclick: () => { limit = Infinity; show(current); } });
  const root = name === DOUBTFUL
    ? el('details', { className: 'group' }, el('summary', {}, title),
      el('p', { textContent: 'También «encontraron» a un usuario inventado: dicen que sí a cualquiera.' }), list, more)
    : el('section', { className: 'group' }, title, list, more);
  let limit = SHOWN, current = [];
  function show(items) {
    current = items;
    root.hidden = !items.length;
    title.textContent = `${name} (${items.length.toLocaleString()})`;
    list.replaceChildren(...items.slice(0, limit).map(row));
    more.hidden = items.length <= limit;
    more.textContent = `Ver los ${items.length.toLocaleString()}`;
  }
  return { root, show };
}

function resultsView(kind, showWho, attempt) {
  const items = new Map(), rows = new Map(), groups = new Map();
  const summary = el('p', { className: 'summary', role: 'status' });
  const index = el('div', { className: 'index' }), body = el('div');
  const keep = keepButton(attempt), actions = el('div', { className: 'links' });
  const root = el('section', { className: 'results', hidden: true }, el('h2', { textContent: 'Resultados' }), summary, actions, index, body);
  let queued, searched;

  function row(item) {
    if (!rows.has(item.id)) rows.set(item.id, itemRow(item, showWho, searched));
    return rows.get(item.id);
  }
  function draw() {
    clearTimeout(queued);
    queued = null;
    const lists = Map.groupBy(items.values(), i => i.dudoso ? DOUBTFUL : i.grupo);
    for (const name of lists.keys()) {
      if (groups.has(name)) continue;
      groups.set(name, groupView(name, row));
      body.append(groups.get(name).root);
      if (groups.has(DOUBTFUL)) body.append(groups.get(DOUBTFUL).root);
    }
    for (const [name, group] of groups) group.show((lists.get(name) ?? []).sort(rank));
    index.hidden = lists.size < 3;
    index.replaceChildren(...[...lists].map(([name, list]) => el('button', { type: 'button',
      textContent: `${name} ${list.length.toLocaleString()}`, onclick: () => groups.get(name).root.scrollIntoView({ behavior: 'smooth' }) })));
  }
  return {
    root,
    start({ id, valor, guardada }) {
      searched = valor;
      keep.set(id, Boolean(guardada));
      actions.replaceChildren(...[keep.root, TYPES[kind] && personButton(() => ({ tipo: TYPES[kind].name, valor, url: '', detalles: {}, origen: 'Dato buscado' }),
        `＋ Añadir «${valor}» a una ficha`)].filter(Boolean));
      items.clear();
      rows.clear();
      groups.clear();
      body.replaceChildren();
      index.replaceChildren();
      root.hidden = false;
      summary.textContent = 'Buscando…';
    },
    add(item) {
      items.set(item.id, item);
      rows.delete(item.id);
      queued ??= setTimeout(draw, 300);
    },
    finish(stopped, failed, date) {
      draw();
      const list = [...items.values()], sure = list.filter(i => !i.dudoso).length, both = list.filter(i => i.por.length > 1).length;
      summary.textContent = [
        date && `Del ${when(date)}.`,
        stopped && 'Búsqueda detenida.',
        sure ? `${count(sure, 'resultado', 'resultados')}${both ? `, ${both.toLocaleString()} con 2 o más herramientas de acuerdo` : ''}. Son pistas sin confirmar.`
          : !stopped && 'Sin resultados. No prueba que no exista: muchos sitios bloquean estas consultas.',
        failed && `${count(failed, 'herramienta falló', 'herramientas fallaron')}; el motivo está en su recuadro.`,
      ].filter(Boolean).join(' ');
    },
  };
}

function toolRow(tool) {
  const box = el('input', { type: 'checkbox', checked: tool.instalada, disabled: !tool.instalada });
  const status = el('span', { className: 'status' }), problem = el('p', { className: 'problem' }), log = el('pre');
  const missed = el('p', { className: 'missed' });
  const details = el('details', {}, el('summary', { textContent: 'Ver registro' }), log);
  const root = el('li', {}, el('label', {}, box, el('b', { textContent: tool.nombre }), el('small', { textContent: tool.hace })), status,
    tool.sin_tor && el('p', { className: 'missed only-tor', textContent: noTor(tool) }), missed, problem, details);
  let hits, since, clock;
  if (tool.sin_tor) onMode.push(hidden => { box.checked = !(box.disabled = hidden || !tool.instalada); });

  function set(state, text = '', error = '', output = '') {
    clearInterval(clock);
    root.dataset.state = state;
    status.textContent = text;
    problem.textContent = error;
    missed.textContent = '';
    log.textContent = output;
    details.hidden = !output;
  }
  set('', '', tool.instalada ? '' : MISSING);
  return {
    id: tool.id, missing: tool.instalada ? '' : MISSING, root, box, set,
    get state() { return root.dataset.state; },
    start() {
      set('running', 'Buscando…');
      hits = new Set();
      since = Date.now();
      clock = setInterval(() => { status.textContent = `${hits.size ? `${hits.size.toLocaleString()} · ` : ''}${Math.round((Date.now() - since) / 1000)} s`; }, 1000);
    },
    hit(id) { hits.add(id); },
    end({ total, segundos, error, registro, sin_respuesta }) {
      if (error === 'Detenida.') return set('stopped', 'Detenida', '', registro);
      set(error ? 'error' : 'done', `${count(total, 'resultado', 'resultados')} · ${segundos} s`, error ?? '', registro);
      if (sin_respuesta) missed.textContent = `${count(sin_respuesta, 'sitio no contestó', 'sitios no contestaron')}: ahí no se sabe.`;
    },
  };
}

function enginesView(kind, attempt) {
  const tools = catalog.filter(t => t.motores.includes(kind)).map(toolRow);
  const byId = Object.fromEntries(tools.map(t => [t.id, t]));
  const results = resultsView(kind, tools.length > 1, attempt);
  const go = el('button', { className: 'primary', textContent: 'Buscar' });
  const stop = el('button', { type: 'button', textContent: 'Detener', disabled: true, onclick: () => running.abort() });
  let running;

  const failed = () => tools.filter(t => t.state === 'error').length;

  function restore(saved) {
    if (running) throw Error('En esa página hay una búsqueda en curso. Hay que esperar a que termine o detenerla.');
    if (saved.total === null) return;
    tools.forEach(t => t.set(''));
    results.start(saved);
    saved.hallazgos.forEach(results.add);
    saved.herramientas.forEach(end => byId[end.herramienta]?.end(end));
    results.finish(!saved.completa, failed(), saved.fecha);
  }

  async function search(path, body, busy, headers) {
    const used = tools.filter(t => t.box.checked);
    if (!used.length) throw Error('Falta marcar al menos una herramienta.');
    running = new AbortController();
    go.disabled = true;
    let started = false;
    try {
      const response = await request(path, { method: 'POST', body: body(used.map(t => t.id)), signal: running.signal, headers });
      started = true;
      stop.disabled = false;
      busy(true);
      tools.forEach(t => t.set('', '', t.missing));
      used.forEach(t => t.start());
      for await (const event of events(response)) {
        if (event.tipo === 'inicio') results.start(event);
        else if (event.tipo === 'fin') byId[event.herramienta].end(event);
        else {
          event.por.forEach(id => byId[id].hit(event.id));
          results.add(event);
        }
      }
    } finally {
      running = null;
      go.disabled = false;
      stop.disabled = true;
      if (started) {
        used.filter(t => t.state === 'running').forEach(t => t.set('stopped', 'Detenida'));
        results.finish(used.some(t => t.state === 'stopped'), failed());
        busy(false);
      }
    }
  }
  return { tools, buttons: tools.length ? [go, stop] : [], results: results.root, search, restore,
    list: tools.length > 0 && el('section', {}, el('h2', { textContent: tools.length > 1 ? 'Se consultan a la vez, aquí mismo' : 'Se ejecuta aquí mismo' }),
      el('ul', { className: 'tools' }, ...tools.map(t => t.root))) };
}

function webView(kind, value, attempt, copy = text => navigator.clipboard.writeText(text)) {
  const tools = catalog.filter(t => t.enlaces[kind]);
  const all = tools.flatMap(t => t.enlaces[kind].map(l => l.id));
  const open = ids => attempt(async () => {
    const { valor, enlaces } = await api('enlaces', { tipo: kind, valor: value() });
    const chosen = enlaces.filter(l => ids.includes(l.id));
    if (!chosen.length) throw Error('Ese sitio necesita coordenadas, por ejemplo 19.4326, -99.1332.');
    if (chosen.some(l => l.copiar)) await copy(valor);
    await api('abrir', { urls: chosen.map(l => l.url) });
  });
  function button(tool, { id, texto }) {
    const node = el('button', { type: 'button', textContent: `${texto} ↗`, onclick: open([id]) });
    if (tool.sin_tor) onMode.push(hidden => { node.disabled = hidden; });
    return node;
  }
  return { first: () => open(all.slice(0, 1))(),
    list: tools.length > 0 && el('section', {},
      el('h2', {}, el('span', { className: 'only-direct', textContent: 'Se abren en el navegador' }), el('span', { className: 'only-tor', textContent: 'Se abren en una ventana privada, por Tor' }), all.length > 1 && el('button', { type: 'button', textContent: 'Abrir todos', onclick: open(all) })),
      el('ul', { className: 'tools' }, ...tools.map(t => el('li', {},
        el('div', {}, el('b', { textContent: t.nombre }), el('small', { textContent: t.hace }), t.sin_tor && el('small', { className: 'only-tor', textContent: noTor(t) })),
        el('div', { className: 'links' }, ...t.enlaces[kind].map(l => button(t, l))))))) };
}

function page(kind, ...children) {
  const { title, help } = TYPES[kind];
  return el('article', { hidden: true }, el('h1', { textContent: title }), help && el('p', { className: 'help', textContent: help }), ...children);
}

const busyMark = kind => on => $nav[kind].classList.toggle('busy', on);
const $nav = {}, pages = {};

function dataPage(kind) {
  const { label, example } = TYPES[kind];
  const { node: message, attempt } = messages();
  const input = el('input', { id: `dato-${kind}`, placeholder: `Ejemplo: ${example}`, autocomplete: 'off', spellcheck: false });
  const engines = enginesView(kind, attempt);
  const web = webView(kind, () => input.value, attempt);
  const search = () => engines.search('buscar', tools => JSON.stringify({ tipo: kind, valor: input.value, herramientas: tools }), busyMark(kind));
  return Object.assign(page(kind,
    el('form', { onsubmit: attempt(engines.tools.length ? search : web.first) },
      el('label', { htmlFor: input.id, textContent: label }), el('div', { className: 'bar' }, input, ...engines.buttons)),
    message, el('div', { className: 'columns' }, engines.list, web.list), engines.results), { restore(saved) {
    engines.restore(saved);
    input.value = saved.valor;
  } });
}

function imagePage() {
  const { node: message, attempt } = messages();
  let file;
  const preview = el('img', { alt: '', hidden: true }), name = el('b', { textContent: 'Elegir un archivo, arrastrarlo aquí o pegarlo con Ctrl+V' });
  const picker = el('input', { type: 'file', onchange: () => picker.files[0] && read(picker.files[0]) });
  const drop = el('label', { className: 'drop' }, picker, preview,
    el('span', {}, name, el('small', { textContent: 'No sale de la computadora. También sirven PDF, Word y videos.' })));
  const engines = enginesView('archivo', attempt);
  const read = chosen => attempt(async () => {
    file = chosen;
    name.textContent = file.name;
    URL.revokeObjectURL(preview.src);
    preview.hidden = !file.type.startsWith('image/');
    preview.src = preview.hidden ? '' : URL.createObjectURL(file);
    await engines.search('imagen', () => file, busyMark('imagen'), { 'X-Nombre': encodeURIComponent(file.name) });
  })();

  async function copyImage() {
    const bitmap = await createImageBitmap(file).catch(() => { throw Error('Ese archivo no se puede copiar como imagen. Hay que subirlo directamente en el sitio.'); });
    const canvas = el('canvas', { width: bitmap.width, height: bitmap.height });
    canvas.getContext('2d').drawImage(bitmap, 0, 0);
    const png = await new Promise(done => canvas.toBlob(done));
    await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]);
  }
  const fileWeb = webView('archivo', () => {
    if (!file) throw Error('Falta elegir una imagen.');
    return file.name;
  }, attempt, copyImage);
  const url = el('input', { id: 'dato-imagen', placeholder: 'Ejemplo: https://ejemplo.com/foto.jpg', autocomplete: 'off', spellcheck: false });
  const urlWeb = webView('imagen', () => url.value, attempt);

  drop.ondragover = e => e.preventDefault();
  drop.ondrop = e => {
    e.preventDefault();
    if (e.dataTransfer.files[0]) read(e.dataTransfer.files[0]);
  };
  document.addEventListener('paste', e => {
    if (location.hash === '#imagen' && e.clipboardData.files[0]) read(e.clipboardData.files[0]);
  });
  return Object.assign(page('imagen', drop, message,
    el('div', { className: 'columns' }, engines.list,
      el('div', {}, fileWeb.list, el('p', { className: 'hint', textContent: 'La imagen queda copiada y se pega con Ctrl+V; en Google, después de tocar el icono de la cámara. Si un sitio no la acepta así, se sube el archivo.' }))),
    engines.results,
    el('form', { onsubmit: attempt(urlWeb.first) }, el('label', { htmlFor: url.id, textContent: 'Dirección de una foto ya publicada en internet' }),
      el('div', { className: 'bar' }, url)), urlWeb.list), { restore(saved) {
    if (saved.tipo === 'imagen') url.value = saved.valor;
    else engines.restore(saved);
  } });
}

function googlePage() {
  const { node: message, attempt } = messages();
  const quoted = v => `"${v.replaceAll('"', '')}"`;
  const fields = [
    ['Palabras', 'informe anual', v => v],
    ['Frase exacta', 'Juan Pérez López', quoted],
    ['Solo en este sitio', 'unam.mx', v => `site:${v}`],
    ['En el título', 'currículum', v => `intitle:${quoted(v)}`],
    ['En la dirección', 'admin', v => `inurl:${quoted(v)}`],
    ['Sin estas palabras', 'empleo vacante', v => v.split(/\s+/).map(word => `-${word}`).join(' ')],
  ].map(([label, example, write]) => ({ label, write, input: el('input', { placeholder: `Ejemplo: ${example}`, autocomplete: 'off', oninput: update }) }));
  const type = el('select', { onchange: update }, el('option', { value: '', textContent: 'Cualquiera' }),
    ...Object.entries({ pdf: 'PDF', docx: 'Word', xlsx: 'Excel', pptx: 'PowerPoint', csv: 'CSV', txt: 'Texto' }).map(([value, textContent]) => el('option', { value, textContent })));
  const query = el('output');
  const web = webView('google', () => query.value, attempt);

  function update() {
    query.value = [...fields.map(f => f.input.value.trim() && f.write(f.input.value.trim())), type.value && `filetype:${type.value}`].filter(Boolean).join(' ');
  }
  return Object.assign(page('google', el('form', { className: 'fields', onsubmit: attempt(web.first) },
    ...fields.map(f => el('label', {}, f.label, f.input)), el('label', {}, 'Tipo de archivo', type),
    el('p', {}, 'Se buscará: ', query), el('button', { className: 'primary', textContent: 'Buscar en Google ↗' })), message),
  { restore(saved) { query.value = saved.valor; } });
}

function toolsPage() {
  const { node: message, attempt } = messages();
  const kinds = t => [...new Set([...t.motores, ...Object.keys(t.enlaces)].map(k => k === 'archivo' ? 'imagen' : k))];
  const card = t => el('li', {},
    el('div', {}, el('b', { textContent: t.nombre }), el('small', { textContent: t.hace }),
      kinds(t).length > 0 && el('small', { className: 'uses' }, 'Se usa en: ', ...kinds(t).map(k => el('a', { href: `#${k}`, textContent: TYPES[k].name })))),
    el('div', { className: 'links' },
      t.lanzar && el('button', { type: 'button', textContent: t.lanzar, disabled: !t.instalada, onclick: e => {
        e.target.disabled = true;
        attempt(() => api('lanzar', { id: t.id }))().finally(() => { e.target.disabled = false; });
      } }),
      el('button', { type: 'button', textContent: 'Sitio oficial ↗', onclick: attempt(() => api('abrir', { urls: [t.sitio] })) })),
    !t.instalada && el('p', { className: 'problem', textContent: MISSING }));
  return page('todas', message, ...[...Map.groupBy(catalog, t => t.categoria)].map(([name, tools]) =>
    el('section', {}, el('h2', { textContent: name }), el('ul', { className: 'tools' }, ...tools.map(card)))));
}

async function main() {
  const { bloqueado, archivo } = await get('estado');
  if (bloqueado) await askPassword(archivo);
  catalog = await get('catalogo');
  names = Object.fromEntries(catalog.map(t => [t.id, t.nombre]));
  const special = { imagen: imagePage, google: googlePage, todas: toolsPage, historial: historyPage, fichas: peoplePage, privacidad: privacyPage };
  document.querySelector('nav strong').after(shield());
  for (const [section, kinds] of Object.entries(SECTIONS)) {
    document.querySelector('nav').append(el('h2', { textContent: section }), ...kinds.map(kind =>
      $nav[kind] = el('a', { href: `#${kind}` }, el('span', { textContent: TYPES[kind].icon, ariaHidden: 'true' }), TYPES[kind].name)));
    for (const kind of kinds) pages[kind] = (special[kind] ?? dataPage)(kind);
  }
  document.querySelector('main').append(...Object.values(pages));

  function show() {
    const current = pages[location.hash.slice(1)] ? location.hash.slice(1) : 'usuario';
    for (const kind in pages) {
      pages[kind].hidden = kind !== current;
      $nav[kind].ariaCurrent = kind === current ? 'page' : null;
    }
    document.querySelector('main').scrollTop = 0;
    pages[current].refresh?.();
    pages[current].querySelector('input:not([type=checkbox], [type=file], [type=password])')?.focus();
  }
  addEventListener('hashchange', show);
  show();
}

for (const type of ['click', 'auxclick']) {
  document.addEventListener(type, e => {
    const a = e.target.closest('a[href^="http"]');
    if (!a) return;
    e.preventDefault();
    if (e.button < 2) api('abrir', { urls: [a.href] }).catch(error => alert(error.message));
  });
}
for (const type of ['dragover', 'drop']) addEventListener(type, e => e.preventDefault());

main();
