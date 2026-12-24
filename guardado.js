'use strict';

const DATES = new Intl.DateTimeFormat('es', { dateStyle: 'medium', timeStyle: 'short' });
const when = iso => DATES.format(new Date(iso));

let mode = {};
const onMode = [];

function shield() {
  const box = el('input', { type: 'checkbox', role: 'switch', onchange: () => change(box.checked) });
  const status = el('p', { role: 'status' });
  const retry = el('button', { type: 'button', textContent: 'Reintentar', hidden: true, onclick: () => change(true) });
  const root = el('div', { className: 'shield' }, el('label', {}, 'Ocultar mi IP', box), status, retry);
  let since = Date.now();

  function show(state) {
    if (state.bloqueado) return location.reload();
    const changed = state.oculta !== mode.oculta;
    mode = state;
    if (changed) {
      since = Date.now();
      document.body.classList.toggle('tor', state.oculta);
      onMode.forEach(react => react());
    }
    box.checked = state.oculta;
    retry.hidden = !state.problema;
    root.dataset.state = !state.oculta ? 'off' : state.lista ? 'on' : state.problema ? 'error' : 'wait';
    status.textContent = !state.oculta ? 'Apagado: los sitios ven la IP.'
      : state.lista ? 'Activo: sales por la red Tor.'
        : state.problema || `Conectando con Tor… ${state.avance} %${Date.now() - since > 90000 ? '. Tarda más de lo normal: algunas redes lo bloquean.' : ''}`;
  }

  async function change(on) {
    if (document.querySelector('nav .busy') && !confirm('Hay una búsqueda en curso y se detendrá. ¿Cambiar de todos modos?')) {
      box.checked = mode.oculta;
      return;
    }
    since = Date.now();
    await refresh(api('ocultar', { activo: on }));
  }

  async function refresh(first) {
    try {
      await first;
      show(await get('estado'));
    } catch (e) {
      show({ ...mode, lista: false, problema: e.message });
    }
  }

  (async function watch() {
    await refresh();
    setTimeout(watch, mode.oculta && !mode.lista ? 1000 : 5000);
  })();
  return root;
}

function askPassword(file) {
  const { node: message, attempt } = messages();
  const input = el('input', { id: 'clave', type: 'password', autocomplete: 'current-password' });
  const go = el('button', { className: 'primary', textContent: 'Abrir' });
  return new Promise(done => {
    const root = el('article', {}, el('h1', { textContent: 'Se necesita la contraseña' }),
      el('p', { className: 'help', textContent: 'El historial y las fichas están cifrados.' }),
      el('form', { onsubmit: attempt(async () => {
        go.disabled = true;
        try {
          await api('entrar', { clave: input.value });
        } finally {
          go.disabled = false;
          input.select();
        }
        root.remove();
        done();
      }) }, el('label', { htmlFor: input.id, textContent: 'Contraseña' }), el('div', { className: 'bar' }, input, go)), message,
      el('p', { className: 'hint' }, 'Si se olvida, no se puede recuperar. Para empezar de cero, sin historial ni fichas, se cierra OSINT Search y se borra ', el('code', { textContent: file }), '.'));
    document.querySelector('main').append(root);
    input.focus();
  });
}

