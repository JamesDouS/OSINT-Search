'use strict';

const TYPES = {
  nombre: { icon: '🪪', name: 'Nombre', title: 'Buscar a una persona por su nombre', label: 'Nombre y apellido, o cédula de Costa Rica', example: 'Juan Pérez',
    help: 'Cuentas, correos y registros públicos con ese nombre. El segundo apellido, el país y el lugar distinguen a quienes se llaman igual. La cédula solo se busca en el padrón, sin salir de la computadora.' },
  usuario: { icon: '👤', name: 'Usuario', title: 'Buscar un nombre de usuario', label: 'Nombre de usuario', example: 'juan.perez99' },
  perfil: { icon: '🔗', name: 'Enlace de perfil', title: 'Buscar por el enlace de un perfil', label: 'Enlace del perfil', example: 'instagram.com/juan.perez99',
    help: 'Datos, correos y otras cuentas que ese perfil tiene a la vista.' },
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
  google: { icon: '🔎', name: 'Búsqueda avanzada', title: 'Búsqueda avanzada en la web',
    help: 'La búsqueda se escribe sola con los campos rellenos. Con la IP oculta se abre en DuckDuckGo; sin ocultarla, en Google.' },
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
  Guardado: ['historial', 'fichas'], Personas: ['nombre', 'usuario', 'perfil', 'correo', 'telefono'], 'Sitios web': ['dominio', 'ip', 'pagina'],
  'Imágenes y lugares': ['imagen', 'lugar'], Transporte: ['vuelo', 'barco'], Más: ['google', 'todas', 'privacidad'],
};
const FOLDED = {
  'De otros países': 'Su sitio o sus datos apuntan a otro país.',
  Dudosos: 'También «encontraron» a un usuario inventado: dicen que sí a cualquiera.',
};
const [ELSEWHERE, DOUBTFUL] = Object.keys(FOLDED);
const LOCATED = ['nombre', 'usuario'];
const missing = tool => tool.instalada ? '' : tool.archivo ? 'Falta el archivo: se descarga del TSE y se elige aquí, sin descomprimir.' : 'Falta esta herramienta. Se recupera al volver a instalar OSINT Search.';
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

const noTor = tool => `No acepta la red Tor. Con la IP oculta se esconde y la sustituye ${tool.sin_tor}.`;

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
const rank = (a, b) => b.nuevo - a.nuevo || b.cerca - a.cerca || b.exacto - a.exacto || b.por.length - a.por.length || compare(a.titulo, b.titulo);

const onCountry = [];
const country = el('select', { onchange: () => {
  pickCountry(country.value);
  api('pais', area()).catch(error => alert(error.message));
} }, el('option', { value: '', textContent: 'Todos los países' }),
...Object.entries(COUNTRIES).sort(([, [a]], [, [b]]) => compare(a, b)).map(([value, [textContent]]) => el('option', { value, textContent })));
const countryLabel = el('label', {}, 'País', country);
const place = el('input', { placeholder: 'Ejemplo: Heredia', autocomplete: 'off', spellcheck: false });
const area = () => ({ pais: country.value, nombres: COUNTRIES[country.value] ?? [], lugar: place.value });
const usable = tool => (!tool.pais || !country.value || tool.pais === country.value) && !(mode.oculta && tool.sin_tor);

function whenUsable(root, tools) {
  const react = () => { root.hidden = !tools.some(usable); };
  onCountry.push(react);
  onMode.push(react);
  return root;
}

function pickCountry(code) {
  country.value = code;
  onCountry.forEach(react => react());
}

function follow(label, value, { url, className = 'add', textContent } = {}) {
  const [kind, wanted] = nextSearch(label, value, url) ?? [];
  return kind && el('button', { type: 'button', className, textContent: textContent ?? (kind === 'perfil' ? 'Leer el perfil' : 'Buscar'),
    title: `Buscar «${wanted}» en ${TYPES[kind].name}`, onclick: () => pages[kind].search(wanted) });
}

