"""
ComicPort v1.4.0 - Lector de comics/manga para PortMaster
Mismo stack que NaviPort: pygame/SDL2, async threads, gptokeyb.
Novedades v1.4.0 (ver COMO-SE-HIZO.md): envoltorio PortMaster
(port.json v4, portada, launcher defensivo con log), nucleo comun
smokcore.py, progreso de lectura en progress.json atomico (clave por
ruta+mtime+tamano, restaura la pagina al reabrir) y limite de
memoria por pagina: >24 MP se reduce por pasos antes de cachear,
>64 MP se rechaza sin decodificar. Miniaturas tambien limitadas.
La unica escritura es progress.json (y log.txt del launcher).

Soporta: CBZ (nativo), CBR/7z/ZIP (via 7zr), RAR puro (via unrar)
Detección automática de formato real independientemente de la extensión.
Formatos de imagen dentro del archivo: JPG, PNG, WEBP, BMP, GIF

Controles en el LECTOR:
  Modo fit_width (ancho):
    Cruceta Arr/Aba  : Scroll vertical por la página
    Cruceta Izq/Der  : Página anterior / siguiente
    L1 / R1          : Saltar 10 páginas atrás / adelante

  Modo zoom_2x:
    Cruceta Arr/Aba  : Scroll vertical
    Cruceta Izq/Der  : Scroll horizontal
    L1 / R1          : Página anterior / siguiente

  Modo fit_height / fit_screen:
    Cruceta Izq/Der  : Página anterior / siguiente
    L1 / R1          : Saltar 10 páginas atrás / adelante

  Botón X (a en gptk)    : Cambiar modo de zoom
  Botón Start (tab gptk) : Alternar dirección lectura manga
  Botón Y (f en gptk)    : Toggle HUD (forzado — no reaparece con otros inputs)
  Botón Volver           : Volver a la lista
  Select + Start         : Salir (SIGKILL via gptokeyb)

Archivo comicport.gptk:
  x = a
  y = f
  start = tab

config.json (opcional):
{
    "comics_dir": "/roms/comics",
    "zoom_default": "fit_width"
}
Si no existe config.json busca comics en ./comics/ relativo al script.
"""

import sys
import os
import io
import json
import zipfile
import threading
import time
import traceback
import re
import subprocess
import tempfile
import shutil
import pygame
from datetime import datetime

# ---------------------------------------------------------------------------
# Entorno SDL / PortMaster
# ---------------------------------------------------------------------------
os.environ["SDL_VIDEO_ALLOW_SCREENSAVER"]          = "0"
os.environ["SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS"]     = "0"
os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "0"

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# ---------------------------------------------------------------------------
# Rutas
# ---------------------------------------------------------------------------
BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
import smokcore
import comiccore
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
PROGRESS_PATH = os.path.join(BASE_DIR, comiccore.NOMBRE_PROGRESO)

# ---------------------------------------------------------------------------
# Estados
# ---------------------------------------------------------------------------
STATE_BROWSER = "BROWSER"
STATE_LOADING = "LOADING"
STATE_READER  = "READER"
STATE_ERROR   = "ERROR"

# ---------------------------------------------------------------------------
# Modos de zoom
# ---------------------------------------------------------------------------
ZOOM_FIT_WIDTH  = "fit_width"
ZOOM_FIT_HEIGHT = "fit_height"
ZOOM_FIT_SCREEN = "fit_screen"
ZOOM_2X         = "zoom_2x"
ZOOM_MODES      = [ZOOM_FIT_WIDTH, ZOOM_FIT_HEIGHT, ZOOM_FIT_SCREEN, ZOOM_2X]
ZOOM_LABELS     = {
    "fit_width":  "Ancho",
    "fit_height": "Alto",
    "fit_screen": "Pantalla",
    "zoom_2x":    "2x",
}

# ---------------------------------------------------------------------------
# Extensiones soportadas
# ---------------------------------------------------------------------------
IMG_EXTS   = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
COMIC_EXTS = {".cbz", ".cbr", ".zip"}

# ---------------------------------------------------------------------------
# Firmas mágicas para detección de formato real
# ---------------------------------------------------------------------------
MAGIC_ZIP = b"PK\x03\x04"
MAGIC_RAR = b"Rar!"
MAGIC_7Z  = b"7z\xbc\xaf"

def detectar_formato(ruta: str) -> str:
    """Devuelve 'zip', 'rar', '7z' o 'desconocido'."""
    try:
        with open(ruta, "rb") as f:
            header = f.read(8)
        if header[:4] == MAGIC_ZIP: return "zip"
        if header[:4] == MAGIC_RAR: return "rar"
        if header[:4] == MAGIC_7Z:  return "7z"
    except Exception:
        pass
    return "desconocido"

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def cargar_config() -> dict:
    defaults = {
        "comics_dir":   os.path.join(BASE_DIR, "comics"),
        "zoom_default": ZOOM_FIT_WIDTH,
    }
    try:
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
        defaults.update(cfg)
    except Exception:
        pass
    return defaults

# ---------------------------------------------------------------------------
# Escaneo de comics
# ---------------------------------------------------------------------------
def escanear_comics(directorio: str) -> list:
    comics = []
    try:
        for entry in sorted(os.scandir(directorio), key=lambda e: e.name.lower()):
            if entry.is_file():
                ext = os.path.splitext(entry.name)[1].lower()
                if ext in COMIC_EXTS:
                    comics.append({
                        "nombre": os.path.splitext(entry.name)[0],
                        "ruta":   entry.path,
                        "ext":    ext,
                    })
    except Exception:
        pass
    return comics

