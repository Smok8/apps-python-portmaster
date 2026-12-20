# 🛠️ Cómo se hizo ComicPort v1.4.0

Mejora de la v1.3.0 de Smok sin tocar el original: copia trabajada
aparte, mismo stack (Python + pygame/SDL2 + gptokeyb), misma
interfaz, zooms y controles que ya funcionaban en consola. Sin
compilar nada: Python puro del firmware.

## Qué cambió y por qué

### 1. Envoltorio PortMaster (`port.json`, portada, lanzador)
- `port.json` con **`version: 4` = versión del esquema** PortMaster
  (no del paquete; más de 4 y el autoinstall rechaza el zip),
  `porter: ["Smok"]`, `rtr: true`, `arch: ["aarch64", "x86_64"]` y
  **`reqs: []`** (reqs son hardware, nunca runtimes).
- `cover.png`/`screenshot.png` 640×480 compuestos desde el
  `image.png` existente sobre el fondo de la app, con banda de
  título. El screenshot es compuesto, **no una captura real**:
  pendiente sustituirlo por una de la consola.
- `ComicPort.sh` defensivo: **log abierto antes de cualquier salida**
  (`comicport/log.txt`, o junto al `.sh` si la instalación está
  aplanada, o `/tmp`), `control.txt` guardado, **GAMEDIR detectado**
  (subcarpeta junto al `.sh`, aplanado, o ruta clásica de ports
  normalizando el `$directory` relativo de Knulli), chequeo de
  `python3`/`pygame` fatal con mensaje en log y de `7zr`/`unrar`
  como aviso (CBZ funciona sin ellos), `PYTHONUNBUFFERED=1`,
  `PYTHONDONTWRITEBYTECODE=1`, y gptokeyb matado **solo por su PID**
  (antes `kill -9 $(pidof gptokeyb)`).

### 2. Núcleo común `smokcore.py` + `comiccore.py`
`smokcore.py` es idéntico byte a byte en ComicPort y TubePort (hay
un test que lo comprueba): JSON atómico, lectura tolerante, truncar,
batería y lectura de red limitada. `comics.py` delega en él batería
y truncado. Lo específico (progreso y dimensiones de imagen) vive en
`comiccore.py`, sin pygame, para poder probarlo con tests.

### 3. Progreso de lectura (`progress.json`)
Antes la página solo se recordaba en RAM durante la sesión
(zero-write). Ahora:

- Al arrancar se lee `comicport/progress.json` y se siembra la
  memoria de sesión: el navegador muestra `p.N` sin abrir el cómic.
- Al abrir, la página guardada se valida y se restaura.
- Al cambiar de página se guarda con *throttle* de 2 s (no escribir
  en la SD en cada pulsación) y al volver al navegador se fuerza el
  guardado final.
- Formato: `{"version": 1, "comics": {"/ruta/abs.cbz": {"mtime": …,
  "size": …, "page": …, "updated": …}}}`. La clave incluye **mtime
  y tamaño**: si sustituyes el archivo por otra edición, el progreso
  viejo se descarta en vez de dejarte en una página inexistente; si
  la página queda fuera de rango, se recorta a la última.
- Escritura **atómica** (temporal + fsync + rename): un corte de luz
  no corrompe el archivo. Si la SD va en solo lectura, se lee igual
  y el progreso de sesión sigue en RAM.

### 4. Límite de memoria por página
El riesgo: una página 8000×12000 decodificada entera son ~384 MB;
en 1 GB, OOM y app muerta. Ahora `_surface_from_bytes` decide
**antes de decodificar**, leyendo solo la cabecera
(`comiccore.dimensiones_imagen`: PNG/GIF/BMP/JPEG/WebP sin
decodificar ni un píxel):

| Tamaño | Qué pasa |
|---|---|
| ≤ 24 MP | Carga normal |
| 24–64 MP | Se reduce **por pasos de mitad** hasta ≤24 MP antes de cachear. Si PIL está en el firmware y es JPEG, libjpeg decodifica ya reducido (`draft` 1/2, 1/4, 1/8) y el pico de RAM baja de verdad; sin PIL, pygame decodifica entero una vez y se reduce al instante (pico acotado por el rechazo siguiente) |
| > 64 MP | **Se rechaza sin decodificar** y se anota en el log; la página se muestra como no cargada en vez de tumbar la app |

Red de seguridad: tras decodificar, cualquier superficie >24 MP se
reduce por pasos igual, aunque la cabecera mintiera o el formato no
se supiera leer.

**Miniaturas limitadas** igual: si la primera página pesa más de
32 MB comprimida no se lee para miniatura (se comprueba el tamaño en
el ZIP antes de leer, y el del archivo extraído en RAR/7z), y la
decodificación pasa por la misma puerta de memoria que las páginas.

Lo que **no** cambia: al abrir un cómic, todas sus páginas se leen a
RAM comprimidas (`raw_pages`). Un CBZ de 300 MB sigue pesando eso;
la lectura perezosa página a página queda como mejora futura
anotada en el README.

### 5. Arreglo pequeño y limpieza
- L1/R1 en el navegador: el HUD anunciaba «[L1/R1] +10» pero el
  navegador no lo atendía (solo el lector). Ahora salta de 10 en 10
  en la lista.
- Archivos de CRLF a LF. Versión **v1.4.0** en cabecera, título de
  ventana y README; la v1.3.0 queda intacta como referencia.

## Cadena de botones (sin cambios)
`.gptk` intacto: `a = backspace` (volver), `b = enter` (abrir),
`x = a` (zoom), `y = f` (HUD), `start = tab` (manga),
`l1/r1 = pagedown/pageup`. Sin `select` en el `.gptk` (congelaba la
app, como ya avisaba el README original); salir es Select+Start de
gptokeyb. El par A/B que ya funcionaba se conserva; su
reconfirmación física en esta versión queda para hardware.

## Qué NO se tocó
Detección por magic bytes, extractores ZIP/RAR/7z, zooms, modo
manga, HUD forzado, precarga en hilos y caché de render: código de
la v1.3 tal cual, salvo lo listado arriba.