function passwordSection() {
  const { node: message, attempt } = messages();
  const box = (text, autocomplete) => {
    const input = el('input', { type: 'password', autocomplete });
    return Object.assign(el('label', {}, text, input), { input });
  };
  const old = box('Contraseña actual', 'current-password'), fresh = box('Contraseña nueva, de 8 caracteres o más', 'new-password'), again = box('Repetir la nueva', 'new-password');
  const now = el('p'), done = el('p', { role: 'status' }), save = el('button', { className: 'primary' });
  const drop = el('button', { type: 'button', textContent: 'Quitar contraseña', onclick: attempt(() => change('', 'Contraseña quitada.')) });
  const form = el('form', { className: 'fields', onsubmit: attempt(async () => {
    if (!fresh.input.value) throw Error('Falta la contraseña nueva.');
    if (fresh.input.value !== again.input.value) throw Error('La contraseña nueva y su repetición no coinciden.');
    await change(fresh.input.value, 'Contraseña guardada. Se pedirá al abrir OSINT Search.');
  }) }, old, fresh, again, save, drop);

  async function change(nueva, text) {
    done.textContent = '';
    save.disabled = drop.disabled = true;
    try {
      await api('clave', { actual: old.input.value, nueva });
    } finally {
      save.disabled = drop.disabled = false;
    }
    form.reset();
    show(await get('estado'));
    done.textContent = text;
  }
  function show({ archivo, clave }) {
    now.replaceChildren('Se guardan en ', el('code', { textContent: archivo }), ', solo en esta computadora. ', el('b', { textContent: clave
      ? 'Están cifrados: sin la contraseña no se pueden leer.' : 'Sin contraseña, los puede abrir cualquiera que use esta sesión de Windows.' }));
    old.hidden = drop.hidden = !clave;
    save.textContent = clave ? 'Cambiar contraseña' : 'Poner contraseña';
  }
  return { show, root: el('section', {}, el('h2', { textContent: 'Contraseña del historial y las fichas' }), now, form, message, done, el('p', { className: 'hint',
    textContent: 'Si se olvida, lo cifrado no se puede recuperar. No cubre lo guardado dentro de SpiderFoot o Recon-ng.' })) };
}

const wipeHistory = async () => confirm('¿Borrar el historial? No se puede deshacer. Las búsquedas guardadas y las fichas se quedan.')
  && (await api('limpiar', { que: 'historial' }), true);

function keepButton(attempt) {
  let id, kept;
  const root = el('button', { type: 'button', title: 'Las guardadas no se borran al vaciar el historial', onclick: attempt(async () => {
    await api('guardar', { id, guardada: !kept });
    set(id, !kept);
  }) });
  function set(number, on) {
    [id, kept] = [number, on];
    root.textContent = on ? '★ Guardada' : '☆ Guardar búsqueda';
    root.ariaPressed = String(on);
  }
  return { root, set };
}

function historyPage() {
  const { node: message, attempt } = messages();
  const filter = el('input', { type: 'search', placeholder: 'Filtrar el historial', ariaLabel: 'Filtrar el historial', autocomplete: 'off', oninput: draw });
  const only = el('input', { type: 'checkbox', onchange: draw }), list = el('ul', { className: 'tools entries' }), empty = el('p', { className: 'hint' });
  let entries = [];

  function row(entry) {
    const type = TYPES[entry.tipo] ?? TYPES.imagen;
    const keep = keepButton(attempt);
    keep.set(entry.id, Boolean(entry.guardada));
    return el('li', {},
      el('div', {}, el('button', { type: 'button', className: 'plain', textContent: `${type.icon} ${entry.valor}`, onclick: attempt(async () => {
        const target = pages[entry.tipo] ? entry.tipo : 'imagen';
        pages[target].restore(await api('busqueda', { id: entry.id }));
        location.hash = target;
      }) }),
      el('small', { textContent: [type.name, when(entry.fecha), entry.total === null ? 'se abrió en el navegador' : count(entry.total, 'resultado', 'resultados'),
        !entry.completa && 'incompleta', entry.tipo === 'archivo' ? 'sin salir a internet' : entry.oculta ? 'IP oculta' : 'IP visible'].filter(Boolean).join(' · ') })),
      el('div', { className: 'links' }, keep.root, el('button', { type: 'button', textContent: 'Borrar', onclick: attempt(async () => {
        await api('olvidar', { id: entry.id });
        await refresh();
      }) })));
  }
  function draw() {
    const wanted = plain(filter.value.trim());
    const shown = entries.filter(e => (e.guardada || !only.checked) && plain(`${e.valor} ${(TYPES[e.tipo] ?? TYPES.imagen).name}`).includes(wanted));
    list.replaceChildren(...shown.map(row));
    list.hidden = !shown.length;
    empty.textContent = shown.length ? '' : wanted ? 'Nada coincide con el filtro.' : only.checked ? 'No hay búsquedas guardadas.' : 'No hay búsquedas todavía.';
  }
  async function refresh() {
    entries = await get('historial');
    draw();
  }
  return Object.assign(page('historial', message,
    el('div', { className: 'bar' }, filter, el('label', { className: 'check' }, only, 'Solo las guardadas'),
      el('button', { type: 'button', textContent: 'Borrar historial', onclick: attempt(async () => await wipeHistory() && refresh()) })),
    list, empty), { refresh: attempt(refresh) });
}