# ---------------------------------------------------------------------------
# Utilidades de extracción
# ---------------------------------------------------------------------------
def _es_imagen(nombre: str) -> bool:
    return os.path.splitext(nombre)[1].lower() in IMG_EXTS

def _orden_pagina(nombre: str) -> list:
    """Ordenación natural para nombres de archivo con números."""
    base   = os.path.basename(nombre)
    partes = re.split(r'(\d+)', base)
    return [int(p) if p.isdigit() else p.lower() for p in partes]

def _recoger_imagenes(directorio: str) -> list:
    """Recorre recursivamente y devuelve rutas de imágenes ordenadas."""
    archivos = []
    for raiz, dirs, ficheros in os.walk(directorio):
        for f in ficheros:
            if _es_imagen(f):
                archivos.append(os.path.join(raiz, f))
    return sorted(archivos, key=_orden_pagina)

def _leer_archivos(rutas: list) -> list:
    paginas = []
    for ruta in rutas:
        try:
            with open(ruta, "rb") as f:
                paginas.append(f.read())
        except Exception:
            pass
    return paginas

# ---------------------------------------------------------------------------
# Extracción por formato
# ---------------------------------------------------------------------------
def extraer_paginas_zip(ruta: str) -> list | None:
    try:
        with zipfile.ZipFile(ruta, "r") as zf:
            nombres = sorted(
                [n for n in zf.namelist()
                 if _es_imagen(n) and not os.path.basename(n).startswith(".")],
                key=_orden_pagina,
            )
            if not nombres:
                return None
            paginas = []
            for nombre in nombres:
                try:
                    paginas.append(zf.read(nombre))
                except Exception:
                    pass
            return paginas if paginas else None
    except Exception:
        return None

def extraer_paginas_7z(ruta: str) -> list | None:
    tmp = tempfile.mkdtemp(prefix="comicport_")
    try:
        # Usar 7zr (autónomo, sin dependencia de 7z.so)
        # Fallback a 7z por si el sistema lo tiene diferente
        bin_7z = "7zr" if shutil.which("7zr") else "7z"
        subprocess.run(
            [bin_7z, "x", "-y", f"-o{tmp}", ruta],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60
        )
        archivos = _recoger_imagenes(tmp)
        if not archivos:
            return None
        return _leer_archivos(archivos) or None
    except Exception:
        return None
    finally:
        try: shutil.rmtree(tmp, ignore_errors=True)
        except Exception: pass

