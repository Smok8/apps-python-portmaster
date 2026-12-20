#!/usr/bin/env python3
"""
TubePort v1.4.0 - Cliente de YouTube online para PortMaster
Stack: pygame/SDL2, yt-dlp.pyz, mpv, async threads, gptokeyb.
Novedades v1.4.0 (ver COMO-SE-HIZO.md): envoltorio PortMaster
(port.json v4, portada, launcher defensivo con log), nucleo comun
smokcore.py, miniaturas con tope de descarga de 512 KB y
autoactualizacion segura de yt-dlp en hilo (ytdlp_updater.py):
chequeo cada >7 dias, SHA-256 verificado, backup .bak y rollback.
Escribe solo yt-dlp.pyz/.bak y yt-dlp-update.json; el resto sigue
zero-write. Tecla u (boton L2) en la lista fuerza la actualizacion.
"""

import os
import sys
import subprocess
import threading
import time
import json
import socket
import urllib.request
import io
from datetime import datetime

# ---------------------------------------------------------------------------
# Entorno SDL / PortMaster
# ---------------------------------------------------------------------------
os.environ["SDL_VIDEO_ALLOW_SCREENSAVER"]          = "0"
os.environ["SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS"]     = "0"
os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "0"
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

import pygame

# ---------------------------------------------------------------------------
# Rutas y Config
# ---------------------------------------------------------------------------
APP_DIR     = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)
import smokcore
import ytdlp_updater
YTDLP_PATH  = os.path.join(APP_DIR, "yt-dlp.pyz")
MPV_CONF    = os.path.join(APP_DIR, "mpv_input.conf")
MPV_SOCKET  = "/tmp/tubeport_mpv.sock"
FORMATO_VID = "best[height<=480]"
NUM_RESULTADOS = 30

# ---------------------------------------------------------------------------
# Estados de la UI
# ---------------------------------------------------------------------------
STATE_KEYBOARD = "KEYBOARD"
STATE_RESULTS  = "RESULTS"
STATE_PLAYING  = "PLAYING"

# ---------------------------------------------------------------------------
# Teclado virtual
# ---------------------------------------------------------------------------
KEYBOARD_CHARS = [
    list("QWERTYUIOP"),
    list("ASDFGHJKL"),
    list("ZXCVBNM"),
    ["<DEL>", "SPACE", "OK"],
]

# ---------------------------------------------------------------------------
# Batería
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
# Workers Asíncronos (Búsqueda y Resolución)
# ---------------------------------------------------------------------------
search_state = {"status": "idle", "data": [], "error": ""}
play_state   = {"status": "idle", "url_stream": "", "video_id": "", "error": "", "titulo": ""}