const STATES = { 'sin confirmar': 'Sin confirmar', confirmado: 'Confirmado', descartado: 'Descartado' };
const FACT_TYPES = ['Nombre', 'Usuario', 'Correo', 'Teléfono', 'Perfiles', 'Lugar', 'Trabajo o estudios', 'Foto', 'Otro'];
const options = (values, selected) => Object.entries(values).map(([value, textContent]) => el('option', { value, textContent, selected: value === selected }));
let lastPerson;

async function addToPerson(facts) {
  const people = await get('fichas'), { node: message, attempt } = messages();
  const choice = el('select', { onchange: () => { name.hidden = choice.value !== ''; } }, ...options(Object.fromEntries(people.map(p => [p.id, p.nombre])), String(lastPerson)),
    el('option', { value: '', textContent: 'Ficha nueva…', selected: !people.length }));
  const name = el('input', { placeholder: 'Nombre de la ficha nueva', ariaLabel: 'Nombre de la ficha nueva', autocomplete: 'off', autofocus: !people.length, hidden: people.length > 0 });
  let added = false;
  const dialog = el('dialog', {}, el('form', { onsubmit: attempt(async () => {
    lastPerson = choice.value ? Number(choice.value) : await api('ficha', { id: null, nombre: name.value, notas: '' });
    for (const fact of facts) {
      try {
        await api('dato', { ...fact, persona: lastPerson });
      } catch (e) {
        if (facts.length === 1 || e.message !== 'Ese dato ya está en la ficha.') throw e;
      }
    }
    added = true;
    dialog.close();
  }) },
  el('h2', { textContent: 'Añadir a una ficha' }), el('p', {}, ...facts.length > 1 ? [`${facts.length} datos`] : [`${facts[0].tipo}: `, el('b', { textContent: facts[0].valor })]),
  el('label', {}, 'Ficha', choice), name, message,
  el('p', { className: 'hint', textContent: 'Entra como «sin confirmar»; en la ficha se confirma o se descarta.' }),
  el('div', { className: 'bar' }, el('button', { className: 'primary', textContent: 'Añadir', autofocus: people.length > 0 }),
    el('button', { type: 'button', textContent: 'Cancelar', onclick: () => dialog.close() }))));
  document.body.append(dialog);
  dialog.showModal();
  await new Promise(done => { dialog.onclose = done; });
  dialog.remove();
  return added;
}

function personButton(fact, text = '＋ Ficha') {
  const root = el('button', { type: 'button', className: 'add', textContent: text, title: 'Añadir a la ficha de una persona', onclick: async () => {
    try {
      if (await addToPerson([fact()].flat())) root.textContent = '✓ En ficha';
    } catch (e) {
      alert(e.message);
    }
  } });
  return root;
}

function factRow(fact, attempt, changed) {
  const state = el('select', { ariaLabel: 'Estado', onchange: attempt(save) }, ...options(STATES, fact.estado));
  const note = el('textarea', { value: fact.nota, rows: 1, placeholder: 'Nota: por qué sí o por qué no', ariaLabel: 'Nota', onchange: attempt(save) });
  const root = el('li', {},
    el('div', { className: 'what' }, fact.url ? link(fact.url, fact.valor) : el('b', { textContent: fact.valor }), fact.url && short(fact.url) !== fact.valor && el('small', { textContent: short(fact.url) })),
    el('div', { className: 'links' }, follow(fact.tipo, fact.valor, { url: fact.url }), state, el('button', { type: 'button', textContent: 'Quitar', onclick: attempt(async () => {
      await api('dato/borrar', { id: fact.id });
      await changed(true);
    }) })),
    factsLine(fact.detalles), el('small', { className: 'origin', textContent: `${fact.origen} · ${when(fact.fecha)}` }), note);
  root.dataset.state = fact.estado;
  async function save() {
    await api('dato/estado', { id: fact.id, estado: state.value, nota: note.value });
    root.dataset.state = fact.estado = state.value;
    fact.nota = note.value;
    changed(false);
  }
  return root;
}

