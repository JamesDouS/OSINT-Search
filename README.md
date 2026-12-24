# OSINT Search

Programa de escritorio para Windows que junta 49 herramientas de búsqueda en fuentes abiertas. Se escribe un nombre, un usuario, un correo u otro dato, y se consultan a la vez todas las que sirven para ese tipo de dato. Las consultas salen por Tor para no mostrar la IP.

Solo es para información pública y con un motivo legítimo.

## Instalación

El instalador (`OSINT-Search-instalador.exe`) incluye todo lo necesario y no pide permisos de administrador. No se publica en este repositorio, pero se puede crear siguiendo los pasos de [Desarrollo](#desarrollo).

Como no está firmado, Windows puede mostrar un aviso al abrirlo en otra computadora. Se continúa con «Más información» y «Ejecutar de todas formas».

Al cerrar la ventana del programa se apaga también Tor.

## IP oculta

La opción «Ocultar mi IP» está activa cada vez que se abre el programa, aunque se haya apagado la vez anterior. Los sitios ven la dirección de un nodo de [Tor](https://www.torproject.org) en lugar de la real, y si Tor no está listo no se hace ninguna búsqueda.

Tiene sus límites:

- Al iniciar sesión en un sitio, ese sitio reconoce la cuenta igual.
- El proveedor de internet sabe que se usa Tor, aunque no qué se busca.
- Un documento descargado puede conectarse por su cuenta al abrirlo.
- Algunos sitios tardan más por Tor, dan menos resultados o lo rechazan.

Las herramientas que no aceptan Tor se esconden mientras la IP está oculta, aunque siguen en «Todas las herramientas». Estas son sus alternativas:

| No acepta Tor | Alternativa |
|---|---|
| Shodan, Censys | Netlas |
| Have I Been Pwned | XposedOrNot |
| Registro Civil de Costa Rica | Padrón electoral |
| Google Earth | Mapas de Bing |
| Flightradar24 | AirNav Radar |
| Yandex | TinEye |

Las búsquedas de Google se abren en DuckDuckGo. Los enlaces usan una ventana privada de Google Chrome; si Chrome no está instalado no se abren, porque Edge puede mostrar la IP real incluso con Tor.

Lo único que va sin Tor es la descarga del padrón de Costa Rica, ya que el TSE lo rechaza. El TSE ve la descarga, pero no a quién se busca después.

Para usar una VPN se enciende la VPN y se apaga «Ocultar mi IP». En «Privacidad y limpieza» se comprueba qué IP ven los sitios. La empresa de la VPN sí conoce la real.

## Búsqueda de personas

Con un nombre solo aparece mucha gente distinta. El segundo apellido, el país y el lugar ayudan a separar a quienes se llaman igual. Si se escriben dos apellidos, se busca también con el primero y se descarta a quien tiene otro segundo apellido.

GitHub, ORCID, Wikidata y LA Referencia filtran por país. En las demás fuentes, quien dice ser de otro lugar queda en «De otros países», y quien no lo indica se queda en la lista principal.

Con el enlace de un perfil se obtienen sus datos públicos, correos y otras cuentas. Instagram, Facebook, X y Threads no muestran perfiles sin iniciar sesión, así que de esos sitios solo llega lo que tenga guardado DuckDuckGo.

Los correos salen de perfiles, de cambios publicados en GitHub y de claves PGP. «Correos probables» combina el usuario con los proveedores más comunes e indica cuáles existen, pero no de quién son. Los de Gmail solo aparecen si tienen cuenta en Gravatar.

### Padrón de Costa Rica

En «Nombre», el botón «Descargar del TSE» abre la página oficial y «Elegir el archivo» carga el ZIP completo, de unos 75 MB. Permite buscar por nombre o por cédula, y muestra la cédula y el lugar de votación de los costarricenses mayores de edad. No incluye menores, extranjeros, direcciones ni familiares.

La búsqueda se hace dentro de la computadora, y una cédula nunca se envía a las demás herramientas. El TSE publica un padrón nuevo cada mes; para actualizarlo se quita el anterior y se carga el nuevo.

## Resultados

Un resultado es solo una pista. Antes de darlo por bueno hay que abrirlo y comprobar que se trata de la misma persona. Tampoco aparecen todas las cuentas, y LinkedIn solo se consulta mediante enlaces.

- «Posiblemente la misma persona» agrupa resultados que comparten usuario, correo o enlace. Si el usuario es solo el nombre, como `anaperez`, tiene que coincidir también la ciudad.
- «Dudosos» reúne los sitios que también dicen encontrar a un usuario inventado.
- «Sitios sin respuesta clara» son los que bloquearon la consulta, no conectaron o cambiaron su página. Ahí no se sabe si la cuenta existe.
- El botón «Buscar», junto a un correo, nombre, dominio o IP, inicia otra búsqueda con ese dato.

## Historial y fichas

Cada búsqueda se guarda en el historial con sus resultados. Al repetirla se marca como «Nuevo» lo que no había salido antes, comparando solo las herramientas que funcionaron las dos veces. Las búsquedas guardadas se conservan al vaciar el historial.

Las fichas reúnen los datos de una persona con su origen y su fecha. Todo entra como «sin confirmar» y después se confirma o se descarta. El botón «Investigar» busca a partir de lo confirmado y propone datos nuevos; lo descartado no vuelve a salir.

Los resultados se pueden imprimir, guardar en PDF o exportar a una tabla de Excel. Las fichas se imprimen, se guardan en PDF o se exportan como mapa para IdeTREE.

El historial y las fichas están en `mis-datos\panel.db`, solo en la computadora. En «Privacidad y limpieza» aparece la ruta completa y se puede:

- Poner una contraseña que cifra el historial y las fichas. Si se olvida, no hay forma de recuperarlos. No cubre lo que se guarde en SpiderFoot o Recon-ng desde su propia interfaz.
- Crear una copia de seguridad. Para restaurarla se cierra el programa y se coloca en `mis-datos` con el nombre `panel.db`.

Para pasar los datos a otra computadora se copia la carpeta `mis-datos`. La contraseña sigue siendo la misma.

## Herramientas

| Búsqueda | Dentro del programa | En el navegador |
|---|---|---|
| Nombre | Menciones en la web, DuckDuckGo (Instagram, Facebook, TikTok y X), YouTube, Bluesky, Mastodon, Substack, Flickr, Stack Overflow, GitHub, Wikidata, ORCID, LA Referencia, Offshore Leaks, claves PGP, padrón de Costa Rica | Registro Civil de Costa Rica, Google Dorks |
| Usuario | Menciones en la web, Sherlock, Maigret, WhatsMyName, DuckDuckGo, GitHub, Correos probables, SpiderFoot | Google Dorks |
| Enlace de perfil | Socid Extractor, DuckDuckGo | Google Dorks |
| Correo | Menciones en la web, Holehe, User Scanner, XposedOrNot, GitHub, SpiderFoot | Have I Been Pwned, Google Dorks |
| Teléfono | Menciones en la web, PhoneInfoga, SpiderFoot | Google Dorks |
| Dominio | Menciones en la web, theHarvester, crt.sh, Shodan, Netlas, Wayback Machine, SpiderFoot, Recon-ng | DNSDumpster, Shodan, Censys, Wappalyzer, Google Dorks |
| Dirección IP | Shodan, Netlas, SpiderFoot | Shodan, Censys |
| Página web | Wayback Machine | Wayback Machine, Wappalyzer |
| Imagen | ExifTool, sin salir a internet | TinEye, Google Lens, Yandex |
| Lugar | | Mapas de Bing, Sentinel Hub (Copernicus), Google Earth |
| Vuelo, Barco | | AirNav Radar, ADS-B Exchange, Flightradar24, MarineTraffic |
| Búsqueda avanzada | | DuckDuckGo con la IP oculta; Google sin ocultarla |
| Todas las herramientas | SpiderFoot y Recon-ng con su propia interfaz | Maltego, OSINT Framework y el sitio oficial de cada una |

Netlas permite 10 consultas diarias sin cuenta. El programa las cuenta y avisa cuando se acaban.

Si algo deja de funcionar, «Comprobar herramientas» prueba cada una con un dato de ejemplo. Esa prueba gasta una consulta de Netlas. Las que fallan quedan marcadas con la fecha hasta que vuelven a dar resultados.

## Desarrollo

El repositorio no incluye las herramientas, que ocupan unos 600 MB. Para descargarlas hace falta [uv](https://docs.astral.sh/uv):

```powershell
powershell -ExecutionPolicy Bypass -File construir.ps1 -SinInstalador
herramientas\python311\pythonw.exe panel.py
```

Para crear el instalador se necesita además [NSIS](https://nsis.sourceforge.io):

```powershell
powershell -ExecutionPolicy Bypass -File construir.ps1
```

Pruebas, con [Node](https://nodejs.org) para la segunda:

```powershell
herramientas\python311\python.exe -m unittest
node --test test_pistas.js
```

Una de ellas abre Chrome oculto y comprueba que no se escapa la IP. Conviene repetirla cuando Chrome se actualiza.

### Actualizar una herramienta

Las versiones de los paquetes están fijadas en `versiones\`. Para cambiar una se vacía su archivo, se instala de nuevo con `construir.ps1 -Solo Sherlock`, se prueba y se guarda la lista nueva con `uv pip freeze --path herramientas\sherlock\paquetes`.

Las versiones de Python, SpiderFoot, Recon-ng, theHarvester, User Scanner, PhoneInfoga y Tor se cambian en `construir.ps1`. ExifTool no se puede fijar porque su sitio solo conserva la última.

### Añadir una herramienta

En `panel.py` se escribe una función que recibe el dato y entrega `found(...)`, y se añade su entrada a `CATALOG`. Con `pais='MX'` aparece solo al elegir ese país.

Los programas externos se arrancan siempre con `launch`, que los obliga a salir por Tor. `guardia` solo vigila los que están hechos en Python; en los demás hay que medir por dónde salen.

Para dar más fuentes a theHarvester, la clave se guarda en `datos\.theHarvester\api-keys.yaml` y el nombre de la fuente se añade a `HARVESTER_SOURCES`, en `panel.py`.

## Desinstalación

Se hace desde «Aplicaciones instaladas», en Windows. Antes de borrar el historial y las fichas se pide confirmación.

## Licencias

Cada herramienta conserva su propia licencia. La lista está en [LICENCIAS.txt](LICENCIAS.txt).
