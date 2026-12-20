"""
RadioPort v1.2.0 - Cliente de radio online para PortMaster
Mismo stack que NaviPort: pygame/SDL2, mpv IPC, async threads, gptokeyb.

Cambios v1.2.0 (copia mejorada, sin publicar):
  - Favoritas separadas en favorites.json con escritura atómica y copia
    .bak; stations.json queda como lista de serie intacta. Migración
    automática desde stations.json la primera vez, sin perder favoritas.
  - Reintento automático del stream si mpv muere (3 intentos con espera).
  - Utilidades comunes en smokcore.py (batería, truncar, JSON atómico,
    lectura HTTP con tope).

Cambios v1.1.0:
  - Eliminada la pestaña redundante de "Búsqueda".
  - Flujo directo: Select (desde cualquier lado) -> Teclado -> Pestaña Resultados.
"""

import sys
import os
import json
import socket
import subprocess
import threading
import time
import urllib.request
import urllib.parse
import io
import pygame
from datetime import datetime

from smokcore import atomic_write_json, read_json, truncar, leer_bateria, limited_read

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
BASE_DIR       = os.path.dirname(os.path.abspath(__file__))
# stations.json: emisoras de serie, SOLO lectura (no se reescribe nunca,
# así actualizar el paquete no pisa las favoritas del usuario).
STATIONS_PATH  = os.path.join(BASE_DIR, "stations.json")
# favorites.json: favoritas del usuario, escritura atómica + .bak.
FAVORITES_PATH = os.path.join(BASE_DIR, "favorites.json")
VERSION        = "1.2.0"
MPV_SOCKET     = "/tmp/radioport_mpv_socket"

# ---------------------------------------------------------------------------
# Estados
# ---------------------------------------------------------------------------
STATE_FAVORITES = "FAVORITES"
STATE_RESULTS   = "RESULTS"
STATE_KEYBOARD  = "KEYBOARD"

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
# IPC con mpv
# ---------------------------------------------------------------------------
audio_process   = None
is_paused       = False
meta_titulo     = ""
meta_emisora    = ""
_meta_lock      = threading.Lock()
_ipc_ts         = 0.0
_IPC_THROTTLE   = 1.0   # consultar mpv cada 1 segundo

def enviar_comando_mpv(comando):
    if not os.path.exists(MPV_SOCKET):
        return None
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(0.2)
        s.connect(MPV_SOCKET)
        s.sendall((json.dumps({"command": comando}) + "\n").encode())
        data = s.recv(4096)
        s.close()
        if data:
            return json.loads(data.decode())
    except Exception:
        pass
    return None

def obtener_metadatos_mpv() -> tuple:
    """Devuelve (titulo_cancion, nombre_emisora)."""
    global _ipc_ts, meta_titulo, meta_emisora
    ahora = time.monotonic()
    if ahora - _ipc_ts < _IPC_THROTTLE:
        return meta_titulo, meta_emisora
    _ipc_ts = ahora

    r1 = enviar_comando_mpv(["get_property", "media-title"])
    r2 = enviar_comando_mpv(["get_property", "metadata/by-key/icy-name"])

    with _meta_lock:
        if r1 and r1.get("data"):
            meta_titulo = str(r1["data"])
        if r2 and r2.get("data"):
            meta_emisora = str(r2["data"])

    return meta_titulo, meta_emisora

def alternar_pausa():
    global is_paused
    res = enviar_comando_mpv(["get_property", "pause"])
    if res and "data" in res:
        nuevo = not res["data"]
        enviar_comando_mpv(["set_property", "pause", nuevo])
        is_paused = nuevo
        return True
    return False

def detener_audio():
    global audio_process, is_paused, meta_titulo, meta_emisora
    enviar_comando_mpv(["quit"])
    if audio_process:
        try:    audio_process.wait(timeout=1)
        except: audio_process.kill()
    audio_process = None
    is_paused     = False
    meta_titulo   = ""
    meta_emisora  = ""
    try:
        if os.path.exists(MPV_SOCKET):
            os.remove(MPV_SOCKET)
    except Exception:
        pass