function investigation(id, changed) {
  const { node: message, attempt } = messages();
  const status = el('p', { role: 'status', className: 'hint' });
  const stop = el('button', { type: 'button', textContent: 'Detener', hidden: true, onclick: () => running.abort() });
  const list = groupView('Propuestas', row), root = el('section', {}, status, stop, message, list.root);
  const found = new Map();
  let running, pending = [];
  list.show([]);

  function row(item) {
    const [url] = item.urls;
    const decide = estado => attempt(async () => {
      const dato = await api('dato', { ...asFact(item, item.buscado), persona: id });
      if (estado) await api('dato/estado', { id: dato, estado, nota: '' });
      pending = pending.filter(other => other !== item);
      list.show(pending);
      await changed();
    });
    return el('li', {}, el('div', { className: 'what' }, url ? link(url, item.titulo) : el('b', { textContent: item.titulo }), el('small', { textContent: item.grupo })),
      el('div', { className: 'links' }, el('button', { type: 'button', textContent: 'Añadir', onclick: decide() }), el('button', { type: 'button', textContent: 'Descartar', onclick: decide('descartado') })),
      factsLine(item.datos), el('small', { className: 'origin', textContent: asFact(item, item.buscado).origen }));
  }
  async function propose() {
    const person = (await get('fichas')).find(other => other.id === id);
    pending = person ? proposals(person, [...found.values()]).sort((a, b) => b.por.length - a.por.length) : [];
    list.show(pending);
  }
  return { root, start: ({ datos }) => attempt(async () => {
    if (running) throw Error('Esa ficha ya se está investigando.');
    const leads = [...new Map(datos.filter(fact => fact.estado === 'confirmado').map(fact => nextSearch(fact.tipo, fact.valor, fact.url)).filter(Boolean).map(lead => [lead.join('|'), lead])).values()];
    if (!leads.length) throw Error('Falta confirmar al menos un nombre, usuario, correo, teléfono o perfil de la ficha: se parte de lo confirmado.');
    if (!confirm(`Se buscará lo confirmado en esta ficha:\n\n${leads.map(([kind, value]) => `${TYPES[kind].name}: ${value}`).join('\n')}`)) return;
    running = new AbortController();
    stop.hidden = false;
    busyMark('fichas')(true);
    found.clear();
    let failed = 0, ended = 'Investigación terminada.';
    try {
      for (const [i, [kind, value]] of leads.entries()) {
        status.textContent = `Buscando «${value}» en ${TYPES[kind].name} (${i + 1} de ${leads.length})…`;
        const tools = catalog.filter(tool => tool.motores.includes(kind) && tool.instalada && usable(tool) && (tool.id === 'padron' || kind !== 'nombre' || !isIdentity(value))).map(tool => tool.id);
        if (!tools.length) continue;
        const response = await request('buscar', { method: 'POST', signal: running.signal, body: JSON.stringify({ ...area(), tipo: kind, valor: value, herramientas: tools, lugar: '' }) });
        for await (const event of events(response)) {
          if (event.tipo === 'fin') failed += Boolean(event.error);
          if (event.tipo === 'hallazgo') found.set(event.id, { ...event, buscado: value, exacto: kind !== 'nombre' || found.get(event.id)?.exacto });
        }
        await propose();
      }
    } catch (e) {
      ended = 'Investigación detenida.';
      throw e;
    } finally {
      running = null;
      stop.hidden = true;
      busyMark('fichas')(false);
      await propose();
      status.textContent = [ended, pending.length ? 'Son pistas: hay que añadir o descartar cada una.' : 'Nada nuevo que proponer.', failed && `${count(failed, 'consulta falló', 'consultas fallaron')}.`].filter(Boolean).join(' ');
    }
  })() };
}

