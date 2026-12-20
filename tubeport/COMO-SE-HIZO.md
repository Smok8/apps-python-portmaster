# 🛠️ Cómo se hizo TubePort v1.4.0

Mejora de la v1.3.0 de Smok sin tocar el original: copia trabajada
aparte, mismo stack (Python + pygame/SDL2 + gptokeyb + mpv + yt-dlp),
misma interfaz y mismos controles que ya funcionaban en consola,
salvo el añadido L2. Sin compilar nada: es Python puro del firmware.

## Qué cambió y por qué

### 1. Envoltorio PortMaster (`port.json`, portada, lanzador)
- `port.json` con **`version: 4` = versión del esquema** PortMaster
  (no del paquete; más de 4 y el autoinstall rechaza el zip sin
  extraer nada), `porter: ["Smok"]`, `rtr: true`,
  `arch: ["aarch64", "x86_64"]` (Python del firmware, sin binarios
  propios) y **`reqs: []`** (reqs son requisitos de hardware, nunca
  runtimes: meter ahí un paquete hace el port «incompatible»).
- `cover.png`/`screenshot.png` 640×480 compuestos desde el
  `icon.png` existente (la portada es el propio arte, que ya era
  640×480 con título; el screenshot es compuesto, **no una captura
  real**: pendiente sustituirlo por una de la consola).
- `TubePort.sh` defensivo, en este orden:
  1. **Log abierto antes de cualquier salida** (`tubeport/log.txt`;
     si la instalación está aplanada, junto al `.sh`; si no se
     puede, `/tmp/log.txt`). Un fallo ya no es mudo.
  2. `control.txt` de PortMaster si existe (guardado: fuera de la
     consola avisa en el log y sigue).
  3. **GAMEDIR detectado**: carpeta `tubeport/` junto al `.sh`, o el
     `main.py` aplanado junto al `.sh`, o la ruta clásica
     `/<directory>/ports/tubeport` (normalizando el `$directory`
     relativo de Knulli). Antes era ruta fija: renombrar la carpeta
     rompía el arranque.
  4. Chequeo de `python3` y `pygame` (fatal, con mensaje en log) y
     de `mpv`/`yt-dlp.pyz` (aviso claro; sin mpv se puede buscar
     pero no reproducir).
  5. `PYTHONUNBUFFERED=1` (el log no pierde la cola si muere) y
     `PYTHONDONTWRITEBYTECODE=1` (sin `__pycache__` en la SD).
  6. gptokeyb guardando su **PID y matando solo ese PID** al salir
     (antes `kill -9 $(pidof gptokeyb)`, que podía matar el de otra
     app). Trampa en EXIT/INT/TERM.

### 2. Núcleo común `smokcore.py`
Idéntico byte a byte en TubePort y ComicPort (hay un test que lo
comprueba): `atomic_write_json` (temporal en la misma carpeta +
fsync + `os.replace`), `read_json` tolerante, `truncar`,
`leer_bateria` (rutas `/sys` de siempre, validando 0–100) y
`limited_read` (lectura de red con tope duro de bytes). Sin pygame:
se prueba con tests en cualquier máquina. `main.py` delega en él
batería y truncado; el resto de la UI no se tocó.

### 3. Miniaturas con tope
`worker_descargar_thumb` leía `resp.read()` entero. Ahora
`smokcore.limited_read(resp, 512*1024)`: si el servidor declara un
`Content-Length` mayor o el cuerpo supera 512 KB, se corta y esa
miniatura se marca fallida (sin reintentos, como antes).

### 4. Autoactualización segura de yt-dlp (`ytdlp_updater.py`)
El punto débil era yt-dlp congelado: YouTube cambia y un día deja de
buscar. Diseño, paso a paso:

1. Al arrancar `main()` lanza `actualizar_en_hilo()`: hilo daemon,
   **nunca bloquea** la interfaz ni el arranque offline. Solo actúa
   si han pasado **>7 días** desde `last_check` en
   `yt-dlp-update.json` (o si falta `yt-dlp.pyz`). La tecla **u**
   (botón **L2** vía `l2 = u` en el `.gptk`) en la lista de
   resultados lo fuerza; un candado evita actualizaciones dobles.
   El resultado se anota en un dict y la UI lo pinta como mensaje de
   estado sobre los hints («Actualizando yt-dlp…», «yt-dlp
   actualizado a …»). `TUBEPORT_NO_UPDATE=1` desactiva el chequeo
   automático.
2. Descarga de la **release oficial** de GitHub
   (`github.com/yt-dlp/yt-dlp/releases/latest/download/…`):
   primero `SHA2-256SUMS`, luego el asset. **Ojo**: el asset zipapp
   oficial se llama **`yt-dlp`** a secas, no `yt-dlp.pyz`
   (comprobado en la lista oficial de Release Files); se descarga
   ese y se guarda localmente como `yt-dlp.pyz`, mismo formato
   zipimport que usa la app. Descargar un `yt-dlp.pyz` de la release
   daría 404.
3. Topes de descarga (32 MB el binario, 1 MB los sums) y timeouts.
4. **Verificación SHA-256 antes de ejecutar nada** descargado.
5. Si el hash coincide con el ya instalado: «sin cambios», no se
   toca el archivo.
6. El temporal (en la misma carpeta, para rename atómico) se prueba
   con `python3 <temporal> --version` y timeout de 20 s, exigiendo
   formato de versión `AAAA.MM.DD`.
7. Backup del actual a `yt-dlp.pyz.bak` y `os.replace` atómico.
   Como el renombrado es atómico, una búsqueda en curso sigue con el
   inode viejo y la siguiente ya usa el nuevo.
8. Se vuelve a probar el archivo **ya instalado**; si falla,
   **rollback** desde el `.bak`.
9. Cualquier fallo (sin red, 404, hash distinto, timeout) borra el
   temporal, deja el yt-dlp de siempre intacto y anota el intento en
   la marca para no reintentar en cada arranque; L2 fuerza otro
   intento cuando quieras. Nunca lanza excepciones a la UI.

Rompe el zero-write solo en `yt-dlp.pyz`, su `.bak` y la marca:
asumible y documentado en el README.

### 5. Limpieza
Fuera `src/main_1.0.py`, `1.1` y `1.2` (peso muerto). Los archivos
pasan de CRLF a LF. Versión subida a **v1.4.0** en cabecera, título
de ventana y README (la v1.3.0 queda intacta como referencia).

## Cadena de botones (sin cambios salvo L2)
`.gptk`: `a = backspace`, `b = enter`, `x = a`, `y = f`,
`l1/r1 = pagedown/pageup`, `start = space`, **`l2 = u` (nuevo)**.
En gptokeyb los nombres van por posición (sur/este) y las etiquetas
de la consola son tipo Nintendo, así que el par que ya funcionaba en
la v1.3 (A confirma = enter, B vuelve/borra = backspace) se conserva
tal cual. El rótulo físico de L2 y la reconfirmación A/B en esta
versión quedan para la prueba en hardware (ver PRUEBAS.md).

## Qué NO se tocó
Búsqueda, resolución de stream, IPC con mpv, teclado virtual,
marquee, caché FIFO de miniaturas y el ceder el display DRM a mpv:
código de la v1.3 tal cual, salvo delegar batería/truncado en
smokcore y el tope de miniaturas.