def extraer_paginas_rar(ruta: str) -> list | None:
    tmp = tempfile.mkdtemp(prefix="comicport_")
    try:
        subprocess.run(
            ["unrar", "x", "-y", "-o+", "-inul", ruta, tmp + "/"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60
        )
        archivos = _recoger_imagenes(tmp)
        if not archivos:
            return None
        return _leer_archivos(archivos) or None
    except Exception:
        return None
    finally:
        try: shutil.rmtree(tmp, ignore_errors=True)
        except Exception: pass

def extraer_paginas(comic: dict) -> list | None:
    """
    Detecta el formato real del archivo por firma mágica
    e intenta la extracción con el método adecuado.
    Fallback: 7z lo intenta todo.
    """
    formato = detectar_formato(comic["ruta"])

    if formato == "zip":
        return extraer_paginas_zip(comic["ruta"])

    if formato == "7z":
        return extraer_paginas_7z(comic["ruta"])

    if formato == "rar":
        datos = extraer_paginas_rar(comic["ruta"])
        if datos:
            return datos
        # Fallback a 7z que también soporta RAR
        return extraer_paginas_7z(comic["ruta"])

    # Formato desconocido: probar en orden
    datos = extraer_paginas_zip(comic["ruta"])
    if datos: return datos
    datos = extraer_paginas_7z(comic["ruta"])
    if datos: return datos
    return None

# ---------------------------------------------------------------------------
# Caché de render
# ---------------------------------------------------------------------------
raw_pages: list    = []
render_cache: dict = {}
RENDER_CACHE_MAX   = 6
RENDER_AHEAD       = 2

def _reducir_por_pasos(surf: pygame.Surface, max_pixeles: int) -> pygame.Surface:
    """Reduce una superficie a la mitad por pasos hasta <= max_pixeles.
    Cada paso libera la superficie anterior: el pico es la primera."""
    while surf.get_width() * surf.get_height() > max_pixeles \
            and surf.get_width() > 1 and surf.get_height() > 1:
        surf = pygame.transform.scale(
            surf, (max(1, surf.get_width() // 2),
                   max(1, surf.get_height() // 2)))
    return surf

def _surface_from_bytes(img_bytes: bytes) -> pygame.Surface | None:
    """Decodifica una pagina con limite de memoria (ver comiccore).

    Primero se leen las dimensiones de la cabecera sin decodificar:
    - >64 MP: se rechaza sin decodificar (evita el OOM en 1 GB).
    - 24-64 MP: si PIL esta disponible, libjpeg decodifica ya
      reducido (draft 1/2, 1/4, 1/8) y el pico baja de verdad; si no,
      pygame decodifica entero una vez y se reduce por pasos al
      instante, antes de cachear.
    - <=24 MP o dimensiones desconocidas: carga normal, con la misma
      reduccion por pasos de red de seguridad tras decodificar.
    """
    dims = comiccore.dimensiones_imagen(img_bytes)
    if dims:
        clase = comiccore.clasificar_pagina(*dims)
        if clase == "rechazar":
            print(f"[ComicPort] Pagina rechazada por tamano: "
                  f"{dims[0]}x{dims[1]} (>64 MP)", flush=True)
            return None
        if clase == "reducir":
            surf = _surface_via_pil(img_bytes)
            if surf is not None:
                return _reducir_por_pasos(
                    surf, comiccore.MAX_PIXELES_PAGINA)
    try:
        surf = pygame.image.load(io.BytesIO(img_bytes))
    except Exception:
        return None
    return _reducir_por_pasos(surf, comiccore.MAX_PIXELES_PAGINA)

def _surface_via_pil(img_bytes: bytes) -> pygame.Surface | None:
    """Decodifica con PIL en modo draft (solo JPEG reduce de verdad
    al decodificar). Devuelve None si PIL no esta o falla: el llamador
    cae a pygame, nunca es un requisito."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(img_bytes))
        destino = comiccore.tamano_reducido(
            img.width, img.height, comiccore.MAX_PIXELES_PAGINA)
        img.draft("RGB", destino)
        img = img.convert("RGB")
        return pygame.image.frombytes(img.tobytes(), img.size, "RGB")
    except Exception:
        return None

def escalar_pagina(surf: pygame.Surface, zoom: str, WIDTH: int, HEIGHT: int) -> pygame.Surface:
    sw, sh = surf.get_size()
    if zoom == ZOOM_FIT_WIDTH:
        ratio = WIDTH / sw
        nuevo = (WIDTH, int(sh * ratio))
    elif zoom == ZOOM_FIT_HEIGHT:
        ratio = HEIGHT / sh
        nuevo = (int(sw * ratio), HEIGHT)
    elif zoom == ZOOM_2X:
        # Primero ajustamos al ancho, luego doblamos
        ratio = WIDTH / sw
        nuevo = (int(sw * ratio * 2), int(sh * ratio * 2))
    else:  # fit_screen
        ratio = min(WIDTH / sw, HEIGHT / sh)
        nuevo = (int(sw * ratio), int(sh * ratio))
    return pygame.transform.scale(surf, nuevo)

def obtener_pagina(indice: int, zoom: str, WIDTH: int, HEIGHT: int) -> pygame.Surface | None:
    key = (indice, zoom, WIDTH, HEIGHT)
    if key in render_cache:
        return render_cache[key]
    if indice >= len(raw_pages):
        return None
    surf_raw = _surface_from_bytes(raw_pages[indice])
    if not surf_raw:
        return None
    surf_scaled = escalar_pagina(surf_raw, zoom, WIDTH, HEIGHT)
    if len(render_cache) >= RENDER_CACHE_MAX:
        render_cache.pop(next(iter(render_cache)))
    render_cache[key] = surf_scaled
    return surf_scaled

def worker_preload(indices: list, zoom: str, WIDTH: int, HEIGHT: int):
    for i in indices:
        if i < len(raw_pages):
            obtener_pagina(i, zoom, WIDTH, HEIGHT)

def lanzar_preload(indice: int, zoom: str, WIDTH: int, HEIGHT: int):
    indices = [i for i in range(indice + 1, indice + RENDER_AHEAD + 1)
               if i < len(raw_pages)]
    if indices:
        threading.Thread(target=worker_preload,
                         args=(indices, zoom, WIDTH, HEIGHT),
                         daemon=True).start()

# ---------------------------------------------------------------------------
# Estado asíncrono de apertura
# ---------------------------------------------------------------------------
open_state = {"status": "idle", "error": "", "nombre": ""}

def worker_abrir_comic(comic: dict):
    global raw_pages, render_cache
    open_state["status"] = "loading"
    open_state["nombre"] = comic["nombre"]
    try:
        paginas = extraer_paginas(comic)
        if paginas:
            raw_pages    = paginas
            render_cache = {}
            open_state["status"] = "done"
        else:
            open_state["error"]  = "No se pudieron extraer paginas.\nFormato no soportado o archivo corrupto."
            open_state["status"] = "error"
    except Exception as e:
        open_state["error"]  = str(e)
        open_state["status"] = "error"

def abrir_comic_async(comic: dict):
    global raw_pages, render_cache
    raw_pages    = []
    render_cache = {}
    open_state["status"] = "loading"
    open_state["error"]  = ""
    threading.Thread(target=worker_abrir_comic, args=(comic,), daemon=True).start()

# ---------------------------------------------------------------------------
# Memoria de página (RAM, zero-write)
# ---------------------------------------------------------------------------
memoria_paginas: dict = {}

# ---------------------------------------------------------------------------
# Miniaturas de portada (RAM, zero-write)
# ---------------------------------------------------------------------------
miniatura_cache: dict = {}   # {ruta_comic: pygame.Surface}
miniatura_queue: list = []   # [(ruta, Surface)] listos para añadir al cache
miniatura_en_carga: set = set()  # rutas cuya carga está en proceso
MINIATURA_MAX = 30

def worker_miniatura(comic: dict, thumb_w: int, thumb_h: int):
    """Extrae solo la primera página y la escala como miniatura."""
    ruta = comic["ruta"]
    try:
        formato   = detectar_formato(ruta)
        img_bytes = None

        if formato == "zip":
            with zipfile.ZipFile(ruta, "r") as zf:
                nombres = sorted(
                    [n for n in zf.namelist() if _es_imagen(n) and not os.path.basename(n).startswith(".")],
                    key=_orden_pagina,
                )
                if nombres:
                    # Miniatura limitada: si la primera pagina pesa
                    # demasiado comprimida, no merece miniatura.
                    if zf.getinfo(nombres[0]).file_size <= comiccore.MAX_BYTES_MINIATURA:
                        img_bytes = zf.read(nombres[0])

        elif formato == "rar" and shutil.which("unrar"):
            # Para RAR usamos unrar directamente — más fiable que 7zr con RAR
            tmp = tempfile.mkdtemp(prefix="comicthumb_")
            try:
                subprocess.run(
                    ["unrar", "x", "-y", "-o+", "-inul", ruta, tmp + "/"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30
                )
                archivos = _recoger_imagenes(tmp)
                if archivos and os.path.getsize(archivos[0]) <= comiccore.MAX_BYTES_MINIATURA:
                    with open(archivos[0], "rb") as f:
                        img_bytes = f.read()
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

        else:
            # 7z para formato 7z y fallback general
            bin_7z = "7zr" if shutil.which("7zr") else "7z"
            tmp = tempfile.mkdtemp(prefix="comicthumb_")
            try:
                subprocess.run(
                    [bin_7z, "x", "-y", f"-o{tmp}", ruta],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30
                )
                archivos = _recoger_imagenes(tmp)
                if archivos and os.path.getsize(archivos[0]) <= comiccore.MAX_BYTES_MINIATURA:
                    with open(archivos[0], "rb") as f:
                        img_bytes = f.read()
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

        if img_bytes and len(img_bytes) <= comiccore.MAX_BYTES_MINIATURA:
            # Misma puerta de memoria que las paginas: una portada de
            # 40 MP no se decodifica entera para una miniatura.
            surf = _surface_from_bytes(img_bytes)
            if surf is None:
                return
            sw, sh = surf.get_size()
            ratio  = min(thumb_w / sw, thumb_h / sh)
            nuevo  = (int(sw * ratio), int(sh * ratio))
            surf   = pygame.transform.scale(surf, nuevo)
            miniatura_queue.append((ruta, surf))
    except Exception:
        pass
    finally:
        miniatura_en_carga.discard(ruta)

def solicitar_miniatura(comic: dict, thumb_w: int, thumb_h: int):
    ruta = comic["ruta"]
    if ruta in miniatura_cache or ruta in miniatura_en_carga:
        return
    miniatura_en_carga.add(ruta)
    threading.Thread(target=worker_miniatura, args=(comic, thumb_w, thumb_h), daemon=True).start()

# ---------------------------------------------------------------------------
# Telemetría batería
# ---------------------------------------------------------------------------
nivel_bateria = "??"

def leer_bateria() -> str:
    return smokcore.leer_bateria()

def worker_bateria():
    global nivel_bateria
    while True:
        nivel_bateria = leer_bateria()
        time.sleep(30)

# ---------------------------------------------------------------------------
# Utilidades render
# ---------------------------------------------------------------------------
def truncar(texto: str, n: int) -> str:
    return smokcore.truncar(texto, n)

def animar_texto(texto: str, ticks: int, n: int = 30) -> str:
    if len(texto) <= n: return texto
    t2  = texto + "        "
    off = (ticks // 10) % len(t2)
    return (t2[off:] + t2[:off])[:n]

def dibujar_scrollbar_h(screen, x, y, w, h, total, actual, color, bg):
    if total <= 1: return
    pygame.draw.rect(screen, bg, (x, y, w, h), border_radius=3)
    bw  = max(int(w / total), 8)
    pos = min(int(w * (actual / max(total - 1, 1))), w - bw)
    pygame.draw.rect(screen, color, (x + pos, y, bw, h), border_radius=3)

# ---------------------------------------------------------------------------
# Render: navegador
# ---------------------------------------------------------------------------
def render_browser(screen, font, font_small, font_tiny,
                   comics, idx_sel, scroll_off, max_vis,
                   WIDTH, HEIGHT, TEXT, MUTED, ACCENT, ticks, comics_dir):

    hud_h    = int(HEIGHT * 0.12)
    hud_y    = HEIGHT - hud_h
    start_y  = int(HEIGHT * 0.14)
    spacing  = int(HEIGHT * 0.09)

    # Zona miniatura a la derecha
    thumb_w  = int(WIDTH  * 0.28)
    thumb_h  = int(HEIGHT * 0.55)
    thumb_x  = WIDTH - thumb_w - int(WIDTH * 0.03)
    thumb_y  = start_y + int(HEIGHT * 0.05)

    # Lista ocupa el lado izquierdo
    lista_w  = WIDTH - thumb_w - int(WIDTH * 0.07)

    hora = datetime.now().strftime("%H:%M")
    txt_top = font_tiny.render(f"BAT: {nivel_bateria}  {hora}", True, MUTED)
    screen.blit(txt_top, (WIDTH - txt_top.get_width() - int(WIDTH*0.03), int(HEIGHT*0.025)))

    screen.blit(font.render("COMICPORT", True, ACCENT), (int(WIDTH*0.04), int(HEIGHT*0.03)))
    screen.blit(font_tiny.render(truncar(comics_dir, 40), True, MUTED),
                (int(WIDTH*0.04), int(HEIGHT*0.09)))

    pygame.draw.rect(screen, (22, 22, 28), (0, hud_y, WIDTH, hud_h))
    hints = [("[A]","Abrir"), ("[Arr/Aba]","Navegar"), ("[L1/R1]","+10")]
    hx = int(WIDTH*0.04)
    for btn, lbl in hints:
        tb = font_tiny.render(btn, True, ACCENT)
        tl = font_tiny.render(lbl, True, MUTED)
        screen.blit(tb, (hx, hud_y + int(hud_h*0.3)))
        screen.blit(tl, (hx + tb.get_width() + 4, hud_y + int(hud_h*0.3)))
        hx += tb.get_width() + tl.get_width() + int(WIDTH*0.04)

    cnt = font_tiny.render(f"{len(comics)} comics", True, MUTED)
    screen.blit(cnt, (WIDTH - cnt.get_width() - int(WIDTH*0.04), hud_y + int(hud_h*0.3)))

    if not comics:
        screen.blit(font_small.render("No se encontraron comics (.cbz / .cbr)", True, MUTED),
                    (int(WIDTH*0.04), start_y + int(HEIGHT*0.1)))
        screen.blit(font_tiny.render(f"Carpeta: {comics_dir}", True, (80,80,90)),
                    (int(WIDTH*0.04), start_y + int(HEIGHT*0.2)))
        return

    # Miniatura del comic seleccionado
    pygame.draw.rect(screen, (28, 28, 36), (thumb_x, thumb_y, thumb_w, thumb_h), border_radius=6)
    pygame.draw.rect(screen, (50, 50, 62), (thumb_x, thumb_y, thumb_w, thumb_h), 1, border_radius=6)

    if comics and idx_sel < len(comics):
        comic_sel = comics[idx_sel]
        if comic_sel["ruta"] in miniatura_cache:
            surf = miniatura_cache[comic_sel["ruta"]]
            sw, sh = surf.get_size()
            mx = thumb_x + (thumb_w - sw) // 2
            my = thumb_y + (thumb_h - sh) // 2
            screen.blit(surf, (mx, my))
        else:
            # Placeholder mientras carga
            tc = font_tiny.render("...", True, MUTED)
            screen.blit(tc, (thumb_x + (thumb_w - tc.get_width())//2,
                              thumb_y + (thumb_h - tc.get_height())//2))

    # Lista de comics
    max_chars = int(lista_w / (font_small.size("A")[0])) - 3
    for i_vis in range(max_vis):
        i_real = scroll_off + i_vis
        if i_real >= len(comics): break
        comic = comics[i_real]
        py    = start_y + i_vis * spacing
        sel   = (i_real == idx_sel)

        if sel:
            pygame.draw.rect(screen, (38, 38, 52),
                             (int(WIDTH*0.02), py-4, lista_w, spacing-2),
                             border_radius=4)
            pygame.draw.rect(screen, ACCENT,
                             (int(WIDTH*0.02), py-4, lista_w, spacing-2),
                             1, border_radius=4)

        c_txt  = ACCENT if sel else TEXT
        nombre = animar_texto(comic["nombre"], ticks, max_chars) if sel else truncar(comic["nombre"], max_chars)
        screen.blit(font_small.render(f"{'>' if sel else ' '} {nombre}", True, c_txt),
                    (int(WIDTH*0.04), py))

        # Badge formato real
        fmt          = detectar_formato(comic["ruta"])
        badge_labels = {"zip": "CBZ", "rar": "RAR", "7z": "7Z"}
        badge_colors = {"zip": (80,160,80), "rar": (160,80,80), "7z": (80,120,180)}
        blbl  = badge_labels.get(fmt, comic["ext"].upper().lstrip("."))
        bcol  = badge_colors.get(fmt, (120,120,120))
        tb    = font_tiny.render(f"[{blbl}]", True, bcol)
        bx_badge = lista_w - tb.get_width() - int(WIDTH*0.01)
        screen.blit(tb, (bx_badge, py + 2))

        # Página recordada
        if comic["ruta"] in memoria_paginas:
            pg = memoria_paginas[comic["ruta"]]
            tm = font_tiny.render(f"p.{pg+1}", True, (100,100,120))
            screen.blit(tm, (bx_badge - tm.get_width() - 6, py + 2))

    # Scrollbar lateral (dentro de zona lista)
    if len(comics) > max_vis:
        sb_x  = lista_w
        sb_h  = hud_y - start_y - 4
        ratio = max_vis / len(comics)
        bh    = max(int(sb_h * ratio), 16)
        by    = start_y + int((sb_h - bh) * (scroll_off / max(len(comics) - max_vis, 1)))
        pygame.draw.rect(screen, (40,40,50), (sb_x, start_y, int(WIDTH*0.01), sb_h), border_radius=3)
        pygame.draw.rect(screen, ACCENT,     (sb_x, by,      int(WIDTH*0.01), bh),   border_radius=3)

# ---------------------------------------------------------------------------
# Render: lector
# ---------------------------------------------------------------------------
def render_reader(screen, font, font_small, font_tiny,
                  pagina_surf, indice, total, nombre, zoom,
                  modo_manga, hud_visible, ticks, scroll_y, scroll_x,
                  WIDTH, HEIGHT, TEXT, MUTED, ACCENT):

    hud_h = int(HEIGHT * 0.11)

    if pagina_surf:
        sw, sh = pagina_surf.get_size()
        if zoom == ZOOM_FIT_WIDTH:
            x = (WIDTH - sw) // 2
            y = -scroll_y
        elif zoom == ZOOM_2X:
            # scroll en ambos ejes
            x = -scroll_x
            y = -scroll_y
        else:
            x = (WIDTH  - sw) // 2
            y = (HEIGHT - sh) // 2
        screen.blit(pagina_surf, (x, y))

        # Scrollbar vertical si la página es más alta que la pantalla
        if zoom in (ZOOM_FIT_WIDTH, ZOOM_2X) and sh > HEIGHT:
            ratio = HEIGHT / sh
            bar_h = max(int(HEIGHT * ratio), 20)
            bar_y = int((HEIGHT - bar_h) * (scroll_y / max(sh - HEIGHT, 1)))
            pygame.draw.rect(screen, (40,40,50), (WIDTH-8, 0, 6, HEIGHT), border_radius=3)
            pygame.draw.rect(screen, ACCENT,     (WIDTH-8, bar_y, 6, bar_h), border_radius=3)

        # Scrollbar horizontal en zoom 2x si la página es más ancha que la pantalla
        if zoom == ZOOM_2X and sw > WIDTH:
            ratio = WIDTH / sw
            bar_w = max(int(WIDTH * ratio), 20)
            bar_x = int((WIDTH - bar_w) * (scroll_x / max(sw - WIDTH, 1)))
            pygame.draw.rect(screen, (40,40,50), (0, HEIGHT-8, WIDTH, 6), border_radius=3)
            pygame.draw.rect(screen, ACCENT,     (bar_x, HEIGHT-8, bar_w, 6), border_radius=3)
    else:
        t = font_small.render("Cargando pagina...", True, ACCENT)
        screen.blit(t, ((WIDTH - t.get_width())//2, (HEIGHT - t.get_height())//2))

    if not hud_visible:
        return

    # HUD superior
    hud_top = pygame.Surface((WIDTH, hud_h), pygame.SRCALPHA)
    hud_top.fill((10, 10, 16, 200))
    screen.blit(hud_top, (0, 0))

    screen.blit(font_small.render(animar_texto(nombre, ticks, 35), True, TEXT),
                (int(WIDTH*0.04), int(hud_h*0.12)))

    hora = datetime.now().strftime("%H:%M")
    info = font_tiny.render(f"BAT: {nivel_bateria}  {hora}", True, MUTED)
    screen.blit(info, (WIDTH - info.get_width() - int(WIDTH*0.03), int(hud_h*0.12)))

    zoom_txt = font_tiny.render(f"[{ZOOM_LABELS[zoom]}]", True, ACCENT)
    screen.blit(zoom_txt, (int(WIDTH*0.04), int(hud_h*0.55)))

    if modo_manga:
        mt = font_tiny.render("[MANGA]", True, (255, 160, 60))
        screen.blit(mt, (int(WIDTH*0.04) + zoom_txt.get_width() + 10, int(hud_h*0.55)))

    # HUD inferior
    hud_bot = pygame.Surface((WIDTH, hud_h), pygame.SRCALPHA)
    hud_bot.fill((10, 10, 16, 200))
    screen.blit(hud_bot, (0, HEIGHT - hud_h))

    pg_txt = font_small.render(f"{indice+1} / {total}", True, TEXT)
    screen.blit(pg_txt, ((WIDTH - pg_txt.get_width())//2, HEIGHT - hud_h + int(hud_h*0.12)))

    bx = int(WIDTH*0.04)
    by = HEIGHT - hud_h + int(hud_h*0.55)
    dibujar_scrollbar_h(screen, bx, by, int(WIDTH*0.92), 6, total, indice, ACCENT, (40,40,50))

    if zoom == ZOOM_FIT_WIDTH:
        hints = "[Arr/Aba]Scroll  [Izq/Der]Pagina  [L1/R1]+10  [Y]Zoom  [Start]Manga  [X]HUD"
    elif zoom == ZOOM_2X:
        hints = "[Arr/Aba]ScrollV  [Izq/Der]ScrollH  [L1/R1]Pagina  [Y]Zoom  [X]HUD"
    else:
        hints = "[Izq/Der]Pagina  [L1/R1]+10  [Y]Zoom  [Start]Manga  [X]HUD"
    th = font_tiny.render(hints, True, MUTED)
    screen.blit(th, ((WIDTH - th.get_width())//2, HEIGHT - hud_h + int(hud_h*0.78)))

# ---------------------------------------------------------------------------
# BUCLE PRINCIPAL
# ---------------------------------------------------------------------------
def main():
    pygame.init()
    pygame.display.set_allow_screensaver(False)

    info   = pygame.display.Info()
    WIDTH  = info.current_w  if info.current_w  > 0 else 640
    HEIGHT = info.current_h if info.current_h > 0 else 480
    screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED)
    pygame.display.set_caption("ComicPort v1.4.0")

    font       = pygame.font.Font(None, int(HEIGHT * 0.060))
    font_small = pygame.font.Font(None, int(HEIGHT * 0.048))
    font_tiny  = pygame.font.Font(None, int(HEIGHT * 0.036))
    clock      = pygame.time.Clock()

    BG     = (10, 10, 14)
    TEXT   = (220, 220, 228)
    MUTED  = (100, 100, 115)
    ACCENT = (255, 160,  40)

    threading.Thread(target=worker_bateria, daemon=True).start()

    cfg        = cargar_config()
    comics_dir = cfg["comics_dir"]

    # Progreso de lectura persistente (progress.json atomico). Se
    # siembra la memoria de sesion para que el navegador muestre la
    # pagina guardada de cada comic sin abrirlo.
    progreso = comiccore.cargar_progreso(PROGRESS_PATH)
    ultimo_guardado = [0.0]  # throttle de escritura, ver guardar_progreso
    def guardar_progreso(forzar=False):
        if comic_actual is None:
            return
        ahora = time.time()
        if not forzar and ahora - ultimo_guardado[0] < 2.0:
            return
        ultimo_guardado[0] = ahora
        comiccore.guardar_pagina(progreso, PROGRESS_PATH,
                                 comic_actual["ruta"], indice_pagina)
    zoom       = cfg.get("zoom_default", ZOOM_FIT_WIDTH)
    if zoom not in ZOOM_MODES:
        zoom = ZOOM_FIT_WIDTH

    estado        = STATE_BROWSER
    comics        = escanear_comics(comics_dir)
    for _c in comics:
        _pg = comiccore.pagina_guardada(progreso, _c["ruta"])
        if _pg is not None:
            memoria_paginas[_c["ruta"]] = _pg
    idx_sel       = 0
    scroll_off    = 0
    spacing       = int(HEIGHT * 0.09)
    max_vis       = (HEIGHT - int(HEIGHT * 0.26)) // spacing

    comic_actual       = None
    indice_pagina      = 0
    pagina_surf        = None
    scroll_y           = 0
    scroll_x           = 0
    modo_manga         = False
    hud_visible        = True
    hud_forzado_oculto = False   # True = X lo ocultó, no reaparece solo
    hud_timer          = 0
    HUD_TIMEOUT        = 3000

    error_msg     = ""
    cooldown_ms   = 0
    ticks         = 0

    running = True
    while running:
        dt_ms = clock.tick(30)
        ticks += 1
        if cooldown_ms > 0: cooldown_ms -= dt_ms

        # Timer HUD — solo actúa si NO está en modo forzado oculto
        if not hud_forzado_oculto and hud_timer > 0:
            hud_timer -= dt_ms
            if hud_timer <= 0:
                hud_visible = False

        # Procesar cola de miniaturas descargadas
        while miniatura_queue:
            ruta_m, surf_m = miniatura_queue.pop(0)
            if len(miniatura_cache) >= MINIATURA_MAX:
                miniatura_cache.pop(next(iter(miniatura_cache)))
            miniatura_cache[ruta_m] = surf_m

        # Transición apertura
        if estado == STATE_LOADING:
            if open_state["status"] == "done":
                estado             = STATE_READER
                _guardada = comiccore.pagina_guardada(
                    progreso, comic_actual["ruta"], len(raw_pages))
                if _guardada is not None:
                    memoria_paginas[comic_actual["ruta"]] = _guardada
                indice_pagina      = min(memoria_paginas.get(comic_actual["ruta"], 0),
                                        len(raw_pages) - 1)
                pagina_surf        = obtener_pagina(indice_pagina, zoom, WIDTH, HEIGHT)
                lanzar_preload(indice_pagina, zoom, WIDTH, HEIGHT)
                hud_visible        = True
                hud_forzado_oculto = False
                hud_timer          = HUD_TIMEOUT
            elif open_state["status"] == "error":
                error_msg = open_state["error"]
                estado    = STATE_ERROR

        # ── Inputs ────────────────────────────────────────────────────────
        mover_x = mover_y = 0
        accion_aceptar = accion_volver = False
        accion_manga   = accion_hud   = False
        accion_zoom    = False
        salto          = 0

        try:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    k = event.key
                    if   k == pygame.K_ESCAPE:    running        = True
                    elif k == pygame.K_RETURN:    accion_aceptar = True
                    elif k == pygame.K_BACKSPACE:  accion_volver  = True
                    elif k == pygame.K_PAGEUP:     salto          =  10
                    elif k == pygame.K_PAGEDOWN:   salto          = -10
                    elif k == pygame.K_TAB:        accion_manga   = True
                    elif k == pygame.K_a:          accion_zoom    = True   # botón X físico
                    elif k == pygame.K_f:          accion_hud     = True   # botón Y físico
                    else: pass
        except Exception:
            pass

        try:
            keys = pygame.key.get_pressed()
            if keys[pygame.K_LEFT]:    mover_x = -1
            elif keys[pygame.K_RIGHT]: mover_x =  1
            if keys[pygame.K_UP]:      mover_y = -1
            elif keys[pygame.K_DOWN]:  mover_y =  1
        except Exception:
            pass

        hay_input = any([mover_x, mover_y, accion_aceptar, accion_volver,
                         salto, accion_manga, accion_zoom])
        # Solo reactivamos HUD con input si NO está forzado oculto
        if hay_input and not hud_forzado_oculto:
            hud_visible = True
            hud_timer   = HUD_TIMEOUT

        # ── Lógica ────────────────────────────────────────────────────────
        if estado == STATE_BROWSER:
            if mover_y != 0 and cooldown_ms <= 0:
                cooldown_ms = 140
                idx_sel     = (idx_sel + mover_y) % max(len(comics), 1)
                if idx_sel < scroll_off:
                    scroll_off = idx_sel
                elif idx_sel >= scroll_off + max_vis:
                    scroll_off = idx_sel - max_vis + 1

            # L1/R1: salto de 10 en la lista (el HUD ya lo anunciaba,
            # pero el navegador no lo atendia; solo el lector)
            if salto != 0 and comics and cooldown_ms <= 0:
                cooldown_ms = 180
                idx_sel = max(0, min(idx_sel + salto, len(comics) - 1))
                if idx_sel < scroll_off:
                    scroll_off = idx_sel
                elif idx_sel >= scroll_off + max_vis:
                    scroll_off = idx_sel - max_vis + 1

            # Solicitar miniatura del comic seleccionado
            if comics and idx_sel < len(comics):
                thumb_w = int(WIDTH  * 0.28)
                thumb_h = int(HEIGHT * 0.55)
                solicitar_miniatura(comics[idx_sel], thumb_w, thumb_h)

            if accion_aceptar and comics:
                comic_actual = comics[idx_sel]
                estado       = STATE_LOADING
                abrir_comic_async(comic_actual)

        elif estado == STATE_READER:
            total = len(raw_pages)
            paso  = 0

            altura_pagina = pagina_surf.get_height() if pagina_surf else HEIGHT
            ancho_pagina  = pagina_surf.get_width()  if pagina_surf else WIDTH
            max_scroll_y  = max(0, altura_pagina - HEIGHT)
            max_scroll_x  = max(0, ancho_pagina  - WIDTH)
            scroll_paso_y = int(HEIGHT * 0.25)
            scroll_paso_x = int(WIDTH  * 0.25)

            if zoom == ZOOM_FIT_WIDTH:
                # Arr/Aba → scroll vertical, Izq/Der → cambio página
                if mover_y != 0 and cooldown_ms <= 0:
                    cooldown_ms = 80
                    scroll_y = max(0, min(scroll_y + mover_y * scroll_paso_y, max_scroll_y))
                if mover_x != 0 and cooldown_ms <= 0:
                    cooldown_ms = 180
                    paso = mover_x if not modo_manga else -mover_x

            elif zoom == ZOOM_2X:
                # Arr/Aba → scroll vertical, Izq/Der → scroll horizontal
                # L1/R1 → cambio de página
                if mover_y != 0 and cooldown_ms <= 0:
                    cooldown_ms = 80
                    scroll_y = max(0, min(scroll_y + mover_y * scroll_paso_y, max_scroll_y))
                if mover_x != 0 and cooldown_ms <= 0:
                    cooldown_ms = 80
                    scroll_x = max(0, min(scroll_x + mover_x * scroll_paso_x, max_scroll_x))
                # En zoom 2x L1/R1 cambia página
                if salto != 0 and cooldown_ms <= 0:
                    cooldown_ms = 250
                    paso = (1 if salto > 0 else -1) if not modo_manga else (-1 if salto > 0 else 1)

            else:
                # fit_height / fit_screen → solo Izq/Der cambia página
                if mover_x != 0 and cooldown_ms <= 0:
                    cooldown_ms = 180
                    paso = mover_x if not modo_manga else -mover_x

            # Salto L1/R1 en modos no-2x
            if zoom != ZOOM_2X and salto != 0 and cooldown_ms <= 0:
                cooldown_ms = 250
                paso = salto if not modo_manga else -salto

            if paso != 0 and total > 0:
                nuevo = max(0, min(indice_pagina + paso, total - 1))
                if nuevo != indice_pagina:
                    indice_pagina = nuevo
                    scroll_y      = 0
                    scroll_x      = 0
                    pagina_surf   = obtener_pagina(indice_pagina, zoom, WIDTH, HEIGHT)
                    lanzar_preload(indice_pagina, zoom, WIDTH, HEIGHT)
                    memoria_paginas[comic_actual["ruta"]] = indice_pagina
                    guardar_progreso()  # atomico, con throttle de 2 s

            if accion_zoom:
                idx_z = ZOOM_MODES.index(zoom)
                zoom  = ZOOM_MODES[(idx_z + 1) % len(ZOOM_MODES)]
                scroll_y = 0
                scroll_x = 0
                render_cache.clear()
                pagina_surf = obtener_pagina(indice_pagina, zoom, WIDTH, HEIGHT)
                lanzar_preload(indice_pagina, zoom, WIDTH, HEIGHT)

            if accion_manga:
                modo_manga = not modo_manga

            if accion_hud:
                if hud_forzado_oculto:
                    # Estaba forzado oculto → reactivar con timer normal
                    hud_forzado_oculto = False
                    hud_visible        = True
                    hud_timer          = HUD_TIMEOUT
                elif hud_visible:
                    # Estaba visible → forzar oculto
                    hud_forzado_oculto = True
                    hud_visible        = False
                    hud_timer          = 0
                else:
                    # Estaba oculto por timer → reactivar con timer
                    hud_visible = True
                    hud_timer   = HUD_TIMEOUT

            if accion_volver:
                guardar_progreso(forzar=True)
                estado             = STATE_BROWSER
                pagina_surf        = None
                scroll_y           = 0
                scroll_x           = 0
                hud_forzado_oculto = False

        elif estado == STATE_ERROR:
            if accion_volver or accion_aceptar:
                estado    = STATE_BROWSER
                error_msg = ""

        # ── Render ────────────────────────────────────────────────────────
        screen.fill(BG)

        if estado == STATE_BROWSER:
            render_browser(screen, font, font_small, font_tiny,
                           comics, idx_sel, scroll_off, max_vis,
                           WIDTH, HEIGHT, TEXT, MUTED, ACCENT, ticks, comics_dir)

        elif estado == STATE_LOADING:
            puntos = "." * ((ticks // 10) % 4)
            screen.blit(font.render(f"Abriendo comic{puntos}", True, ACCENT),
                        (int(WIDTH*0.05), int(HEIGHT*0.38)))
            screen.blit(font_small.render(truncar(open_state.get("nombre",""), 38), True, MUTED),
                        (int(WIDTH*0.05), int(HEIGHT*0.38) + int(HEIGHT*0.1)))

        elif estado == STATE_READER:
            render_reader(screen, font, font_small, font_tiny,
                          pagina_surf, indice_pagina, len(raw_pages),
                          comic_actual["nombre"] if comic_actual else "",
                          zoom, modo_manga, hud_visible, ticks, scroll_y, scroll_x,
                          WIDTH, HEIGHT, TEXT, MUTED, ACCENT)

        elif estado == STATE_ERROR:
            lines = ["ComicPort - Error", ""] + error_msg.split("\n") + ["", "[A] o [B] para volver"]
            for i, l in enumerate(lines):
                c = ACCENT if i == 0 else TEXT
                screen.blit(font_small.render(l, True, c),
                            (int(WIDTH*0.07), int(HEIGHT*0.15) + i * int(HEIGHT*0.1)))

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stdout)
        pygame.quit()
        sys.exit(1)