function peoplePage() {
  const { node: message, attempt } = messages();
  const open = new Set(), investigations = new Map(), list = el('div'), empty = el('p', { className: 'hint', textContent: 'No hay fichas todavía. Se crean aquí o con «＋ Ficha», junto a cada resultado.' });
  const newName = el('input', { id: 'ficha-nueva', placeholder: 'Ejemplo: Vendedor del anuncio', autocomplete: 'off' });

  function card(person) {
    const summary = el('small'), name = el('input', { value: person.nombre, ariaLabel: 'Nombre de la ficha', autocomplete: 'off', onchange: attempt(save) });
    const notes = el('textarea', { value: person.notas, rows: 3, placeholder: 'Notas: qué se sabe, qué falta comprobar', ariaLabel: 'Notas', onchange: attempt(save) });
    const title = el('b', { textContent: person.nombre });
    async function save() {
      await api('ficha', { id: person.id, nombre: name.value, notas: notes.value });
      title.textContent = person.nombre = name.value;
      person.notas = notes.value;
    }
    async function changed(redraw) {
      if (redraw) return refresh();
      const sure = person.datos.filter(d => d.estado === 'confirmado').length, no = person.datos.filter(d => d.estado === 'descartado').length;
      summary.textContent = [count(person.datos.length, 'dato', 'datos'), sure && count(sure, 'confirmado', 'confirmados'), no && count(no, 'descartado', 'descartados')].filter(Boolean).join(' · ');
    }
    const type = el('select', { ariaLabel: 'Tipo de dato' }, ...FACT_TYPES.map(t => el('option', { textContent: t })));
    const value = el('input', { placeholder: 'Dato', ariaLabel: 'Dato', autocomplete: 'off' }), url = el('input', { placeholder: 'Enlace (opcional)', ariaLabel: 'Enlace', autocomplete: 'off' });
    if (!investigations.has(person.id)) investigations.set(person.id, investigation(person.id, refresh));
    const work = investigations.get(person.id);
    const root = el('details', { className: 'group person', open: open.has(person.id), ontoggle: () => open[root.open ? 'add' : 'delete'](person.id) },
      el('summary', {}, title, ' ', summary),
      el('div', { className: 'bar' }, name, el('button', { type: 'button', className: 'primary', textContent: 'Investigar', title: 'Buscar todo lo confirmado y proponer lo nuevo', onclick: () => work.start(person) }), el('button', { type: 'button', textContent: 'Imprimir o PDF', onclick: () => printed(root, `Ficha - ${person.nombre}`) }),
        el('button', { type: 'button', textContent: 'Mapa para IdeTREE', onclick: () => download(`${person.nombre}.ideatree`, mindMap(person)) }), el('button', { type: 'button', textContent: 'Borrar ficha', onclick: attempt(async () => {
        if (!confirm(`¿Borrar la ficha «${person.nombre}» y sus ${count(person.datos.length, 'dato', 'datos')}? No se puede deshacer.`)) return;
        await api('ficha/borrar', { id: person.id });
        await refresh();
      }) })), notes, work.root,
      ...[...Map.groupBy(person.datos, d => d.tipo)].map(([group, facts]) => el('section', { className: 'group' }, el('h3', { textContent: group }), el('ul', {}, ...facts.map(f => factRow(f, attempt, changed))))),
      el('form', { className: 'bar', onsubmit: attempt(async () => {
        await api('dato', { persona: person.id, tipo: type.value, valor: value.value, url: url.value.trim(), detalles: {}, origen: 'Escrito a mano' });
        await refresh();
      }) }, type, value, url, el('button', { textContent: 'Añadir dato' })));
    changed(false);
    return root;
  }
  async function refresh() {
    const people = await get('fichas');
    list.replaceChildren(...people.map(card));
    empty.hidden = people.length > 0;
  }
  return Object.assign(page('fichas', el('form', { onsubmit: attempt(async () => {
    open.add(await api('ficha', { id: null, nombre: newName.value, notas: '' }));
    newName.value = '';
    await refresh();
  }) }, el('label', { htmlFor: newName.id, textContent: 'Ficha nueva' }), el('div', { className: 'bar' }, newName, el('button', { className: 'primary', textContent: 'Crear ficha' }))),
  message, list, empty), { refresh: attempt(refresh) });
}