const factsLine = data => Object.keys(data).length > 0 && el('p', { className: 'facts' }, ...Object.entries(data).map(([name, value]) =>
  el('span', {}, `${name}: `, /^https?:\/\//.test(value) ? link(value, 'abrir') : follow(name, value, { className: 'plain', textContent: value }) ?? el('b', { textContent: value }))));

function download(name, data) {
  el('a', { href: URL.createObjectURL(new Blob([data])), download: name }).click();
}

function printed(root, title) {
  const before = document.title;
  document.title = title;
  root.classList.add('printed');
  addEventListener('afterprint', () => {
    root.classList.remove('printed');
    document.title = before;
  }, { once: true });
  print();
}

const asFact = (item, searched) => ({ tipo: item.grupo, valor: item.titulo, url: item.urls[0] ?? '', detalles: item.datos,
  origen: `Según ${item.por.map(id => names[id]).join(', ')}, al buscar «${searched}»${item.dudoso ? '. Marcado como dudoso' : ''}` });

function sameRow({ items, reasons }, searched) {
  return el('li', {},
    el('div', { className: 'what' }, ...items.map(({ titulo, urls: [url] }) => url ? link(url, `${titulo} (${short(url).split('/')[0]})`) : el('b', { textContent: titulo }))),
    el('div', { className: 'who' }, personButton(() => items.map(item => asFact(item, searched)), '＋ Todo a una ficha')),
    el('p', { className: 'facts', textContent: `Por qué: ${reasons.join('; ')}.` }));
}

function itemRow(item, showWho, searched) {
  const [url, ...others] = new Map(item.urls.map(u => [short(u), u])).values();
  return el('li', {},
    el('div', { className: 'what' },
      url ? link(url, item.titulo) : el('b', { textContent: item.titulo }),
      url && short(url) !== item.titulo && !url.startsWith('https://www.google.com/search') && el('small', { textContent: short(url) }),
      ...others.map(other => link(other, `También: ${short(other)}`)), item.nuevo && el('span', { className: 'new', textContent: 'Nuevo' }),
      item.cerca > 0 && el('span', { className: 'near', textContent: COUNTRIES[country.value]?.[0] ?? 'Mismo lugar' })),
    el('div', { className: 'who' }, ...(showWho ? item.por.map(id => el('span', { textContent: names[id] })) : []), follow(item.grupo, item.titulo, { url }),
      personButton(() => asFact(item, searched))),
    factsLine(item.datos));
}

function groupView(name, row) {
  const title = el('h3'), list = el('ul');
  const more = el('button', { type: 'button', onclick: all });
  const root = FOLDED[name]
    ? el('details', { className: 'group' }, el('summary', {}, title), el('p', { textContent: FOLDED[name] }), list, more)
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
  function all() {
    limit = Infinity;
    show(current);
  }
  return { root, show, all };
}

function resultsView(kind, showWho, attempt) {
  const items = new Map(), rows = new Map(), groups = new Map();
  const title = el('h2'), summary = el('p', { className: 'summary', role: 'status' });
  const filter = el('input', { type: 'search', placeholder: 'Filtrar resultados', ariaLabel: 'Filtrar resultados', autocomplete: 'off', oninput: draw });
  const matches = el('p', { className: 'hint', role: 'status' }), index = el('div', { className: 'index' }), body = el('div');
  const same = groupView('Posiblemente la misma persona', group => sameRow(group, searched));
  same.root.querySelector('h3').after(el('p', { textContent: 'Comparten algo poco común. Es una pista, no una prueba.' }));
  const keep = keepButton(attempt), actions = el('div', { className: 'links' });
  const root = el('section', { className: 'results', hidden: true }, title, summary, actions, filter, matches, index, same.root, body);
  let queued, searched, before, person;

  const located = item => ({ ...item, cerca: LOCATED.includes(kind) ? nearness(item, country.value, person.place) : 0 });
  onCountry.push(() => {
    rows.clear();
    items.forEach((item, id) => items.set(id, located(item)));
    draw();
  });
  function row(item) {
    if (!rows.has(item.id)) rows.set(item.id, itemRow(item, showWho, searched));
    return rows.get(item.id);
  }
  function draw() {
    clearTimeout(queued);
    queued = null;
    const wanted = plain(filter.value.trim());
    const found = [...items.values()].filter(i => plain([i.titulo, i.grupo, ...i.urls, ...Object.values(i.datos), ...i.por.map(id => names[id])].join(' ')).includes(wanted));
    filter.hidden = items.size <= 10;
    matches.textContent = wanted && `Filtro «${filter.value.trim()}»: ${found.length.toLocaleString()} de ${count(items.size, 'resultado', 'resultados')}.`;
    const lists = Map.groupBy(found, i => i.dudoso ? DOUBTFUL : i.cerca < 0 ? ELSEWHERE : i.grupo);
    for (const name of lists.keys()) {
      if (groups.has(name)) continue;
      groups.set(name, groupView(name, row));
      body.append(groups.get(name).root);
      body.append(...Object.keys(FOLDED).filter(last => groups.has(last)).map(last => groups.get(last).root));
    }
    for (const [name, group] of groups) group.show((lists.get(name) ?? []).sort(rank));
    same.show(kind === 'nombre' ? samePerson(found, person?.name ?? '') : []);
    index.hidden = lists.size < 3;
    index.replaceChildren(...[...lists].map(([name, list]) => el('button', { type: 'button',
      textContent: `${name} ${list.length.toLocaleString()}`, onclick: () => groups.get(name).root.scrollIntoView({ behavior: 'smooth' }) })));
  }
  const table = () => sheet([['Grupo', 'Resultado', 'Enlaces', 'Datos', 'Según', 'Estado'],
    ...[...items.values()].sort((a, b) => compare(a.grupo, b.grupo) || rank(a, b)).map(i => [i.grupo, i.titulo, i.urls.join(' '),
      Object.entries(i.datos).map(fact => fact.join(': ')).join('; '), i.por.map(id => names[id]).join(', '), i.dudoso ? 'Dudoso' : i.cerca < 0 ? 'De otro país' : i.nuevo ? 'Nuevo' : ''])]);
  return {
    root,
    start({ id, valor, guardada, antes }) {
      [searched, before, filter.value] = [valor, antes, ''];
      person = kind === 'nombre' ? whereabouts(valor) : { name: valor, place: '' };
      title.textContent = `Resultados de «${valor}»`;
      keep.set(id, Boolean(guardada));
      const user = kind === 'perfil' && userOf(valor);
      actions.replaceChildren(...[user && follow('Usuario', user, { className: 'primary', textContent: `Buscar «${user}» en más redes` }), keep.root,
        TYPES[kind] && personButton(() => ({ tipo: TYPES[kind].name, valor: person.name, url: '', detalles: {}, origen: 'Dato buscado' }), `＋ Añadir «${person.name}» a una ficha`), el('button', { type: 'button', textContent: 'Imprimir o PDF', onclick: () => {
        [same, ...groups.values()].forEach(group => group.all());
        printed(root, `OSINT Search - ${valor}`);
      } }), el('button', { type: 'button', textContent: 'Excel (CSV)', onclick: () => download(`OSINT Search - ${valor}.csv`, table()) })].filter(Boolean));
      items.clear();
      rows.clear();
      groups.clear();
      body.replaceChildren();
      draw();
      root.hidden = false;
      summary.textContent = 'Buscando…';
    },
    add(item) {
      items.set(item.id, located({ ...item, nuevo: isNew(item, before), exacto: kind === 'nombre' && plain(item.titulo).startsWith(plain(person.name)) }));
      rows.delete(item.id);
      queued ??= setTimeout(draw, 300);
    },
    finish(stopped, failed, date = new Date()) {
      draw();
      const list = [...items.values()], reliable = list.filter(i => !i.dudoso), sure = reliable.length, both = reliable.filter(i => i.por.length > 1).length;
      const fresh = list.filter(i => i.nuevo).length, comparable = list.some(i => i.por.some(id => before?.herramientas.includes(id)));
      summary.textContent = [
        `${when(date)}.`,
        stopped && 'Búsqueda detenida.',
        sure ? `${count(sure, 'resultado', 'resultados')}${both ? `, ${both.toLocaleString()} con 2 o más herramientas de acuerdo` : ''}. Son pistas sin confirmar.`
          : !stopped && 'Sin resultados. No prueba que no exista: muchos sitios bloquean estas consultas.',
        comparable && `${fresh ? count(fresh, 'resultado nuevo', 'resultados nuevos') : 'Nada nuevo'} desde la búsqueda del ${when(before.fecha)}.`,
        failed && `${count(failed, 'herramienta falló', 'herramientas fallaron')}; el motivo está en su recuadro.`,
      ].filter(Boolean).join(' ');
    },
  };
}

function voterFile(tool, attempt) {
  const load = el('button', { type: 'button', textContent: 'Elegir el archivo', onclick: () => picker.click() });
  const picker = el('input', { type: 'file', accept: '.zip', onchange: attempt(async () => {
    load.textContent = 'Cargando…';
    try {
      await request('padron', { method: 'POST', body: picker.files[0] });
      location.reload();
    } finally {
      load.textContent = 'Elegir el archivo';
      picker.value = '';
    }
  }) });
  const drop = el('button', { type: 'button', textContent: 'Quitar el archivo', onclick: attempt(async () => {
    if (!confirm('¿Quitar el padrón de esta computadora? Para volver a usarlo hay que descargarlo otra vez.')) return;
    await api('padron/quitar', {});
    location.reload();
  }) });
  return el('div', { className: 'file' }, ...tool.instalada ? [drop]
    : [el('button', { type: 'button', textContent: 'Descargar del TSE ↗', onclick: attempt(() => api('padron/pagina', {})) }), load,
      el('small', { className: 'only-tor', textContent: 'El TSE no acepta la red Tor y se abre en el navegador normal: ve que se descarga el padrón, no a quién se busca.' })]);
}

function toolRow(tool, attempt) {
  const box = el('input', { type: 'checkbox', checked: tool.instalada, disabled: !tool.instalada });
  const status = el('span', { className: 'status' }), problem = el('p', { className: 'problem' }), log = el('pre');
  const notice = el('p', { className: 'missed' });
  const details = el('details', {}, el('summary', { textContent: 'Ver registro' }), log);
  const root = el('li', {}, el('label', {}, box, el('b', { textContent: tool.nombre }), el('small', { textContent: tool.hace })), status,
    notice, problem, tool.archivo && voterFile(tool, attempt), details);
  let hits, since, clock;
  whenUsable(root, [tool]);

  function set(state, text = '', error = '', output = '') {
    clearInterval(clock);
    root.dataset.state = state;
    status.textContent = text;
    problem.textContent = error;
    notice.textContent = '';
    log.textContent = output;
    details.hidden = !output;
  }
  set('', '', missing(tool) || (tool.fallo ? `La última vez no funcionó (${when(tool.fallo.fecha)}): ${tool.fallo.problema}` : ''));
  return {
    id: tool.id, missing: missing(tool), root, box, set,
    get state() { return root.dataset.state; },
    start() {
      set('running', 'Buscando…');
      hits = new Set();
      since = Date.now();
      clock = setInterval(() => { status.textContent = `${hits.size ? `${hits.size.toLocaleString()} · ` : ''}${Math.round((Date.now() - since) / 1000)} s`; }, 1000);
    },
    hit(id) { hits.add(id); },
    end({ total, segundos, error, registro, sin_respuesta, aviso }) {
      if (error === 'Detenida.') return set('stopped', 'Detenida', '', registro);
      set(error ? 'error' : 'done', `${count(total, 'resultado', 'resultados')} · ${segundos} s`, error ?? '', registro);
      notice.textContent = [aviso, sin_respuesta && `${count(sin_respuesta, 'sitio', 'sitios')} sin respuesta clara: ahí no se sabe.`].filter(Boolean).join(' ');
    },
  };
}

function enginesView(kind, attempt) {
  const tools = catalog.filter(t => t.motores.includes(kind)).sort((a, b) => Boolean(b.pais) - Boolean(a.pais)).map(tool => toolRow(tool, attempt));
  const byId = Object.fromEntries(tools.map(t => [t.id, t]));
  const results = resultsView(kind, tools.length > 1, attempt);
  const go = el('button', { className: 'primary', textContent: 'Buscar' });
  const stop = el('button', { type: 'button', textContent: 'Detener', disabled: true, onclick: () => running.abort() });
  let running;

  const failed = () => tools.filter(t => t.state === 'error').length;
  const free = () => {
    if (running) throw Error('En esa página hay una búsqueda en curso. Hay que esperar a que termine o detenerla.');
  };

  function restore(saved) {
    free();
    if (saved.total === null) return;
    tools.forEach(t => t.set(''));
    results.start(saved);
    saved.hallazgos.forEach(results.add);
    saved.herramientas.forEach(end => byId[end.herramienta]?.end(end));
    results.finish(!saved.completa, failed(), saved.fecha);
  }

  function clear() {
    free();
    tools.forEach(t => t.set('', '', t.missing));
    results.root.hidden = true;
  }

  async function search(path, body, busy, headers, only) {
    const used = only ? [byId[only]] : tools.filter(t => t.box.checked && !t.root.hidden);
    if (only && byId[only].missing) throw Error('Para buscar por cédula hay que cargar antes el padrón de Costa Rica, aquí abajo.');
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
  return { tools, buttons: tools.length ? [go, stop] : [], results: results.root, search, restore, free, clear,
    list: tools.length > 0 && el('section', {}, el('h2', { textContent: tools.length > 1 ? 'Se consultan a la vez, aquí mismo' : 'Se ejecuta aquí mismo' }),
      el('ul', { className: 'tools' }, ...tools.map(t => t.root))) };
}

function webView(kind, value, attempt, copy = text => navigator.clipboard.writeText(text)) {
  const tools = catalog.filter(t => t.enlaces[kind]);
  const all = () => tools.filter(usable).flatMap(t => t.enlaces[kind].map(l => l.id));
  const open = ids => attempt(async () => {
    const { valor, enlaces } = await api('enlaces', { tipo: kind, valor: value(), ...area() });
    const chosen = enlaces.filter(l => ids().includes(l.id));
    if (!chosen.length) throw Error(kind === 'lugar' ? 'Ese sitio necesita coordenadas, por ejemplo 19.4326, -99.1332.' : 'Falta elegir un país.');
    if (chosen.some(l => l.copiar)) await copy(valor);
    await api('abrir', { urls: chosen.map(l => l.url) });
  });
  function button({ id, texto }) {
    return el('button', { type: 'button', textContent: `${texto} ↗`, onclick: open(() => [id]) });
  }
  function row(tool) {
    return whenUsable(el('li', {}, el('div', {}, el('b', { textContent: tool.nombre }), el('small', { textContent: tool.hace })),
      el('div', { className: 'links' }, ...tool.enlaces[kind].map(button))), [tool]);
  }
  return { first: () => open(() => all().slice(0, 1))(),
    list: tools.length > 0 && whenUsable(el('section', {},
      el('h2', {}, el('span', { className: 'only-direct', textContent: 'Se abren en el navegador' }), el('span', { className: 'only-tor', textContent: 'Se abren en una ventana privada, por Tor' }), all().length > 1 && el('button', { type: 'button', textContent: 'Abrir todos', onclick: open(all) })),
      el('ul', { className: 'tools' }, ...tools.map(row))), tools) };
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
  const guesses = el('div', { className: 'index', hidden: true });
  const input = el('input', { id: `dato-${kind}`, placeholder: `Ejemplo: ${example}`, autocomplete: 'off', spellcheck: false, oninput: guess });
  const engines = enginesView(kind, attempt);
  const web = webView(kind, () => input.value, attempt);
  const search = () => engines.search('buscar', tools => JSON.stringify({ tipo: kind, valor: input.value, herramientas: tools, ...area() }), busyMark(kind), undefined, kind === 'nombre' && isIdentity(input.value) && 'padron');

  function guess() {
    const users = kind === 'nombre' ? usernames(input.value) : [];
    guesses.hidden = !users.length;
    guesses.replaceChildren('Usuarios probables:', ...users.map(user => follow('Usuario', user, { className: '', textContent: user })));
  }
  function write(value) {
    input.value = value;
    guess();
  }
  return Object.assign(page(kind,
    el('form', { onsubmit: attempt(engines.tools.length ? search : web.first) },
      el('label', { htmlFor: input.id, textContent: label }), el('div', { className: 'bar' }, input, ...engines.buttons),
      LOCATED.includes(kind) && el('div', { className: 'where' }, kind === 'nombre' && el('label', {}, 'Lugar (opcional)', place))), guesses,
    message, el('div', { className: 'columns' }, engines.list, web.list), engines.results), { restore(saved) {
    engines.free();
    const { name, place: town, code } = kind === 'nombre' ? whereabouts(saved.valor) : { name: saved.valor, code: country.value };
    if (kind === 'nombre') place.value = town;
    pickCountry(code);
    engines.restore(saved);
    write(name);
  }, search(value) {
    location.hash = kind;
    return attempt(async () => {
      engines.free();
      if (kind === 'nombre') place.value = '';
      write(value);
      await search();
    })();
  } });
}

function imagePage() {
  const { node: message, attempt } = messages();
  let file;
  const empty = 'Elegir un archivo, arrastrarlo aquí o pegarlo con Ctrl+V';
  const preview = el('img', { alt: '', hidden: true }), name = el('b', { textContent: empty });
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

  const wipe = el('button', { type: 'button', textContent: 'Quitar la imagen y los resultados', onclick: attempt(() => {
    engines.clear();
    file = undefined;
    picker.value = url.value = '';
    URL.revokeObjectURL(preview.src);
    preview.removeAttribute('src');
    preview.hidden = true;
    name.textContent = empty;
  }) });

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
  return Object.assign(page('imagen', drop, el('div', {}, wipe), message,
    el('div', { className: 'columns' }, engines.list,
      el('div', {}, fileWeb.list, el('p', { className: 'hint', textContent: 'La imagen queda copiada y se pega con Ctrl+V; en Google, después de tocar el icono de la cámara. Si un sitio no la acepta así, se sube el archivo.' }))),
    engines.results,
    el('form', { onsubmit: attempt(urlWeb.first) }, el('label', { htmlFor: url.id, textContent: 'Dirección de una foto, o de la página donde está publicada' }),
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
    ...fields.map(f => el('label', {}, f.label, f.input)), el('label', {}, 'Tipo de archivo', type), el('div', { className: 'where' }),
    el('p', {}, 'Se buscará: ', query), el('button', { className: 'primary', textContent: 'Buscar ↗' })), message),
  { restore(saved) { query.value = saved.valor; } });
}

function toolsPage() {
  const { node: message, attempt } = messages();
  const kinds = t => [...new Set([...t.motores, ...Object.keys(t.enlaces)].map(k => k === 'archivo' ? 'imagen' : k))];
  const cards = {};
  let running;
  const mark = (id, state, text = '') => {
    cards[id].dataset.state = state;
    cards[id].querySelector('.verdict').textContent = text;
  };
  const check = el('button', { type: 'button', className: 'primary', textContent: 'Comprobar herramientas', onclick: attempt(async () => {
    if (running) return running.abort();
    running = new AbortController();
    const tested = catalog.filter(t => t.motores.length && !(mode.oculta && t.sin_tor) && (t.instalada || !t.archivo)).map(t => t.id);
    try {
      const response = await request('comprobar', { method: 'POST', body: '{}', signal: running.signal });
      check.textContent = 'Detener';
      busyMark('todas')(true);
      tested.forEach(id => mark(id, 'running', 'Comprobando…'));
      for await (const { tipo, herramienta, total, segundos, error } of events(response)) {
        if (tipo === 'fin') mark(herramienta, total && !error ? 'done' : 'error', error ? `No funcionó: ${error}`
          : total ? `Funciona: ${count(total, 'resultado', 'resultados')} en ${segundos} s` : 'Sin resultados con el dato de ejemplo: puede estar averiada.');
      }
    } finally {
      running = null;
      check.textContent = 'Comprobar herramientas';
      busyMark('todas')(false);
      tested.filter(id => cards[id].dataset.state === 'running').forEach(id => mark(id, ''));
    }
  }) });
  const card = t => cards[t.id] = el('li', {},
    el('div', {}, el('b', { textContent: t.nombre }), el('small', { textContent: t.hace }), t.sin_tor && el('small', { className: 'only-tor', textContent: noTor(t) }),
      kinds(t).length > 0 && el('small', { className: 'uses' }, 'Se usa en: ', ...kinds(t).map(k => el('a', { href: `#${k}`, textContent: TYPES[k].name })))),
    el('div', { className: 'links' },
      t.lanzar && el('button', { type: 'button', textContent: t.lanzar, disabled: !t.instalada, onclick: e => {
        e.target.disabled = true;
        attempt(() => api('lanzar', { id: t.id }))().finally(() => { e.target.disabled = false; });
      } }),
      el('button', { type: 'button', textContent: 'Sitio oficial ↗', onclick: attempt(() => api('abrir', { urls: [t.sitio] })) })),
    !t.instalada && el('p', { className: 'problem', textContent: t.archivo ? 'Falta el archivo: se carga en la página «Nombre».' : missing(t) }), el('p', { className: 'verdict' }));
  const failed = t => t.fallo && mark(t.id, 'error', `La última vez no funcionó (${when(t.fallo.fecha)}): ${t.fallo.problema}`);
  const root = page('todas', el('div', {}, check, el('p', { className: 'hint', textContent: 'Se prueba cada una con un dato de ejemplo.' })), message, ...[...Map.groupBy(catalog, t => t.categoria)].map(([name, tools]) =>
    el('section', {}, el('h2', { textContent: name }), el('ul', { className: 'tools' }, ...tools.map(card)))));
  catalog.forEach(failed);
  return root;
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
  pickCountry(await get('pais'));

  function show() {
    const current = pages[location.hash.slice(1)] ? location.hash.slice(1) : 'usuario';
    for (const kind in pages) {
      pages[kind].hidden = kind !== current;
      $nav[kind].ariaCurrent = kind === current ? 'page' : null;
    }
    pages[current].querySelector('.where')?.prepend(countryLabel);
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
