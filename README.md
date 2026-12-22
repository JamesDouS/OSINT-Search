# OSINT Search

Una sola ventana para las 24 herramientas de `Herramientas_OSINT.xlsx` y otras 20. Se elige el tipo de dato, se escribe una vez y se consultan juntas todas las que sirven, sin mostrar la IP.

**Instalar:** con `OSINT-Search-instalador.exe`. Lleva todo dentro: no hay que instalar nada más ni ser administrador. En otra computadora, Windows puede avisar de que no conoce el programa porque no está firmado; se continúa con «Más información» y «Ejecutar de todas formas».

**Abrir:** doble clic en «OSINT Search», en el escritorio. Al cerrar la ventana se apaga todo, también Tor.

## Ocultar mi IP

Se activa solo cada vez que se abre, aunque la última vez se apagara. Las consultas salen por la red [Tor](https://www.torproject.org): los sitios ven la dirección de un voluntario, no la real. Si Tor no está listo, no se busca nada.

- **No oculta a quien inicia sesión.** El sitio lo reconoce por su cuenta, no por su IP.
- **El proveedor de internet ve que se usa Tor**, pero no qué se busca.
- **Algunos sitios lo rechazan.** Shodan, Have I Been Pwned y el Registro Civil de Costa Rica, siempre: con la IP oculta los sustituyen Netlas, XposedOrNot y el padrón electoral. Otros, a ratos: llegan menos resultados y tardan más.
- **Los enlaces se abren en una ventana privada de Google Chrome.** Sin Chrome no se abren: Edge puede mostrar la IP real aunque salga por Tor.
- **Lo único que va sin Tor es descargar el padrón**, porque el TSE no lo permite. El TSE ve que alguien lo descarga, no a quién se busca después.
- **Los documentos descargados** pueden conectarse por su cuenta al abrirlos.
- **Con una VPN:** se enciende y se apaga «Ocultar mi IP». Los sitios ven la IP de la VPN, y en «Privacidad y limpieza» se comprueba cuál es. La empresa de la VPN sí conoce la IP real.

## Buscar personas

- **Nombre:** un nombre solo casi no distingue a nadie. Ayudan los dos apellidos, el país y el lugar. Con dos apellidos se busca también con el primero, y se descarta a quien lleva otro segundo apellido.
- **País:** GitHub, ORCID, Wikidata y LA Referencia devuelven solo a quien figura en ese país. En las demás, lo que dice ser de otro queda aparte, en «De otros países», y lo que no dice de dónde es se queda en su grupo, así que conviene mirarlo. También acota los enlaces de Google.
- **Enlace de perfil:** se pega la dirección de una cuenta y salen sus datos, sus correos y sus otras cuentas. Instagram, Facebook, X y Threads no enseñan los perfiles sin iniciar sesión: de ellos llega lo que DuckDuckGo tiene guardado.
- **Correos:** salen de los perfiles, de los cambios publicados en GitHub y de las claves PGP. «Correos probables» junta el usuario con los proveedores más comunes y dice cuáles existen, no de quién son. Gmail no deja comprobarlo: solo sale si tiene cuenta en Gravatar.
- **Padrón de Costa Rica:** en «Nombre», «Descargar del TSE» abre su página y «Elegir el archivo» carga el ZIP completo, de unos 75 MB. Da la cédula y dónde vota cada costarricense mayor de edad. No trae menores, extranjeros, direcciones ni familiares. El TSE lo publica cada mes: para renovarlo se quita y se carga el nuevo.

## Historial y fichas

- **Historial:** cada búsqueda queda con sus resultados. Las guardadas no se borran al vaciarlo.
- **Repetir una búsqueda** marca como «Nuevo» lo que no salió la vez anterior. Solo compara las herramientas que funcionaron las dos veces.
- **Fichas:** una por persona. Los datos entran como «sin confirmar», con su origen y su fecha, y después se confirman o se descartan.
- **Llevarse lo encontrado:** los resultados, impresos, en PDF o en una tabla de Excel; las fichas, impresas, en PDF o como mapa para IdeTREE.
- **Copia de seguridad:** en «Privacidad y limpieza». Para recuperarla, con OSINT Search cerrado, se pone en `mis-datos` con el nombre `panel.db`.
- **Contraseña:** se pone, se cambia y se quita en «Privacidad y limpieza». Cifra las dos cosas y se pide al abrir. Si se olvida, no se pueden recuperar.
- La contraseña no cubre lo guardado dentro de SpiderFoot o Recon-ng cuando se abren con su propia interfaz.
- Todo está en `mis-datos\panel.db`, solo en la computadora. La ruta completa sale en «Privacidad y limpieza».
- El instalador no lleva búsquedas ni fichas. Para pasarlas a otra computadora se copia esa carpeta `mis-datos`; la contraseña sigue siendo la misma.

## Qué se usa en cada página

| Página | Se ejecuta aquí mismo | Se abre en el navegador |
|---|---|---|
| Nombre | DuckDuckGo (Instagram, Facebook, TikTok y X), YouTube, Bluesky, Mastodon, Substack, Flickr, Stack Overflow, GitHub, Wikidata, ORCID, LA Referencia, Offshore Leaks, claves PGP, padrón de Costa Rica | Registro Civil de Costa Rica, Google Dorks |
| Usuario | Sherlock, Maigret, WhatsMyName, DuckDuckGo, GitHub, Correos probables, SpiderFoot | Google Dorks |
| Enlace de perfil | Socid Extractor, DuckDuckGo | Google Dorks |
| Correo | Holehe, User Scanner, XposedOrNot, GitHub, SpiderFoot | Have I Been Pwned, Google Dorks |
| Teléfono | PhoneInfoga, SpiderFoot | Google Dorks |
| Dominio | theHarvester, crt.sh, Shodan, Netlas, Wayback Machine, SpiderFoot, Recon-ng | DNSDumpster, Shodan, Censys, Wappalyzer, Google Dorks |
| Dirección IP | Shodan, Netlas, SpiderFoot | Shodan, Censys |
| Página web | Wayback Machine | Wayback Machine, Wappalyzer |
| Imagen | ExifTool, sin salir a internet | Google, Yandex, TinEye |
| Lugar | | Sentinel Hub (Copernicus), Google Earth |
| Vuelo, Barco | | Flightradar24, MarineTraffic |
| Google avanzado | | Google |
| Todas las herramientas | SpiderFoot y Recon-ng con su propia interfaz | Maltego, OSINT Framework y el sitio oficial de cada una |

Sin cuenta, Netlas permite 10 consultas al día. OSINT Search las cuenta y avisa cuando se acaban.

**Si algo deja de funcionar:** en «Todas las herramientas», «Comprobar herramientas» prueba cada una con un dato de ejemplo y dice cuál falla. Gasta una consulta de Netlas.

## Cómo leer los resultados

- Un resultado es una pista, no una prueba: hay que abrirlo y comprobar que sea la misma persona.
- **Seguir el hilo:** «Buscar», junto a un correo, un nombre, un dominio o una IP, lanza la búsqueda de ese dato. En «Nombre» se proponen además los usuarios más probables.
- **Dudosos:** donde aparece el usuario se busca también a uno inventado. Los sitios que «lo encuentran» dicen que sí a cualquiera.
- **«N sitios sin respuesta clara»:** bloquearon la consulta, no conectaron o cambiaron su página. Ahí no se sabe si la cuenta existe.
- **Por nombre salen personas distintas** que se llaman igual, y nunca todas: muchas cuentas no están en ninguna fuente. LinkedIn solo se mira con los enlaces.
- Es para información pública y con un motivo legítimo.

## Mantenimiento

Lo de aquí abajo se hace en la carpeta del proyecto, no en la instalada.

- **Abrirlo desde el repositorio:** no incluye las herramientas, unos 600 MB. `construir.ps1 -SinInstalador` las descarga (necesita [uv](https://docs.astral.sh/uv)) y se abre con `herramientas\python311\pythonw.exe panel.py`.
- **Actualizar las herramientas y crear otro instalador** (necesita [uv](https://docs.astral.sh/uv) y [NSIS](https://nsis.sourceforge.io)). Con `-Solo Sherlock` se actualiza solo esa:

  ```powershell
  powershell -ExecutionPolicy Bypass -File construir.ps1
  ```

- **Más fuentes para theHarvester:** la clave va en `datos\.theHarvester\api-keys.yaml` y el nombre de la fuente en `HARVESTER_SOURCES`, dentro de `panel.py`.
- **Añadir una herramienta:** en `panel.py` se escribe su motor (una función que recibe el dato y entrega `found(...)`) y su entrada en `CATALOG`. La ventana la muestra sola; con `pais='MX'`, solo si se elige ese país. Se arranca siempre con `launch`: es lo que la obliga a salir por Tor. Si no está hecha en Python, `guardia` no la vigila y hay que medir por dónde sale.
- **Pruebas:** `herramientas\python311\python.exe -m unittest` y, con [Node](https://nodejs.org), `node --test test_pistas.js`. Una abre Chrome oculto para comprobar que no se escapa la IP; conviene repetirla cuando Chrome se actualice.
- **Desinstalar:** desde «Aplicaciones instaladas», en Windows. Pregunta antes de borrar el historial y las fichas.