def reproducir_url(url: str) -> bool:
    global audio_process, is_paused, meta_titulo, meta_emisora
    detener_audio()
    meta_titulo  = ""
    meta_emisora = ""
    cmd = [
        "mpv", "--vid=no", "--vo=null",
        "--cache=yes", "--cache-secs=10",
        "--demuxer-max-bytes=4MiB",
        "--network-timeout=15",
        "--quiet",
        f"--input-ipc-server={MPV_SOCKET}", url,
    ]
    try:
        audio_process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        is_paused     = False
        return True
    except Exception:
        return False

# ---------------------------------------------------------------------------
# Emisoras locales
# ---------------------------------------------------------------------------
def _normalizar_emisoras(data) -> list:
    if not isinstance(data, list):
        return []
    return [{"name": s.get("name","Sin nombre"), "url": s.get("url",""),
             "tags": s.get("tags",""), "country": s.get("country",""),
             "bitrate": s.get("bitrate",0)}
            for s in data if isinstance(s, dict) and s.get("url")]

def cargar_favoritas() -> list:
    """Favoritas desde favorites.json (con respaldo .bak si está corrupto).

    Primera vez (no existe favorites.json): migra las emisoras que hubiera
    en stations.json —en la v1.1.0 ahí vivían las favoritas— escribiéndolas
    atómicamente en favorites.json. stations.json no se toca. Si la
    migración no puede escribir (SD de solo lectura), se devuelven igual
    en memoria y se reintentará en el próximo arranque.
    Una lista vacía guardada a propósito se respeta: no se re-migra.
    """
    if os.path.exists(FAVORITES_PATH) or os.path.exists(FAVORITES_PATH + ".bak"):
        return _normalizar_emisoras(read_json(FAVORITES_PATH, default=[]))
    migradas = _normalizar_emisoras(read_json(STATIONS_PATH, default=[]))
    try:
        atomic_write_json(FAVORITES_PATH, migradas)
        print(f"[RadioPort] Favoritas migradas a favorites.json: {len(migradas)}", flush=True)
    except Exception as e:
        print(f"[RadioPort] No se pudo crear favorites.json ({e}); "
              "se usan las de stations.json en memoria.", flush=True)
    return migradas

def _guardar_favoritas(favoritas: list) -> bool:
    try:
        atomic_write_json(FAVORITES_PATH, favoritas, backup=True)
        return True
    except Exception as e:
        print(f"[RadioPort] Error guardando favoritas: {e}", flush=True)
        return False

def guardar_favorita(emisora: dict):
    favoritas = cargar_favoritas()
    if any(e["url"] == emisora["url"] for e in favoritas):
        return False
    favoritas.append({
        "name":    emisora.get("name",""),
        "url":     emisora.get("url",""),
        "tags":    emisora.get("tags",""),
        "country": emisora.get("country",""),
        "bitrate": emisora.get("bitrate",0),
    })
    return _guardar_favoritas(favoritas)

def eliminar_favorita(url: str):
    favoritas = cargar_favoritas()
    nuevas    = [e for e in favoritas if e["url"] != url]
    return _guardar_favoritas(nuevas)

# ---------------------------------------------------------------------------
# Radio Browser API
# ---------------------------------------------------------------------------
_RB_HOSTS = [
    "de1.api.radio-browser.info",
    "nl1.api.radio-browser.info",
    "at1.api.radio-browser.info",
]

def _rb_request(endpoint: str, params: dict = {}) -> list | None:
    params_str = urllib.parse.urlencode(params)
    for host in _RB_HOSTS:
        url = f"https://{host}/json/{endpoint}?{params_str}"
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "RadioPort/1.0", "Accept": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=8) as res:
                cuerpo = limited_read(res, 2 * 1024 * 1024)
                if cuerpo is None:
                    print("[RadioPort] Respuesta de Radio Browser demasiado grande; descartada.", flush=True)
                    return None
                return json.loads(cuerpo.decode())
        except Exception:
            continue
    return None

def buscar_emisoras(query: str, limit: int = 50) -> list:
    data = _rb_request("stations/search", {
        "name": query, "limit": limit,
        "order": "clickcount", "reverse": "true",
        "hidebroken": "true",
    })
    if not data:
        return []
    return [
        {
            "name":    s.get("name","Sin nombre").strip(),
            "url":     s.get("url_resolved", s.get("url","")),
            "tags":    s.get("tags",""),
            "country": s.get("countrycode",""),
            "bitrate": s.get("bitrate",0),
            "stationuuid": s.get("stationuuid",""),
        }
        for s in data if s.get("url_resolved") or s.get("url")
    ]

