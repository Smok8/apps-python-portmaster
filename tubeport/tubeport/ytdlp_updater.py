"""Autoactualizacion segura de yt-dlp para TubePort.

Diseno (ver COMO-SE-HIZO.md para el detalle y el por que):

- Al arrancar, en un HILO aparte que nunca bloquea la interfaz, si han
  pasado mas de 7 dias desde el ultimo chequeo (marca en
  yt-dlp-update.json junto a la app) se consulta la ultima release
  oficial de yt-dlp en GitHub. Tambien se puede forzar a mano (tecla u
  en la lista de resultados, boton L2 via gptokeyb).
- OJO con el nombre del asset: en las releases oficiales de yt-dlp el
  zipapp multiplataforma se llama "yt-dlp" a secas, NO "yt-dlp.pyz"
  (comprobado en la lista oficial de Release Files). Descargamos ese
  asset y lo guardamos localmente como yt-dlp.pyz, que es el nombre
  que usa TubePort; el formato es el mismo zipimport de siempre.
- Se descarga tambien SHA2-256SUMS de la misma release y se verifica
  el SHA-256 antes de ejecutar nada. Nunca se ejecuta codigo
  descargado sin verificar su hash.
- El temporal se prueba con `python3 <temporal> --version` (timeout)
  y solo entonces se renombra atomicamente sobre yt-dlp.pyz,
  guardando el anterior como yt-dlp.pyz.bak. Tras el renombrado se
  vuelve a probar el archivo ya instalado; si falla, rollback desde
  el .bak.
- Cualquier fallo (sin red, 404, hash distinto, timeout...) borra el
  temporal, deja el yt-dlp de siempre intacto y anota el intento en
  la marca para no reintentar en cada arranque. Offline, TubePort
  arranca igual que siempre.

Sin pygame: solo biblioteca estandar + smokcore, para poder probarlo
con tests y red simulada.
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

import smokcore

# Release oficial de yt-dlp. "latest/download/<asset>" redirige siempre
# a la ultima release estable publicada en github.com/yt-dlp/yt-dlp.
URL_BASE = "https://github.com/yt-dlp/yt-dlp/releases/latest/download"
ASSET = "yt-dlp"            # nombre real del asset (zipapp), ver cabecera
ASSET_SUMS = "SHA2-256SUMS"

NOMBRE_LOCAL = "yt-dlp.pyz"
NOMBRE_BAK = "yt-dlp.pyz.bak"
NOMBRE_MARCA = "yt-dlp-update.json"

DIAS_ENTRE_CHEQUEOS = 7
MAX_BYTES_YTDLP = 32 * 1024 * 1024   # hoy pesa ~3 MB; tope con margen
MAX_BYTES_SUMS = 1024 * 1024
TIMEOUT_RED = 30                     # segundos por descarga
TIMEOUT_VERSION = 20                 # segundos para probar --version

_RE_VERSION = re.compile(r"^\d{4}\.\d{2}\.\d{2}([.\-].*)?$")

# Solo una actualizacion a la vez, aunque se pulse la tecla u diez veces.
_lock = threading.Lock()


def _ahora(ahora):
    return int(time.time()) if ahora is None else int(ahora)


def debe_actualizar(marca_path, ahora=None, dias=DIAS_ENTRE_CHEQUEOS):
    """True si toca chequear: sin marca, marca corrupta o >dias desde
    el ultimo chequeo (con exito o sin el)."""
    marca = smokcore.read_json(marca_path, default={})
    if not isinstance(marca, dict):
        return True
    ultimo = marca.get("last_check")
    if not isinstance(ultimo, (int, float)):
        return True
    return (_ahora(ahora) - ultimo) > dias * 86400


def parse_sums(texto, nombres=(ASSET, NOMBRE_LOCAL)):
    """Extrae el SHA-256 de `nombres` de un SHA2-256SUMS estilo GNU.

    Lineas tipo:  "<hash>  yt-dlp"  o  "<hash> *yt-dlp".
    Devuelve el hash en minusculas o None si no aparece.
    """
    for linea in texto.splitlines():
        partes = linea.strip().split()
        if len(partes) != 2:
            continue
        hash_hex, nombre = partes
        nombre = nombre.lstrip("*")
        if nombre in nombres and re.fullmatch(r"[0-9a-fA-F]{64}", hash_hex):
            return hash_hex.lower()
    return None


def _sha256_archivo(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloque in iter(lambda: f.read(262144), b""):
            h.update(bloque)
    return h.hexdigest()


def _descargar(url, limite, opener, timeout=TIMEOUT_RED):
    """Descarga `url` entera a memoria con tope de bytes (limited_read)."""
    req = urllib.request.Request(
        url, headers={"User-Agent": "TubePort (yt-dlp updater)"}
    )
    with opener(req, timeout=timeout) as resp:
        datos = smokcore.limited_read(resp, limite)
        if datos is None:
            raise ValueError('descarga supera el limite de %d bytes' % limite)
        return datos


def _probar_version(path, runner):
    """Ejecuta `python3 path --version`; devuelve la version o None."""
    try:
        r = runner(
            [sys.executable or "python3", path, "--version"],
            capture_output=True, text=True, timeout=TIMEOUT_VERSION,
        )
    except Exception:
        return None
    if r.returncode != 0:
        return None
    version = (r.stdout or "").strip().splitlines()
    if version and _RE_VERSION.match(version[0].strip()):
        return version[0].strip()
    return None


def _guardar_marca(marca_path, ahora, status, version=None, error=""):
    marca = smokcore.read_json(marca_path, default={})
    if not isinstance(marca, dict):
        marca = {}
    marca["last_check"] = _ahora(ahora)
    marca["last_status"] = status
    if version:
        marca["version"] = version
        marca["last_ok"] = _ahora(ahora)
    if error:
        marca["last_error"] = str(error)[:200]
    else:
        marca.pop("last_error", None)
    try:
        smokcore.atomic_write_json(marca_path, marca)
    except OSError:
        pass  # la marca es opcional: no tumbar la actualizacion


def actualizar(app_dir, forzar=False, ahora=None, opener=None, runner=None,
               log=print):
    """Intenta actualizar yt-dlp.pyz en `app_dir`. Nunca lanza.

    Devuelve un dict {"status": ..., "version": ..., "error": ...} con
    status en {"updated", "sin-cambios", "skipped", "error"}.
    `opener` y `runner` son inyectables para los tests con red simulada.
    """
    opener = opener or urllib.request.urlopen
    runner = runner or subprocess.run
    destino = os.path.join(app_dir, NOMBRE_LOCAL)
    bak = os.path.join(app_dir, NOMBRE_BAK)
    marca_path = os.path.join(app_dir, NOMBRE_MARCA)
    tmp = os.path.join(app_dir, ".yt-dlp.pyz.tmp-%d" % os.getpid())

    if not forzar and os.path.exists(destino) and not debe_actualizar(
        marca_path, ahora=ahora
    ):
        return {"status": "skipped", "version": None, "error": ""}

    try:
        # 1. Hash oficial de la misma release.
        sums = _descargar(
            "%s/%s" % (URL_BASE, ASSET_SUMS), MAX_BYTES_SUMS, opener
        ).decode("utf-8", "replace")
        hash_esperado = parse_sums(sums)
        if not hash_esperado:
            raise ValueError("SHA2-256SUMS sin entrada para %s" % ASSET)

        # 2. Descarga a temporal en la misma carpeta (rename atomico).
        datos = _descargar(
            "%s/%s" % (URL_BASE, ASSET), MAX_BYTES_YTDLP, opener
        )
        with open(tmp, "wb") as f:
            f.write(datos)
            f.flush()
            os.fsync(f.fileno())

        # 3. Verificar SHA-256 ANTES de ejecutar nada descargado.
        if _sha256_archivo(tmp) != hash_esperado:
            raise ValueError("SHA-256 no coincide con SHA2-256SUMS")

        # 4. Si ya tenemos exactamente ese archivo, no tocar nada.
        if os.path.exists(destino) and _sha256_archivo(destino) == hash_esperado:
            version = _probar_version(destino, runner)
            _guardar_marca(marca_path, ahora, "sin-cambios", version)
            log("[TubePort] yt-dlp ya esta al dia (%s)" % (version or "?"))
            return {"status": "sin-cambios", "version": version, "error": ""}

        # 5. Probar el temporal antes de instalarlo.
        version = _probar_version(tmp, runner)
        if not version:
            raise ValueError("el yt-dlp descargado no pasa --version")

        # 6. Backup del actual y renombrado atomico.
        if os.path.exists(destino):
            bak_tmp = bak + ".tmp-%d" % os.getpid()
            shutil.copyfile(destino, bak_tmp)
            os.replace(bak_tmp, bak)
        os.replace(tmp, destino)
        tmp = None  # ya es el archivo bueno, no borrar en el finally

        # 7. Probar ya instalado; si falla, rollback desde el .bak.
        if not _probar_version(destino, runner):
            if os.path.exists(bak):
                os.replace(bak, destino)
            else:
                os.remove(destino)
            raise ValueError(
                "yt-dlp nuevo no arranca tras instalar; rollback hecho"
            )

        _guardar_marca(marca_path, ahora, "updated", version)
        log("[TubePort] yt-dlp actualizado a %s" % version)
        return {"status": "updated", "version": version, "error": ""}

    except Exception as e:
        # Sin red, hash malo, timeout...: se sigue con el de siempre.
        # Se anota el intento para no reintentar en cada arranque;
        # la tecla u fuerza otro intento cuando quieras.
        _guardar_marca(marca_path, ahora, "error", error=e)
        log("[TubePort] Actualizacion de yt-dlp fallida (se sigue con "
            "el actual): %s" % e)
        return {"status": "error", "version": None, "error": str(e)}
    finally:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass


def actualizar_en_hilo(app_dir, forzar=False, callback=None, **kwargs):
    """Lanza actualizar() en un hilo daemon. Devuelve el hilo o None si
    ya hay una actualizacion en curso. `callback(resultado)` se llama
    desde el hilo al terminar (la UI solo debe anotar el resultado en
    un dict y leerlo en su bucle, nunca pintar desde el hilo)."""
    if not _lock.acquire(blocking=False):
        return None

    def _worker():
        try:
            resultado = actualizar(app_dir, forzar=forzar, **kwargs)
        finally:
            _lock.release()
        if callback is not None:
            try:
                callback(resultado)
            except Exception:
                pass

    hilo = threading.Thread(target=_worker, daemon=True,
                            name="yt-dlp-updater")
    hilo.start()
    return hilo
