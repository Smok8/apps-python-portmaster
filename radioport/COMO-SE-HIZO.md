# 🛠️ Cómo se hizo — RadioPort v1.2.0 (copia mejorada)

Fecha: 2026-12-17. Partimos del análisis en `../../ESTUDIO.md` y de la
v1.1.0 de Smok **sin tocar los originales**: todo el trabajo vive en esta
copia (`apps-python/mejoradas/radioport/`). Sin publicar y sin zip de
entrega; el zip solo se generó en /tmp para pasar el validador.

## Estructura PortMaster estándar

```
radioport/                 # raíz del paquete (lo que iría en el zip)
├── RadioPort.sh           # lanzador
├── port.json              # autoinstall: version=4 (ESQUEMA, no paquete),
│                          #   reqs=[] (hardware; nunca runtimes),
│                          #   porter=["Smok"], rtr=true
├── gameinfo.xml           # ficha para el frontend, imagen → cover
├── README.md  COMO-SE-HIZO.md  PRUEBAS.md
└── radioport/             # carpeta de la app, minúscula
    ├── radio.py  smokcore.py  radioport.gptk
    ├── stations.json      # de serie, intacto (MD5 igual que el original)
    ├── cover.png  screenshot.png   # 640×480
    └── tests/test_radioport.py
```

La versión del paquete (1.2.0) va en el título de ventana, el README y el
nombre del futuro zip; **nunca** en `port.json:version`, que es la versión
del esquema PortMaster y su máximo es 4.

## Lanzador defensivo (`RadioPort.sh`)

Reescrito siguiendo las lecciones de los ports anteriores:

1. **Log antes de salir**: detecta `SCRIPT_DIR`, abre
   `radioport/log.txt` (o junto al .sh, o /tmp) con `exec >log 2>&1`
   antes de cualquier `exit`; un fallo en consola siempre deja rastro.
2. **GAMEDIR defensivo**: busca `radio.py` en `radioport/` junto al .sh;
   si el instalador aplanó la carpeta, lo busca junto al propio .sh; y
   como último recurso en la ruta clásica `/$directory/ports/radioport`.
   Nada de GAMEDIR fijo a ciegas.
3. **PortMaster**: busca `control.txt` en las rutas conocidas, lo carga y
   llama a `get_controls` si existe; si no hay PortMaster, avisa en el log
   y sigue (útil para probar en escritorio/Oracle).
4. **`PYTHONUNBUFFERED=1`** para que el log no pierda la cola si muere.
5. **Chequeo de dependencias en el log**: `python3` + import de `pygame`
   (fatal si falta), `mpv` y `amixer` (aviso si faltan: la app abre sin
   audio/volumen en vez de morir muda).
6. **gptokeyb con PID propio**: se guarda `$!` y se mata solo ese PID con
   trap EXIT/INT/TERM. Fuera el `kill -9 $(pidof gptokeyb)` original, que
   podía matar un gptokeyb ajeno.
7. Propaga el código de salida de la app.

## `smokcore.py` (núcleo común)

Módulo solo-stdlib, idéntico en RadioPort y NaviPort (mismo MD5), pensado
para extraerlo igual a ComicPort/TubePort:

- `atomic_write_json(path, data, backup=False, mode=None)`: temporal en el
  mismo directorio + fsync + `os.replace`; con `backup=True` guarda antes
  `path.bak` (también atómico); con `mode` aplica permisos al temporal
  antes del rename. fsync del directorio best-effort (FAT puede fallar).
- `read_json(path, default)`: si el principal está corrupto, prueba
  `path.bak` antes de rendirse.
- `truncar(texto, n)`, `leer_bateria()` (rutas sysfs H700/comunes) y
  `limited_read(resp, max_bytes)` (tope duro + chequeo de Content-Length).

## Cambios en `radio.py` (v1.1.0 → v1.2.0)

- **Favoritas separadas**: `cargar_favoritas()` lee `favorites.json`
  (con fallback a `.bak`); si no existe, **migra** lo que hubiera en
  `stations.json` escribiéndolo atómicamente en `favorites.json` y
  logueando cuántas. `stations.json` no se escribe jamás (verificado por
  MD5 en los tests). Una lista vacía guardada a propósito se respeta: no
  se re-migra y no resucitan las de serie.
- `guardar_favorita`/`eliminar_favorita` escriben con
  `atomic_write_json(..., backup=True)`.
- **Reintento de stream**: en el bucle principal, si hay emisora activa y
  el proceso mpv murió solo, se relanza la misma URL hasta 3 veces con
  esperas 2/5/10 s (`ESPERAS_REINTENTO`), logueando cada intento. Parar
  con volver limpia `emisora_activa`, así que no reintenta; 30 s sonando
  seguidos resetean el contador. A mpv se le añadió `--network-timeout=15`
  para que un stream colgado muera y entre el reintento.
- Radio Browser: respuesta con `limited_read` de 2 MB.
- `leer_bateria`/`truncar` vienen de smokcore (se borraron las copias).
- El HUD ya no relee las favoritas de disco en cada frame: recibe la
  lista en memoria.
- Saltos de línea CRLF → LF (el original venía con CRLF).
- Controles y `.gptk`: **sin tocar**. La cadena gptokeyb→tecla y el
  desajuste con los hints en pantalla quedan documentados en el README
  como pendiente de confirmar rótulos en hardware; cambiarlos a ciegas es
  justo el fallo que ya nos ha mordido en otros ports.

## Portada y screenshot

No traía icono: composición nueva 640×480 (ondas de radio sobre el fondo
oscuro de la app, azul `#3CC8FF` y verde de «en directo»). El
`screenshot.png` es una **composición fiel a la UI** (pestañas, lista con
emisoras de serie, HUD), no una captura de hardware; sustituir por captura
real cuando se pruebe en consola.

## Qué no se hizo

- No se publicó nada ni se entregó zip al usuario.
- Sin logos de emisora, grabación ni temporizador (mejoras del estudio,
  para otra iteración).
- Sin tocar la API de Radio Browser ni el flujo de búsqueda.