def worker_busqueda(query: str):
    search_state["status"] = "loading"
    search_state["data"]   = []
    search_state["error"]  = ""
    try:
        # Extraer los 15 primeros resultados en JSON
        cmd = [
            "python3", YTDLP_PATH,
            "--no-cache-dir", "--dump-json", "--no-playlist", "--flat-playlist",
            f"ytsearch{NUM_RESULTADOS}:{query}"
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        
        resultados = []
        if r.returncode == 0 and r.stdout:
            for linea in r.stdout.strip().splitlines():
                try:
                    data = json.loads(linea)
                    if data.get("id"):
                        duracion_str = data.get("duration_string", "")
                        if not duracion_str and data.get("duration"):
                            m, s = divmod(int(data["duration"]), 60)
                            duracion_str = f"{m}:{s:02d}"
                            
                        resultados.append({
                            "id": data["id"],
                            "title": data.get("title", "Sin titulo"),
                            "channel": data.get("uploader", "Desconocido"),
                            "duration": duracion_str,
                            "thumbnail": f"https://i.ytimg.com/vi/{data['id']}/hqdefault.jpg",
                        })
                except Exception:
                    continue

        if not resultados and r.returncode != 0:
            err_txt = (r.stderr or "").strip().splitlines()
            search_state["error"] = err_txt[-1] if err_txt else "Fallo al buscar (revisa la conexion)"
            search_state["status"] = "error"
            return

        search_state["data"]   = resultados
        search_state["status"] = "done"
    except subprocess.TimeoutExpired:
        search_state["error"]  = "Timeout: revisa tu conexion a internet"
        search_state["status"] = "error"
    except Exception as e:
        search_state["error"]  = str(e)
        search_state["status"] = "error"

def iniciar_busqueda(query: str):
    threading.Thread(target=worker_busqueda, args=(query,), daemon=True).start()


def worker_resolver_stream(video_id: str):
    play_state["status"]   = "resolving"
    play_state["video_id"] = video_id
    play_state["error"]    = ""
    try:
        url_youtube = f"https://www.youtube.com/watch?v={video_id}"
        cmd = [
            "python3", YTDLP_PATH,
            "--no-cache-dir", "-g", "-f", FORMATO_VID, url_youtube
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        
        if r.returncode == 0 and r.stdout.strip():
            play_state["url_stream"] = r.stdout.strip().splitlines()[-1]
            play_state["status"]     = "ready"
        else:
            err_txt = (r.stderr or "").strip().splitlines()
            play_state["error"]  = err_txt[-1] if err_txt else "No se pudo obtener el stream directo."
            play_state["status"] = "error"
    except subprocess.TimeoutExpired:
        play_state["error"]  = "Timeout: revisa tu conexion a internet"
        play_state["status"] = "error"
    except Exception as e:
        play_state["error"]  = str(e)
        play_state["status"] = "error"

def iniciar_resolucion(video_id: str, titulo: str = ""):
    play_state["titulo"] = titulo
    threading.Thread(target=worker_resolver_stream, args=(video_id,), daemon=True).start()

# ---------------------------------------------------------------------------
# Cache de miniaturas (RAM, patrón FIFO - Zero-Write)
# ---------------------------------------------------------------------------
thumb_cache   = {}   # video_id -> pygame.Surface
thumb_queue   = []   # cola de (video_id, Surface) pendientes de insertar
thumb_pedidos = set()  # video_ids ya en proceso de descarga (evita duplicados)
thumb_fallidos = set()  # video_ids que fallaron - no se reintentan (evita spam de red)
MAX_THUMB_CACHE = 24
THUMB_SIZE = (96, 72)
_thumb_debug_logueado = False  # solo logueamos el primer error a fondo, para no inundar stdout

def worker_descargar_thumb(video_id: str, url: str):
    global _thumb_debug_logueado
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            # Tope duro: una miniatura no debe pasar de 512 KB en RAM
            # (antes resp.read() entero, sin limite).
            raw = smokcore.limited_read(resp, 512 * 1024)
            if raw is None:
                return  # miniatura >512 KB: descartada

        buf = io.BytesIO(raw)
        # namehint fuerza a SDL_image a usar el decodificador JPG/PNG correcto
        # en vez de adivinar por cabecera (en builds recortadas de buildroot
        # esto a veces es necesario para que cargue bien).
        ext = ".png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else ".jpg"
        try:
            surf = pygame.image.load(buf, f"thumb{ext}")
        except Exception:
            buf.seek(0)
            surf = pygame.image.load(buf)  # fallback: dejar que pygame adivine

        try:
            surf = pygame.transform.smoothscale(surf.convert(), THUMB_SIZE)
        except Exception:
            surf = pygame.transform.smoothscale(surf, THUMB_SIZE)  # sin convert(), por si el display no esta activo
        thumb_queue.append((video_id, surf))
    except Exception as e:
        thumb_fallidos.add(video_id)
        if not _thumb_debug_logueado:
            # Log puntual a stdout (no a SD - respeta Zero-Write) para poder
            # diagnosticar por journal/consola si las miniaturas siguen sin
            # cargar (p.ej. "No file 'jpg' found", "Unable to decode...")
            print(f"[TubePort] Thumbnail fallo (diagnostico unico): {e}", flush=True)
            _thumb_debug_logueado = True
    finally:
        thumb_pedidos.discard(video_id)

def pedir_thumbnail(video_id: str, url: str):
    if not url or video_id in thumb_cache or video_id in thumb_pedidos or video_id in thumb_fallidos:
        return
    thumb_pedidos.add(video_id)
    threading.Thread(target=worker_descargar_thumb, args=(video_id, url), daemon=True).start()

def procesar_cola_thumbs():
    """Llamar una vez por frame desde el bucle principal."""
    while thumb_queue:
        vid, surf = thumb_queue.pop(0)
        if len(thumb_cache) >= MAX_THUMB_CACHE:
            thumb_cache.pop(next(iter(thumb_cache)))
        thumb_cache[vid] = surf

# ---------------------------------------------------------------------------
# Control de mpv vía IPC (socket UNIX) - reproducción no bloqueante
# ---------------------------------------------------------------------------
def escribir_mpv_input_conf():
    """Genera el input.conf de mpv una sola vez. Define EXACTAMENTE las teclas
    que mpv debe entender durante la reproducción, evitando sus keybinds
    por defecto (causa de que B reseteara velocidad en vez de salir, etc).

    Mapeo resultante con los botones fisicos del mando (via tubeport.gptk):
      A (fisico) -> pausa/play
      B (fisico) -> salir del video
      X (fisico) -> salir del video (redundante, por si acaso)
      L1/R1      -> velocidad -/+
      D-pad      -> seek (izq/der 5s, arr/abj 30s)

    El feedback visual (barra de progreso, tiempo, pausa) lo da el OSD
    NATIVO de mpv con osd-bar, que se muestra automaticamente en cada
    seek/pausa/cambio de velocidad sin que pygame tenga que pintar nada
    encima (pygame no puede compartir el framebuffer DRM con mpv)."""
    # Traduccion fisico -> SDL key (segun tubeport.gptk):
    #   boton A fisico -> BS (backspace)  -> lo usamos para pausa
    #   boton B fisico -> ENTER           -> lo usamos para salir (quit)
    #   boton X fisico -> tecla "a"       -> tambien salir (redundante, comodo)
    #   boton Y fisico -> tecla "f"       -> reservado, sin uso en el player
    #   L1 fisico -> PGDWN, R1 fisico -> PGUP (via gptokeyb)
    #
    # show-progress encadenado tras cada accion: con solo --osd-bar, mpv
    # pinta la barra pero SIN el texto de tiempo (00:15 / 03:42). show-progress
    # fuerza el OSD completo (barra + tiempo) durante --osd-duration tras
    # cualquier pulsacion, que es el comportamiento que buscamos.
    contenido = (
        "RIGHT seek  5; show-progress\n"
        "LEFT  seek -5; show-progress\n"
        "UP    seek  30; show-progress\n"
        "DOWN  seek -30; show-progress\n"
        "BS    cycle pause; show-progress\n"
        "SPACE cycle pause; show-progress\n"
        "PGUP  add speed  0.25; show-progress\n"
        "PGDWN add speed -0.25; show-progress\n"
        "ENTER quit\n"
        "a     quit\n"
        "q     quit\n"
        "ESC   quit\n"
    )
    try:
        with open(MPV_CONF, "w") as f:
            f.write(contenido)
    except Exception:
        pass


mpv_proc = None

def _mpv_ipc_send(cmd: dict, timeout=0.4):
    """Envía un comando JSON al socket IPC de mpv y devuelve la respuesta (o None)."""
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect(MPV_SOCKET)
        s.sendall((json.dumps(cmd) + "\n").encode())
        resp = s.recv(4096).decode(errors="ignore")
        s.close()
        for linea in resp.strip().splitlines():
            try:
                data = json.loads(linea)
                if "error" in data:
                    return data
            except Exception:
                continue
        return None
    except Exception:
        return None

def mpv_get_propiedad(prop: str):
    r = _mpv_ipc_send({"command": ["get_property", prop]})
    if r and r.get("error") == "success":
        return r.get("data")
    return None

def lanzar_mpv_async(url: str):
    """Lanza mpv en background (Popen, NO bloqueante) con IPC habilitado."""
    global mpv_proc
    escribir_mpv_input_conf()
    try:
        if os.path.exists(MPV_SOCKET):
            os.remove(MPV_SOCKET)
    except Exception:
        pass

    try:
        mpv_proc = subprocess.Popen(
            [
                "mpv", "--fs", "--hwdec=auto", "--really-quiet",
                "--osd-level=1", "--osd-bar", "--osd-duration=2000",
                "--osd-font-size=28",
                f"--input-conf={MPV_CONF}",
                f"--input-ipc-server={MPV_SOCKET}",
                url
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return True
    except Exception:
        return False

def mpv_sigue_vivo() -> bool:
    return mpv_proc is not None and mpv_proc.poll() is None

# ---------------------------------------------------------------------------
# Utilidades de Render
# ---------------------------------------------------------------------------
def truncar(texto: str, n: int) -> str:
    return smokcore.truncar(texto, n)

def animar_texto(texto: str, ticks: int, n: int = 30) -> str:
    """Texto deslizante (marquee) para titulos largos en la fila seleccionada.
    Patron estandar ya usado en NaviPort/RadioPort/ComicPort."""
    if len(texto) <= n:
        return texto
    t2  = texto + "     "
    off = (ticks // 90) % len(t2)
    return (t2[off:] + t2[:off])[:n]

def render_teclado(screen, font_small, font_tiny, query, kb_row, kb_col,
                   WIDTH, HEIGHT, ACCENT, TEXT, MUTED):
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 10, 16, 230))
    screen.blit(overlay, (0, 0))

    tq = font_small.render(f"> {query}_", True, ACCENT)
    screen.blit(tq, (int(WIDTH*0.05), int(HEIGHT*0.08)))

    hint_kb = font_tiny.render("[A]Elegir letra  [B]Borrar  [X]Cancelar", True, (70,70,85))
    screen.blit(hint_kb, (int(WIDTH*0.05), int(HEIGHT*0.14)))

    cell_w = int(WIDTH * 0.09)
    cell_h = int(HEIGHT * 0.11)
    pad    = 4
    sy     = int(HEIGHT * 0.22)

    for r, row in enumerate(KEYBOARD_CHARS):
        row_w  = len(row) * (cell_w + pad)
        sx     = (WIDTH - row_w) // 2
        for c, ch in enumerate(row):
            x   = sx + c * (cell_w + pad)
            y   = sy + r * (cell_h + pad)
            sel = (r == kb_row and c == kb_col)
            pygame.draw.rect(screen, ACCENT if sel else (45,45,55), (x, y, cell_w, cell_h), border_radius=4)
            lbl = font_tiny.render(ch, True, (10,10,16) if sel else MUTED)
            screen.blit(lbl, (x+(cell_w-lbl.get_width())//2, y+(cell_h-lbl.get_height())//2))

def render_lista(screen, font, font_small, font_tiny,
                 videos, idx_sel, scroll_off, max_vis, spacing,
                 WIDTH, HEIGHT, TEXT, MUTED, ACCENT,
                 cargando=False, resolviendo=False, mensaje_error="",
                 mensaje_estado=""):

    start_y = int(HEIGHT * 0.12)
    
    # Cabecera
    hora = datetime.now().strftime("%H:%M")
    screen.blit(font_tiny.render(f"BAT: {nivel_bateria}  {hora}", True, MUTED),
                (WIDTH - font_tiny.size(f"BAT: {nivel_bateria}  {hora}")[0] - int(WIDTH*0.03),
                 int(HEIGHT*0.025)))
    screen.blit(font.render("TUBEPORT", True, ACCENT), (int(WIDTH*0.04), int(HEIGHT*0.03)))

    if cargando:
        puntos = "." * ((pygame.time.get_ticks() // 300) % 4)
        t = font_small.render(f"Buscando en YouTube{puntos}", True, ACCENT)
        screen.blit(t, (int(WIDTH*0.04), start_y + int(HEIGHT*0.15)))
        return

    if resolviendo:
        puntos = "." * ((pygame.time.get_ticks() // 300) % 4)
        t = font_small.render(f"Resolviendo stream de video{puntos}", True, ACCENT)
        screen.blit(t, (int(WIDTH*0.04), start_y + int(HEIGHT*0.15)))
        t2 = font_tiny.render("Por favor espera, esto puede tardar unos segundos...", True, MUTED)
        screen.blit(t2, (int(WIDTH*0.04), start_y + int(HEIGHT*0.25)))
        return

    if not videos:
        if mensaje_error:
            t1 = font_small.render(mensaje_error, True, (220, 90, 90))
            screen.blit(t1, (int(WIDTH*0.04), start_y + int(HEIGHT*0.1)))
            t2 = font_tiny.render("Pulsa X para intentar otra busqueda", True, MUTED)
            screen.blit(t2, (int(WIDTH*0.04), start_y + int(HEIGHT*0.18)))
        else:
            screen.blit(font_small.render("Pulsa X para buscar", True, MUTED),
                        (int(WIDTH*0.04), start_y + int(HEIGHT*0.1)))
        return

    # Lista de resultados
    thumb_w = int(WIDTH * 0.12)
    text_x  = int(WIDTH*0.04) + thumb_w + int(WIDTH*0.02)

    for i_vis in range(max_vis):
        i_real = scroll_off + i_vis
        if i_real >= len(videos): break
        vid = videos[i_real]
        py  = start_y + i_vis * spacing
        sel = (i_real == idx_sel)

        if sel:
            pygame.draw.rect(screen, (38,38,52),
                             (int(WIDTH*0.02), py-3, WIDTH-int(WIDTH*0.04), spacing-2),
                             border_radius=4)
            pygame.draw.rect(screen, ACCENT,
                             (int(WIDTH*0.02), py-3, WIDTH-int(WIDTH*0.04), spacing-2),
                             1, border_radius=4)

        pref   = "> " if sel else "  "
        c_txt  = ACCENT if sel else TEXT

        # Miniatura (si está en cache) o placeholder + petición de descarga
        thumb_h = spacing - 8
        thumb_surf = thumb_cache.get(vid["id"])
        tx, ty = int(WIDTH*0.025), py - 1
        if thumb_surf:
            ts = pygame.transform.smoothscale(thumb_surf, (thumb_w, thumb_h))
            screen.blit(ts, (tx, ty))
        else:
            pygame.draw.rect(screen, (30,30,40), (tx, ty, thumb_w, thumb_h), border_radius=3)
            pedir_thumbnail(vid["id"], vid.get("thumbnail", ""))

        # Titulo: ancho disponible calculado dinamicamente (no caracteres fijos)
        # para aprovechar bien el espacio que deja la miniatura en cualquier
        # resolucion. La fila seleccionada usa marquee si no cabe entera.
        avail_w = WIDTH - text_x - int(WIDTH * 0.03)
        titulo_raw = f"{pref}{vid['title']}"

        if sel:
            # Estimar cuantos caracteres caben de media y animar con ese ancho
            ancho_medio_char = max(font_small.size("M")[0] * 0.6, 1)
            n_chars = max(int(avail_w / ancho_medio_char), 10)
            ticks = pygame.time.get_ticks()
            titulo_mostrar = f"{pref}{animar_texto(vid['title'], ticks, n_chars)}"
        else:
            # Filas no seleccionadas: recorte simple, sin animar (ahorra CPU)
            titulo_mostrar = titulo_raw
            while font_small.size(titulo_mostrar)[0] > avail_w and len(titulo_mostrar) > 4:
                titulo_mostrar = titulo_mostrar[:-4] + "..."

        screen.blit(font_small.render(titulo_mostrar, True, c_txt), (text_x, py))

        # Subtitulo (Canal | Duracion) - tambien ajustado al ancho disponible
        meta_txt = f"{vid['channel']}  |  {vid['duration']}"
        while font_tiny.size(meta_txt)[0] > avail_w and len(meta_txt) > 4:
            meta_txt = meta_txt[:-4] + "..."
        screen.blit(font_tiny.render(meta_txt, True, MUTED),
                    (text_x, py + int(spacing*0.55)))

    # Scrollbar
    if len(videos) > max_vis:
        sb_h  = HEIGHT - start_y - int(HEIGHT * 0.1)
        ratio = max_vis / len(videos)
        bh    = max(int(sb_h * ratio), 16)
        by    = start_y + int((sb_h - bh) * (scroll_off / max(len(videos) - max_vis, 1)))
        sbx   = WIDTH - int(WIDTH*0.015)
        pygame.draw.rect(screen, (40,40,50), (sbx, start_y, int(WIDTH*0.01), sb_h), border_radius=3)
        pygame.draw.rect(screen, ACCENT,     (sbx, by,      int(WIDTH*0.01), bh),   border_radius=3)

    # Mensaje de estado (p. ej. actualizacion de yt-dlp), si lo hay
    if mensaje_estado:
        t = font_tiny.render(truncar(mensaje_estado, 64), True, ACCENT)
        screen.blit(t, ((WIDTH - t.get_width())//2, HEIGHT - int(HEIGHT*0.115)))

    # Hints inferiores
    hints = font_tiny.render("[A]Reproducir  [X]Nueva busqueda  [L2]yt-dlp  [B]Salir", True, (70,70,85))
    screen.blit(hints, ((WIDTH - hints.get_width())//2, HEIGHT - int(HEIGHT*0.06)))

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
    pygame.display.set_caption("TubePort v1.4.0")

    font       = pygame.font.Font(None, int(HEIGHT * 0.060))
    font_small = pygame.font.Font(None, int(HEIGHT * 0.048))
    font_tiny  = pygame.font.Font(None, int(HEIGHT * 0.036))
    clock      = pygame.time.Clock()

    BG      = (12, 12, 18)
    TEXT    = (220, 220, 228)
    MUTED   = (100, 100, 115)
    ACCENT  = (220, 30, 30)   # Rojo YouTube

    threading.Thread(target=worker_bateria, daemon=True).start()

    # Autoactualizacion de yt-dlp en hilo: nunca bloquea el arranque
    # ni rompe el modo offline. Solo chequea si han pasado >7 dias
    # (marca yt-dlp-update.json) o si falta yt-dlp.pyz. Se puede
    # desactivar con TUBEPORT_NO_UPDATE=1 en el launcher.
    update_state = {"mensaje": "", "hasta": 0}
    def _al_actualizar(resultado):
        # Se ejecuta en el hilo del actualizador: solo anotar, no pintar.
        if resultado["status"] == "updated":
            update_state["mensaje"] = f"yt-dlp actualizado a {resultado['version']}"
        elif resultado["status"] == "sin-cambios":
            update_state["mensaje"] = "yt-dlp ya esta al dia"
        elif resultado["status"] == "error":
            update_state["mensaje"] = "No se pudo actualizar yt-dlp (se sigue con el actual)"
        else:
            return
        update_state["hasta"] = pygame.time.get_ticks() + 6000
    if os.environ.get("TUBEPORT_NO_UPDATE") != "1":
        ytdlp_updater.actualizar_en_hilo(APP_DIR, callback=_al_actualizar)

    # Variables de estado
    estado         = STATE_KEYBOARD
    resultados     = []
    query_busqueda = ""
    kb_row, kb_col = 0, 0
    idx_sel        = 0
    scroll_off     = 0
    cooldown_ms    = 0
    tiempo_dir_pulsada = 0
    spacing        = int(HEIGHT * 0.12)
    max_vis        = (HEIGHT - int(HEIGHT*0.14) - int(HEIGHT*0.08)) // spacing
    mensaje_error  = ""

    running = True
    while running:
        dt_ms = clock.tick(30)
        if cooldown_ms > 0: cooldown_ms -= dt_ms

        # ── Sincronización Workers ────────────────────────────────────────
        if search_state["status"] == "done":
            resultados = search_state["data"]
            estado     = STATE_RESULTS
            if not resultados:
                mensaje_error = "Sin resultados. Prueba otra busqueda."
            search_state["status"] = "idle"  # Reset

        if search_state["status"] == "error":
            mensaje_error = f"Error de busqueda: {search_state['error'][:80]}"
            estado = STATE_RESULTS
            search_state["status"] = "idle"

        if play_state["status"] == "ready":
            # Ceder el DRM master: pygame y mpv no pueden pintar a la vez en
            # este hardware (sin compositor). Cerramos solo el display (no
            # todo pygame.init) y lo reabrimos cuando mpv termine.
            pygame.display.quit()
            ok = lanzar_mpv_async(play_state["url_stream"])
            play_state["status"] = "idle"
            if ok:
                estado = STATE_PLAYING
            else:
                pygame.display.init()
                screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED)
                mensaje_error = "No se pudo iniciar mpv."
                estado = STATE_RESULTS

        if play_state["status"] == "error":
            mensaje_error = f"No se pudo reproducir: {play_state['error'][:80]}"
            play_state["status"] = "idle"
            estado = STATE_RESULTS

        # ── Estado: Reproduciendo (mpv corre a pantalla completa via DRM) ──
        # IMPORTANTE: mpv pinta directamente sobre DRM/KMS sin compositor.
        # pygame cedio el display antes de lanzar mpv (arriba), asi que no
        # hay conflicto de "DRM master". El progreso/tiempo durante la
        # reproduccion lo da el OSD NATIVO de mpv (--osd-bar), no pygame.
        if estado == STATE_PLAYING:
            if not mpv_sigue_vivo():
                # mpv se cerro solo (tecla quit, fin del video, error...)
                # Recuperar el display de pygame antes de seguir.
                pygame.display.init()
                pygame.display.set_allow_screensaver(False)
                screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED)
                estado = STATE_RESULTS
            else:
                pass  # clock.tick(30) al inicio del while ya regula el ritmo
            continue  # saltar el resto del bucle (logica de menus/render normal)

        # ── Inputs ────────────────────────────────────────────────────────
        # Mapeo fisico (via .gptk):
        #   A -> K_RETURN   (confirmar / reproducir / elegir letra)
        #   B -> K_BACKSPACE (volver / borrar caracter / salir)
        #   X -> K_a        (nueva busqueda)
        #   Y -> K_f        (favorito - reservado para futuro)
        #   START -> K_SPACE (menu - reservado para futuro)
        mover_y = mover_x = 0
        accion_aceptar = accion_volver = accion_nueva_busqueda = False
        accion_actualizar = False

        try:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    k = event.key
                    if   k == pygame.K_ESCAPE:    running = True   # NO False - gptokeyb gestiona el cierre real
                    elif k == pygame.K_RETURN:    accion_aceptar = True
                    elif k == pygame.K_BACKSPACE: accion_volver  = True
                    elif k == pygame.K_a:         accion_nueva_busqueda = True
                    elif k == pygame.K_u:         accion_actualizar = True  # L2 via gptk
                    else: pass   # OBLIGATORIO - evita congelacion con teclas no mapeadas
        except Exception:
            pass

        try:
            keys = pygame.key.get_pressed()
            if keys[pygame.K_UP]:      mover_y = -1
            elif keys[pygame.K_DOWN]:  mover_y =  1
            if keys[pygame.K_LEFT]:    mover_x = -1
            elif keys[pygame.K_RIGHT]: mover_x =  1
        except Exception:
            pass

        # ── Lógica Global ─────────────────────────────────────────────────
        if accion_nueva_busqueda and estado == STATE_RESULTS and play_state["status"] == "idle":
            estado         = STATE_KEYBOARD
            query_busqueda = ""
            kb_row, kb_col = 0, 0
            mensaje_error  = ""
            accion_nueva_busqueda = False   # consumir el evento: evita que el mismo frame lo vuelva a leer el bloque KEYBOARD

        # ── Estado: Teclado ───────────────────────────────────────────────
        if estado == STATE_KEYBOARD:
            if (mover_y != 0 or mover_x != 0) and cooldown_ms <= 0:
                tiempo_dir_pulsada += dt_ms
                delay = 90 if tiempo_dir_pulsada > 500 else 160
                cooldown_ms = delay
                if mover_y != 0:
                    kb_row = (kb_row + mover_y) % len(KEYBOARD_CHARS)
                    kb_col = min(kb_col, len(KEYBOARD_CHARS[kb_row]) - 1)
                if mover_x != 0:
                    kb_col = (kb_col + mover_x) % len(KEYBOARD_CHARS[kb_row])
            elif mover_y == 0 and mover_x == 0:
                tiempo_dir_pulsada = 0

            if accion_aceptar:
                ch = KEYBOARD_CHARS[kb_row][kb_col]
                if ch == "<DEL>":
                    query_busqueda = query_busqueda[:-1]
                elif ch == "SPACE":
                    query_busqueda += " "
                elif ch == "OK":
                    if query_busqueda.strip():
                        mensaje_error = ""
                        iniciar_busqueda(query_busqueda.strip())
                        estado     = STATE_RESULTS
                        idx_sel    = 0
                        scroll_off = 0
                else:
                    query_busqueda += ch.lower()

            # B = borrar ultimo caracter (accion rapida, sin navegar a <DEL>)
            if accion_volver:
                query_busqueda = query_busqueda[:-1]

            # X = cancelar y volver (a resultados si los hay, si no, salir)
            if accion_nueva_busqueda:
                if resultados:
                    estado = STATE_RESULTS
                else:
                    running = True   # NO False - gptokeyb gestiona el cierre real

            mover_y = mover_x = 0

        # ── Estado: Resultados ────────────────────────────────────────────
        elif estado == STATE_RESULTS and play_state["status"] == "idle":
            if mover_y != 0 and cooldown_ms <= 0:
                tiempo_dir_pulsada += dt_ms
                cooldown_ms = 90 if tiempo_dir_pulsada > 500 else 160
                if resultados:
                    idx_sel = (idx_sel + mover_y) % len(resultados)
                    if idx_sel < scroll_off:
                        scroll_off = idx_sel
                    elif idx_sel >= scroll_off + max_vis:
                        scroll_off = idx_sel - max_vis + 1
            elif mover_y == 0:
                tiempo_dir_pulsada = 0

            if accion_aceptar and resultados:
                mensaje_error = ""
                vid = resultados[idx_sel]
                iniciar_resolucion(vid["id"], vid.get("title", ""))

            if accion_volver:
                running = True   # NO False - gptokeyb gestiona el cierre real

            # L2 / tecla u: actualizar yt-dlp ahora, en hilo, sin salir
            # de la lista. Si ya hay una actualizacion en curso, el
            # actualizador devuelve None y no se duplica.
            if accion_actualizar:
                hilo = ytdlp_updater.actualizar_en_hilo(
                    APP_DIR, forzar=True, callback=_al_actualizar)
                update_state["mensaje"] = (
                    "Actualizando yt-dlp..." if hilo else
                    "Actualizacion de yt-dlp ya en curso")
                update_state["hasta"] = pygame.time.get_ticks() + 6000

        # ════════════════════════════════════════════════════════════════
        # RENDER
        # ════════════════════════════════════════════════════════════════
        procesar_cola_thumbs()

        if pygame.display.get_init():
            screen.fill(BG)

            if estado == STATE_KEYBOARD:
                render_lista(screen, font, font_small, font_tiny,
                             resultados, idx_sel, scroll_off, max_vis, spacing,
                             WIDTH, HEIGHT, TEXT, MUTED, ACCENT,
                             mensaje_error=mensaje_error)
                render_teclado(screen, font_small, font_tiny,
                               query_busqueda, kb_row, kb_col,
                               WIDTH, HEIGHT, ACCENT, TEXT, MUTED)

            elif estado == STATE_RESULTS:
                is_searching = (search_state["status"] == "loading")
                is_resolving = (play_state["status"] == "resolving")
                
                render_lista(screen, font, font_small, font_tiny,
                             resultados, idx_sel, scroll_off, max_vis, spacing,
                             WIDTH, HEIGHT, TEXT, MUTED, ACCENT,
                             cargando=is_searching, resolviendo=is_resolving,
                             mensaje_error=mensaje_error,
                             mensaje_estado=(update_state["mensaje"]
                                             if pygame.time.get_ticks() < update_state["hasta"]
                                             else ""))

            pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc(file=sys.stdout)
        pygame.quit()
        sys.exit(1)