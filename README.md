# OSINT Search

Una sola ventana para las 24 herramientas de `Herramientas_OSINT.xlsx`, más cuatro que aceptan la red Tor. Se elige el tipo de dato, se escribe una vez y se consultan juntas todas las que sirven, sin mostrar la IP.

**Instalar:** con `OSINT-Search-instalador.exe`. Lleva todo dentro: no hay que instalar nada más ni ser administrador. En otra computadora, Windows puede avisar de que no conoce el programa porque no está firmado; se continúa con «Más información» y «Ejecutar de todas formas».

**Abrir:** doble clic en «OSINT Search», en el escritorio. Al cerrar la ventana se apaga todo, también Tor.

## Ocultar mi IP

Viene activado. Las consultas salen por la red [Tor](https://www.torproject.org): los sitios ven la dirección de un voluntario, no la real. Si Tor no está listo, no se busca nada.

- **No oculta a quien inicia sesión.** El sitio lo reconoce por su cuenta, no por su IP.
- **El proveedor de internet ve que se usa Tor**, pero no qué se busca.
- **Algunos sitios lo rechazan.** Shodan y Have I Been Pwned, siempre: con la IP oculta los sustituyen Netlas y XposedOrNot. Otros, a ratos: llegan menos resultados y tardan más.
- **Los enlaces se abren en una ventana privada de Google Chrome.** Sin Chrome no se abren: Edge puede mostrar la IP real aunque salga por Tor.
- **Los documentos descargados** pueden conectarse por su cuenta al abrirlos.
- **Con una VPN:** se enciende y se apaga «Ocultar mi IP». Los sitios ven la IP de la VPN, y en «Privacidad y limpieza» se comprueba cuál es. La empresa de la VPN sí conoce la IP real.

## Historial y fichas

- **Historial:** cada búsqueda queda con sus resultados. Las guardadas no se borran al vaciarlo.
- **Fichas:** una por persona. Los datos entran como «sin confirmar», con su origen y su fecha, y después se confirman o se descartan.
- **Contraseña:** se pone, se cambia y se quita en «Privacidad y limpieza». Cifra las dos cosas y se pide al abrir. Si se olvida, no se pueden recuperar.
- La contraseña no cubre lo guardado dentro de SpiderFoot o Recon-ng cuando se abren con su propia interfaz.
- Todo está en `mis-datos\panel.db`, solo en la computadora. La ruta completa sale en «Privacidad y limpieza».
- El instalador no lleva búsquedas ni fichas. Para pasarlas a otra computadora se copia esa carpeta `mis-datos`; la contraseña sigue siendo la misma.

## Qué se usa en cada página

| Página | Se ejecuta aquí mismo | Se abre en el navegador |
|---|---|---|
| Usuario | Sherlock, Maigret, WhatsMyName, SpiderFoot | Google Dorks |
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

## Cómo leer los resultados

- Un resultado es una pista, no una prueba: hay que abrirlo y comprobar que sea la misma persona.
- **Dudosos:** cada herramienta busca también a un usuario inventado. Los sitios que «lo encuentran» dicen que sí a cualquiera.
- **«N sitios no contestaron»:** ahí no se sabe si la cuenta existe.
- Es para información pública y con un motivo legítimo.

## Mantenimiento

Lo de aquí abajo se hace en la carpeta del proyecto, no en la instalada.

- **Abrirlo desde el repositorio:** no incluye las herramientas, unos 600 MB. `construir.ps1 -SinInstalador` las descarga (necesita [uv](https://docs.astral.sh/uv)) y se abre con `herramientas\python311\pythonw.exe panel.py`.
- **Actualizar las herramientas y crear otro instalador** (necesita [uv](https://docs.astral.sh/uv) y [NSIS](https://nsis.sourceforge.io)). Con `-Solo Sherlock` se actualiza solo esa:

  ```powershell
  powershell -ExecutionPolicy Bypass -File construir.ps1
  ```

- **Más fuentes para theHarvester:** la clave va en `datos\.theHarvester\api-keys.yaml` y el nombre de la fuente en `HARVESTER_SOURCES`, dentro de `panel.py`.
- **Añadir una herramienta:** en `panel.py` se escribe su motor (una función que recibe el dato y entrega `found(...)`) y su entrada en `CATALOG`. La ventana la muestra sola. Se arranca siempre con `launch`: es lo que la obliga a salir por Tor. Si no está hecha en Python, `guardia` no la vigila y hay que medir por dónde sale.
- **Pruebas:** `herramientas\python311\python.exe -m unittest`. Una abre Chrome oculto para comprobar que no se escapa la IP; conviene repetirla cuando Chrome se actualice.
- **Desinstalar:** desde «Aplicaciones instaladas», en Windows. Pregunta antes de borrar el historial y las fichas.