def registrar_click(stationuuid: str):
    if stationuuid:
        threading.Thread(
            target=_rb_request,
            args=(f"url/{stationuuid}",),
            daemon=True,
        ).start()

# ---------------------------------------------------------------------------
# Estado asíncrono de búsqueda
# ---------------------------------------------------------------------------
search_state = {"status": "idle", "data": [], "error": ""}

def worker_busqueda(query: str):
    search_state["status"] = "loading"
    search_state["data"]   = []
    search_state["error"]  = ""
    try:
        resultados = buscar_emisoras(query)
        search_state["data"]   = resultados
        search_state["status"] = "done"
    except Exception as e:
        search_state["error"]  = str(e)
        search_state["status"] = "error"

def iniciar_busqueda(query: str):
    search_state["status"] = "loading"
    threading.Thread(target=worker_busqueda, args=(query,), daemon=True).start()

# ---------------------------------------------------------------------------
# Telemetría batería
# ---------------------------------------------------------------------------
nivel_bateria = "??"

# leer_bateria viene de smokcore (mismas rutas sysfs H700/comunes).

def worker_bateria():
    global nivel_bateria
    while True:
        nivel_bateria = leer_bateria()
        time.sleep(30)

# ---------------------------------------------------------------------------
# Utilidades render
# ---------------------------------------------------------------------------
# truncar viene de smokcore.