function privacyPage() {
  const { node: message, attempt } = messages();
  const seen = el('p', { role: 'status' }), freed = el('p', { role: 'status' }), password = passwordSection();
  const ask = el('button', { type: 'button', className: 'primary', textContent: '¿Qué IP ven los sitios ahora?', onclick: attempt(async () => {
    seen.textContent = 'Preguntando…';
    ask.disabled = true;
    try {
      const { ip, tor } = await api('mi-ip', {});
      seen.textContent = tor || mode.oculta ? `Ven ${ip}, una salida de la red Tor: no es la IP real.` : `Ven ${ip}. Con una VPN encendida, es la de la VPN; sin ella, la real.`;
    } catch (e) {
      seen.textContent = '';
      throw e;
    } finally {
      ask.disabled = false;
    }
  }) });
  const action = (name, help, onclick) => el('li', {}, el('div', {}, el('b', { textContent: name }), el('small', { textContent: help })),
    el('div', { className: 'links' }, el('button', { type: 'button', textContent: name, onclick: attempt(onclick) })));
  const points = (...lines) => el('ul', { className: 'points' }, ...lines.map(textContent => el('li', { textContent })));
  return Object.assign(page('privacidad', message, el('div', {}, ask, seen),
    el('div', { className: 'columns' },
      el('section', {}, el('h2', { textContent: 'Con «Ocultar mi IP»' }), points(
        'Los sitios ven la dirección de un voluntario de la red Tor. Cada herramienta sale por un camino distinto, para que las búsquedas no se puedan relacionar.',
        'Si Tor falla o aún no conecta, no se busca nada.',
        'Los enlaces se abren en una ventana privada de Chrome, también por Tor. Solo la descarga del padrón de Costa Rica va sin Tor, porque el TSE lo rechaza.')),
      el('section', {}, el('h2', { textContent: 'Lo que no puede ocultar' }), points(
        'Al iniciar sesión en un sitio, ese sitio sabe de quién es la cuenta. LinkedIn, por ejemplo, puede avisar de quién vio un perfil.',
        'El proveedor de internet ve que se usa Tor, pero no qué se busca.',
        'Un documento descargado (Word, PDF) puede conectarse por su cuenta al abrirlo y mostrar la IP real.',
        'Algunos sitios rechazan Tor: llegan menos resultados y tardan más.')),
      el('section', {}, el('h2', { textContent: 'Con una VPN' }), points(
        'Con la VPN encendida y «Ocultar mi IP» apagado, los sitios ven la IP de la VPN y suelen contestar más. El botón de arriba confirma cuál ven.'))),
    el('section', {}, el('h2', { textContent: 'Copia y limpieza' }), el('ul', { className: 'tools' },
      action('Copia de seguridad', 'El historial y las fichas en un archivo; con contraseña, va cifrado. Para recuperarlo, con OSINT Search cerrado, se pone en la carpeta «mis-datos» con el nombre «panel.db».', async () =>
        download(`OSINT Search - copia ${new Date().toLocaleDateString('sv')}.db`, await (await request('copia')).blob())),
      action('Vaciar caché', 'Listas y archivos temporales de las herramientas. No toca el historial ni las fichas.', async () => {
        freed.textContent = '';
        freed.textContent = `Se liberaron ${(await api('limpiar', { que: 'cache' }) / 1e6).toLocaleString('es', { maximumFractionDigits: 1 })} MB.`;
      }),
      action('Borrar historial', 'Todas las búsquedas menos las guardadas. No toca las fichas.', async () => {
        freed.textContent = '';
        if (await wipeHistory()) freed.textContent = 'Historial borrado.';
      })), freed),
    password.root), { refresh: attempt(async () => password.show(await get('estado'))) });
}
