"""comiccore - progreso de lectura y limite de memoria de ComicPort.

Sin pygame (solo biblioteca estandar + smokcore) para poder probarlo
con tests unitarios en cualquier maquina. comics.py lo usa para:

- Progreso: progress.json atomico junto a la app, clave por ruta
  absoluta del comic + mtime + tamano. Si el archivo cambia (otra
  edicion del mismo nombre), el progreso viejo no se aplica.
- Memoria: leer las dimensiones de una pagina desde su cabecera
  (PNG/JPEG/GIF/BMP/WebP) SIN decodificarla, para decidir antes de
  cargar si hay que reducirla por pasos o rechazarla. Una pagina de
  8000x12000 decodificada son ~384 MB de RAM: en 1 GB eso es OOM.
"""

import os
import struct
import time

import smokcore

# Limites de pagina (ver COMO-SE-HIZO.md):
# - Hasta MAX_PIXELES_PAGINA (24 MP): se carga tal cual.
# - Entre 24 y 64 MP: se reduce por pasos (mitades) hasta <=24 MP
#   antes de cachear; con PIL disponible y JPEG, la reduccion la hace
#   libjpeg al decodificar (draft 1/2, 1/4, 1/8) y el pico de RAM
#   baja de verdad. Sin PIL, pygame decodifica entero una vez y se
#   reduce inmediatamente: el pico existe pero acotado por el rechazo
#   de abajo.
# - Mas de MAX_PIXELES_RECHAZO (64 MP, ~256 MB decodificada): se
#   rechaza la pagina (se muestra "pagina demasiado grande") antes
#   que arriesgar un OOM que mate la app entera.
MAX_PIXELES_PAGINA = 24_000_000
MAX_PIXELES_RECHAZO = 64_000_000
# Miniaturas: la primera pagina no debe pesar mas que esto en bytes
# comprimidos para merecer una miniatura.
MAX_BYTES_MINIATURA = 32 * 1024 * 1024

NOMBRE_PROGRESO = "progress.json"


# ---------------------------------------------------------------------------
# Progreso de lectura
# ---------------------------------------------------------------------------
def _ficha(ruta):
    """(mtime, tamano) del comic, o None si no se puede leer."""
    try:
        st = os.stat(ruta)
        return int(st.st_mtime), st.st_size
    except OSError:
        return None


def cargar_progreso(path):
    """Lee progress.json; devuelve siempre un dict con clave "comics"."""
    datos = smokcore.read_json(path, default={})
    if not isinstance(datos, dict) or not isinstance(datos.get("comics"), dict):
        return {"version": 1, "comics": {}}
    return datos


def pagina_guardada(progreso, ruta, total_paginas=None):
    """Pagina guardada para `ruta` si el archivo no ha cambiado.

    Devuelve el indice (0-based) o None si no hay progreso, el comic
    cambio desde que se guardo (mtime/tamano distintos) o la pagina
    queda fuera de rango.
    """
    entrada = progreso.get("comics", {}).get(os.path.abspath(ruta))
    if not isinstance(entrada, dict):
        return None
    ficha = _ficha(ruta)
    if ficha is None:
        return None
    if entrada.get("mtime") != ficha[0] or entrada.get("size") != ficha[1]:
        return None
    pagina = entrada.get("page")
    if not isinstance(pagina, int) or pagina < 0:
        return None
    if total_paginas is not None:
        if total_paginas <= 0:
            return None
        pagina = min(pagina, total_paginas - 1)
    return pagina