def animar_texto(texto: str, ticks: int, n: int = 35) -> str:
    if len(texto) <= n: return texto
    t2  = texto + "     "
    off = (ticks // 8) % len(t2)
    return (t2[off:] + t2[:off])[:n]

def es_favorita(url: str, favoritas: list) -> bool:
    return any(e["url"] == url for e in favoritas)

# ---------------------------------------------------------------------------
# Render: teclado virtual
# ---------------------------------------------------------------------------
def render_teclado(screen, font_small, font_tiny, query, kb_row, kb_col,
                   WIDTH, HEIGHT, ACCENT, TEXT, MUTED):
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((10, 10, 16, 230))
    screen.blit(overlay, (0, 0))

    tq = font_small.render(f"> {query}_", True, ACCENT)
    screen.blit(tq, (int(WIDTH*0.05), int(HEIGHT*0.08)))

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

# ---------------------------------------------------------------------------
# Render: lista de emisoras
# ---------------------------------------------------------------------------
def render_lista(screen, font, font_small, font_tiny,
                 emisoras, idx_sel, scroll_off, max_vis, spacing,
                 titulo, favoritas, emisora_activa_url,
                 WIDTH, HEIGHT, TEXT, MUTED, ACCENT, PLAYING, ticks,
                 cargando=False):

    hud_h   = int(HEIGHT * 0.22)
    hud_y   = HEIGHT - hud_h
    start_y = int(HEIGHT * 0.14)

    # Cabecera
    hora = datetime.now().strftime("%H:%M")
    screen.blit(font_tiny.render(f"BAT: {nivel_bateria}  {hora}", True, MUTED),
                (WIDTH - font_tiny.size(f"BAT: {nivel_bateria}  {hora}")[0] - int(WIDTH*0.03),
                 int(HEIGHT*0.025)))
    screen.blit(font.render(titulo, True, ACCENT), (int(WIDTH*0.04), int(HEIGHT*0.03)))

    if cargando:
        puntos = "." * ((pygame.time.get_ticks() // 300) % 4)
        t = font_small.render(f"Buscando{puntos}", True, ACCENT)
        screen.blit(t, (int(WIDTH*0.04), start_y + int(HEIGHT*0.15)))
        return

    if not emisoras:
        screen.blit(font_small.render("Sin resultados", True, MUTED),
                    (int(WIDTH*0.04), start_y + int(HEIGHT*0.1)))
        return

    for i_vis in range(max_vis):
        i_real = scroll_off + i_vis
        if i_real >= len(emisoras): break
        em  = emisoras[i_real]
        py  = start_y + i_vis * spacing
        sel = (i_real == idx_sel)
        act = (em["url"] == emisora_activa_url)

        if sel:
            pygame.draw.rect(screen, (38,38,52),
                             (int(WIDTH*0.02), py-3, WIDTH-int(WIDTH*0.04), spacing-2),
                             border_radius=4)
            pygame.draw.rect(screen, ACCENT,
                             (int(WIDTH*0.02), py-3, WIDTH-int(WIDTH*0.04), spacing-2),
                             1, border_radius=4)

        c_txt  = PLAYING if act else (ACCENT if sel else TEXT)
        pref   = "> " if sel else "  "
        nombre = animar_texto(em["name"], ticks, 30) if sel else truncar(em["name"], 30)
        screen.blit(font_small.render(f"{pref}{nombre}", True, c_txt), (int(WIDTH*0.04), py))

        # Badge país y bitrate
        info_parts = []
        if em.get("country"): info_parts.append(em["country"])
        if em.get("bitrate") and int(em.get("bitrate",0)) > 0:
            info_parts.append(f"{em['bitrate']}k")
        if info_parts:
            ti = font_tiny.render("  ".join(info_parts), True, MUTED)
            screen.blit(ti, (int(WIDTH*0.04) + int(WIDTH*0.01), py + int(spacing*0.52)))

        # Icono favorita
        if es_favorita(em["url"], favoritas):
            tf = font_tiny.render("[F]", True, (255,180,0))
            screen.blit(tf, (WIDTH - tf.get_width() - int(WIDTH*0.04), py + 2))

        # Icono reproduciendo
        if act:
            ta = font_tiny.render("[►]" if not is_paused else "[||]", True, PLAYING)
            screen.blit(ta, (WIDTH - ta.get_width() - int(WIDTH*0.04), py + int(spacing*0.52)))

    # Scrollbar
    if len(emisoras) > max_vis:
        sb_h  = hud_y - start_y - 4
        ratio = max_vis / len(emisoras)
        bh    = max(int(sb_h * ratio), 16)
        by    = start_y + int((sb_h - bh) * (scroll_off / max(len(emisoras) - max_vis, 1)))
        sbx   = WIDTH - int(WIDTH*0.015)
        pygame.draw.rect(screen, (40,40,50), (sbx, start_y, int(WIDTH*0.01), sb_h), border_radius=3)
        pygame.draw.rect(screen, ACCENT,     (sbx, by,      int(WIDTH*0.01), bh),   border_radius=3)

# ---------------------------------------------------------------------------
# Render: HUD inferior de reproducción
# ---------------------------------------------------------------------------
def render_hud_reproduccion(screen, font_small, font_tiny,
                             emisora_activa, meta_t, meta_e, ticks,
                             WIDTH, HEIGHT, TEXT, MUTED, ACCENT, PLAYING,
                             favoritas=None):
    hud_h = int(HEIGHT * 0.22)
    hud_y = HEIGHT - hud_h

    pygame.draw.rect(screen, (20, 20, 28), (0, hud_y, WIDTH, hud_h))
    pygame.draw.line(screen, (50,50,62), (0, hud_y), (WIDTH, hud_y), 1)

    if emisora_activa:
        c_est = PLAYING if not is_paused else (200,160,0)
        estado = "EN DIRECTO" if not is_paused else "PAUSA"

        # Nombre emisora
        nombre_anim = animar_texto(emisora_activa.get("name",""), ticks, 36)
        screen.blit(font_small.render(nombre_anim, True, c_est),
                    (int(WIDTH*0.04), hud_y + int(hud_h*0.08)))

        # Estado
        te = font_tiny.render(f"[ {estado} ]", True, c_est)
        screen.blit(te, (WIDTH - te.get_width() - int(WIDTH*0.04), hud_y + int(hud_h*0.08)))

        # Metadatos (título canción)
        if meta_t and meta_t != emisora_activa.get("name",""):
            titulo_anim = animar_texto(meta_t, ticks + 50, 40)
            screen.blit(font_tiny.render(titulo_anim, True, TEXT),
                        (int(WIDTH*0.04), hud_y + int(hud_h*0.38)))
        elif meta_e:
            screen.blit(font_tiny.render(truncar(meta_e, 40), True, MUTED),
                        (int(WIDTH*0.04), hud_y + int(hud_h*0.38)))

        # Tags / género
        tags = emisora_activa.get("tags","")
        if tags:
            screen.blit(font_tiny.render(truncar(tags, 40), True, MUTED),
                        (int(WIDTH*0.04), hud_y + int(hud_h*0.62)))

        # Hint favorita
        favs = favoritas if favoritas is not None else cargar_favoritas()
        fav_txt = "[X] Quitar fav." if es_favorita(emisora_activa["url"], favs) else "[X] Añadir fav."
        screen.blit(font_tiny.render(fav_txt, True, (200,160,0)),
                    (int(WIDTH*0.04), hud_y + int(hud_h*0.82)))
    else:
        screen.blit(font_small.render("Sin reproducción", True, MUTED),
                    (int(WIDTH*0.04), hud_y + int(hud_h*0.3)))

    # Hints controles
    hints = font_tiny.render("[A]Play  [Start]Pausa  [Select]Buscar  [L1/R1]Vol  [B]Detener", True, (70,70,85))
    screen.blit(hints, ((WIDTH - hints.get_width())//2, hud_y + int(hud_h*0.82)))

# ---------------------------------------------------------------------------
# BUCLE PRINCIPAL
# ---------------------------------------------------------------------------
def main():
    global audio_process

    pygame.init()
    pygame.display.set_allow_screensaver(False)

    info   = pygame.display.Info()
    WIDTH  = info.current_w  if info.current_w  > 0 else 640
    HEIGHT = info.current_h if info.current_h > 0 else 480
    screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN | pygame.SCALED)
    pygame.display.set_caption(f"RadioPort v{VERSION}")

    font       = pygame.font.Font(None, int(HEIGHT * 0.060))
    font_small = pygame.font.Font(None, int(HEIGHT * 0.048))
    font_tiny  = pygame.font.Font(None, int(HEIGHT * 0.036))
    clock      = pygame.time.Clock()

    BG      = (12, 12, 18)
    TEXT    = (220, 220, 228)
    MUTED   = (100, 100, 115)
    ACCENT  = ( 60, 200, 255)   # azul radio
    PLAYING = (  0, 220, 100)   # verde reproduciendo

    threading.Thread(target=worker_bateria, daemon=True).start()

    # Estado
    estado          = STATE_FAVORITES
    favoritas       = cargar_favoritas()
    resultados      = []
    lista_actual    = favoritas

    idx_sel         = 0
    scroll_off      = 0
    spacing         = int(HEIGHT * 0.095)
    hud_h           = int(HEIGHT * 0.22)
    max_vis         = (HEIGHT - int(HEIGHT*0.14) - hud_h) // spacing

    emisora_activa  = None
    # Reintento de stream: si mpv muere solo (corte de red/servidor),
    # se relanza la misma emisora hasta 3 veces con espera creciente.
    # Parar con [B] limpia emisora_activa, así que no reintenta.
    reintentos      = 0
    proximo_reintento_ts = 0.0
    reproduciendo_desde  = 0.0
    ESPERAS_REINTENTO    = (2, 5, 10)
    query_busqueda  = ""
    kb_row, kb_col  = 0, 0

    cooldown_ms     = 0
    ticks           = 0
    volumen         = 80

    # Tabs (reducido a 2)
    TABS      = [STATE_FAVORITES, STATE_RESULTS]
    TAB_NAMES = {STATE_FAVORITES: "FAVORITAS", STATE_RESULTS: "RESULTADOS"}
    tab_idx   = 0

    running = True
    while running:
        dt_ms = clock.tick(30)
        ticks += 1
        if cooldown_ms > 0: cooldown_ms -= dt_ms

        # Sincronizar datos asíncronos en el hilo principal
        if search_state["status"] == "done" and resultados != search_state["data"]:
            resultados = search_state["data"]
            if estado == STATE_RESULTS:
                lista_actual = resultados
                # No reiniciamos el scroll_off e idx_sel si ya lo hicimos al lanzar la búsqueda, 
                # pero nos aseguramos de que la lista se actualiza.

        # Reintento automático si el stream se cortó (mpv murió solo)
        if emisora_activa and audio_process is not None and audio_process.poll() is not None:
            ahora = time.monotonic()
            if reintentos < len(ESPERAS_REINTENTO) and ahora >= proximo_reintento_ts:
                reintentos += 1
                print(f"[RadioPort] Stream cortado; reintento {reintentos}/"
                      f"{len(ESPERAS_REINTENTO)} de {emisora_activa.get('name','')}", flush=True)
                if reproducir_url(emisora_activa["url"]):
                    reproduciendo_desde = ahora
                proximo_reintento_ts = ahora + ESPERAS_REINTENTO[min(reintentos, len(ESPERAS_REINTENTO) - 1)]
            elif reintentos >= len(ESPERAS_REINTENTO):
                print("[RadioPort] Stream cortado; sin más reintentos.", flush=True)
                emisora_activa = None
                reintentos = 0
        elif emisora_activa and audio_process is not None and audio_process.poll() is None:
            # 30 s sonando seguidos: el stream está sano, contador a cero.
            if reintentos and time.monotonic() - reproduciendo_desde > 30:
                reintentos = 0

        # Metadatos mpv
        musica_activa = audio_process and audio_process.poll() is None
        meta_t, meta_e = obtener_metadatos_mpv() if musica_activa else ("","")

        # ── Inputs ────────────────────────────────────────────────────────
        mover_y = mover_x = 0
        accion_aceptar = accion_volver = accion_pausa = False
        accion_buscar  = accion_fav   = False
        cambio_vol     = 0

        try:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    k = event.key
                    if   k == pygame.K_ESCAPE:    running        = True
                    elif k == pygame.K_RETURN:    accion_aceptar = True
                    elif k == pygame.K_BACKSPACE: accion_volver  = True
                    elif k == pygame.K_SPACE:     accion_pausa   = True
                    elif k == pygame.K_a:         accion_buscar  = True
                    elif k == pygame.K_f:         accion_fav     = True
                    elif k == pygame.K_PAGEUP:    cambio_vol     =  5
                    elif k == pygame.K_PAGEDOWN:  cambio_vol     = -5
                    else: pass
        except Exception:
            pass

        try:
            keys = pygame.key.get_pressed()
            if keys[pygame.K_UP]:    mover_y = -1
            elif keys[pygame.K_DOWN]: mover_y =  1
            if keys[pygame.K_LEFT]:  mover_x = -1
            elif keys[pygame.K_RIGHT]:mover_x =  1
        except Exception:
            pass

        # Volumen
        if cambio_vol != 0:
            volumen = max(0, min(100, volumen + cambio_vol))
            try:
                subprocess.Popen(["amixer","set","Master",f"{volumen}%"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception: pass

        # ── Buscar ────────────────────────────────────────────────────────
        # Se procesa ANTES que cualquier otra lógica para tener prioridad
        if accion_buscar and estado != STATE_KEYBOARD:
            estado         = STATE_KEYBOARD
            query_busqueda = ""
            kb_row, kb_col = 0, 0

        # ── Teclado virtual ───────────────────────────────────────────────
        if estado == STATE_KEYBOARD:
            if mover_y != 0 and cooldown_ms <= 0:
                cooldown_ms = 130
                kb_row = (kb_row + mover_y) % len(KEYBOARD_CHARS)
                kb_col = min(kb_col, len(KEYBOARD_CHARS[kb_row]) - 1)
            if mover_x != 0 and cooldown_ms <= 0:
                cooldown_ms = 130
                kb_col = (kb_col + mover_x) % len(KEYBOARD_CHARS[kb_row])

            if accion_aceptar:
                ch = KEYBOARD_CHARS[kb_row][kb_col]
                if ch == "<DEL>":
                    query_busqueda = query_busqueda[:-1]
                elif ch == "SPACE":
                    query_busqueda += " "
                elif ch == "OK":
                    if query_busqueda.strip():
                        iniciar_busqueda(query_busqueda.strip())
                        # Saltar directamente a la pestaña resultados
                        estado       = STATE_RESULTS
                        tab_idx      = 1
                        idx_sel      = 0
                        scroll_off   = 0
                        lista_actual = resultados # Estará vacía hasta que el thread termine
                else:
                    query_busqueda += ch.lower()

            if accion_volver:
                estado       = TABS[tab_idx]
                lista_actual = favoritas if tab_idx == 0 else resultados
            mover_y = mover_x = 0

        # ── Navegación tabs ───────────────────────────────────────────────
        elif mover_x != 0 and cooldown_ms <= 0 and estado != STATE_KEYBOARD:
            cooldown_ms = 200
            tab_idx     = (tab_idx + mover_x) % len(TABS)
            estado      = TABS[tab_idx]
            if estado == STATE_FAVORITES:
                favoritas    = cargar_favoritas()
                lista_actual = favoritas
            elif estado == STATE_RESULTS:
                lista_actual = resultados
            idx_sel    = 0
            scroll_off = 0

        # ── Scroll lista ──────────────────────────────────────────────────
        elif mover_y != 0 and cooldown_ms <= 0 and estado != STATE_KEYBOARD:
            cooldown_ms = 140
            if lista_actual:
                idx_sel = (idx_sel + mover_y) % len(lista_actual)
                if idx_sel < scroll_off:
                    scroll_off = idx_sel
                elif idx_sel >= scroll_off + max_vis:
                    scroll_off = idx_sel - max_vis + 1

        # ── Reproducir ────────────────────────────────────────────────────
        if accion_aceptar and estado != STATE_KEYBOARD and lista_actual:
            em = lista_actual[idx_sel]
            if em.get("url"):
                reproducir_url(em["url"])
                emisora_activa = em
                reintentos = 0
                proximo_reintento_ts = 0.0
                reproduciendo_desde = time.monotonic()
                if em.get("stationuuid"):
                    registrar_click(em["stationuuid"])

        # ── Pausa ─────────────────────────────────────────────────────────
        if accion_pausa and musica_activa:
            alternar_pausa()

        # ── Detener / Volver ──────────────────────────────────────────────
        if accion_volver and estado != STATE_KEYBOARD:
            detener_audio()
            emisora_activa = None

        # ── Favoritos ─────────────────────────────────────────────────────
        if accion_fav and emisora_activa:
            if es_favorita(emisora_activa["url"], favoritas):
                eliminar_favorita(emisora_activa["url"])
            else:
                guardar_favorita(emisora_activa)
            favoritas = cargar_favoritas()
            if estado == STATE_FAVORITES:
                lista_actual = favoritas

        # ════════════════════════════════════════════════════════════════
        # RENDER
        # ════════════════════════════════════════════════════════════════
        screen.fill(BG)

        # Tabs
        tab_w = WIDTH // len(TABS)
        for i, tab in enumerate(TABS):
            tx   = i * tab_w
            sel  = (i == tab_idx)
            col  = ACCENT if sel else (40,40,52)
            pygame.draw.rect(screen, col, (tx, 0, tab_w, int(HEIGHT*0.045)), border_radius=0)
            tl = font_tiny.render(TAB_NAMES[tab], True, (10,10,16) if sel else MUTED)
            screen.blit(tl, (tx + (tab_w - tl.get_width())//2, int(HEIGHT*0.006)))

        if estado == STATE_KEYBOARD:
            render_teclado(screen, font_small, font_tiny,
                           query_busqueda, kb_row, kb_col,
                           WIDTH, HEIGHT, ACCENT, TEXT, MUTED)

        elif estado == STATE_RESULTS and search_state["status"] == "loading":
            render_lista(screen, font, font_small, font_tiny,
                         [], 0, 0, 0, spacing,
                         "BUSCANDO...", favoritas, "",
                         WIDTH, HEIGHT, TEXT, MUTED, ACCENT, PLAYING, ticks,
                         cargando=True)

        else:
            titulo = TAB_NAMES.get(estado, "RADIOPORT")
            render_lista(screen, font, font_small, font_tiny,
                         lista_actual, idx_sel, scroll_off, max_vis, spacing,
                         titulo, favoritas,
                         emisora_activa["url"] if emisora_activa else "",
                         WIDTH, HEIGHT, TEXT, MUTED, ACCENT, PLAYING, ticks)

        render_hud_reproduccion(screen, font_small, font_tiny,
                                emisora_activa, meta_t, meta_e, ticks,
                                WIDTH, HEIGHT, TEXT, MUTED, ACCENT, PLAYING,
                                favoritas=favoritas)

        pygame.display.flip()

    detener_audio()
    pygame.quit()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc(file=sys.stdout)
        detener_audio()
        pygame.quit()
        sys