def guardar_pagina(progreso, path, ruta, pagina):
    """Anota la pagina actual y escribe progress.json atomicamente.

    Devuelve True si escribio. Un fallo de escritura (SD de solo
    lectura) devuelve False y la lectura sigue: el progreso en RAM
    de la sesion no se pierde por esto.
    """
    ficha = _ficha(ruta)
    if ficha is None or pagina < 0:
        return False
    progreso.setdefault("version", 1)
    progreso.setdefault("comics", {})[os.path.abspath(ruta)] = {
        "mtime": ficha[0],
        "size": ficha[1],
        "page": int(pagina),
        "updated": int(time.time()),
    }
    try:
        return smokcore.atomic_write_json(path, progreso)
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Dimensiones desde la cabecera, sin decodificar
# ---------------------------------------------------------------------------
def dimensiones_imagen(datos):
    """(ancho, alto) de una imagen en bytes, o None si no se sabe.

    Solo lee cabeceras: PNG (IHDR), GIF, BMP, JPEG (marcadores SOF) y
    WebP (VP8/VP8L/VP8X). No decodifica ni un pixel.
    """
    try:
        if len(datos) >= 24 and datos[:8] == b"\x89PNG\r\n\x1a\n":
            ancho, alto = struct.unpack(">II", datos[16:24])
            return ancho, alto
        if len(datos) >= 10 and datos[:6] in (b"GIF87a", b"GIF89a"):
            ancho, alto = struct.unpack("<HH", datos[6:10])
            return ancho, alto
        if len(datos) >= 26 and datos[:2] == b"BM":
            ancho, alto = struct.unpack("<ii", datos[18:26])
            return abs(ancho), abs(alto)
        if len(datos) >= 30 and datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
            return _dimensiones_webp(datos)
        if len(datos) >= 4 and datos[:2] == b"\xff\xd8":
            return _dimensiones_jpeg(datos)
    except (struct.error, IndexError):
        return None
    return None


def _dimensiones_webp(datos):
    tipo = datos[12:16]
    if tipo == b"VP8X" and len(datos) >= 30:
        ancho = 1 + int.from_bytes(datos[24:27], "little")
        alto = 1 + int.from_bytes(datos[27:30], "little")
        return ancho, alto
    if tipo == b"VP8L" and len(datos) >= 25:
        bits = int.from_bytes(datos[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if tipo == b"VP8 " and len(datos) >= 30:
        ancho = struct.unpack("<H", datos[26:28])[0] & 0x3FFF
        alto = struct.unpack("<H", datos[28:30])[0] & 0x3FFF
        return ancho, alto
    return None


def _dimensiones_jpeg(datos):
    # Recorrer marcadores hasta un SOF0/SOF2 (inicio de frame), que
    # lleva alto y ancho. Sin decodificar el resto del archivo.
    i = 2
    n = len(datos)
    while i + 4 <= n:
        if datos[i] != 0xFF:
            i += 1
            continue
        marcador = datos[i + 1]
        if marcador in (0xD8, 0x01) or 0xD0 <= marcador <= 0xD7:
            i += 2
            continue
        if marcador == 0xDA:  # SOS: empieza el escaneo, ya no hay SOF
            return None
        largo = struct.unpack(">H", datos[i + 2:i + 4])[0]
        if marcador in (0xC0, 0xC1, 0xC2):
            if i + 9 > n:
                return None
            alto, ancho = struct.unpack(">HH", datos[i + 5:i + 9])
            return ancho, alto
        i += 2 + largo
    return None


def tamano_reducido(ancho, alto, max_pixeles=MAX_PIXELES_PAGINA):
    """Tamano tras reducir por pasos de mitad hasta <= max_pixeles.

    Reducir en mitades (y no de golpe al tamano final) es lo que
    permite a SDL/libjpeg trabajar con superficies intermedias cada
    vez menores y da mejor calidad que un solo salto grande.
    Devuelve (ancho, alto) ya dentro del limite, sin ampliar nunca.
    """
    ancho, alto = int(ancho), int(alto)
    while ancho * alto > max_pixeles and ancho > 1 and alto > 1:
        ancho = max(1, ancho // 2)
        alto = max(1, alto // 2)
    return ancho, alto


def clasificar_pagina(ancho, alto):
    """'ok' (cargar tal cual), 'reducir' (por pasos) o 'rechazar'."""
    pixeles = int(ancho) * int(alto)
    if pixeles <= MAX_PIXELES_PAGINA:
        return "ok"
    if pixeles <= MAX_PIXELES_RECHAZO:
        return "reducir"
    return "rechazar"
