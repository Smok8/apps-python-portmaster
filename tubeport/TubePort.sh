#!/bin/bash
# TubePort.sh - Lanzador PortMaster de TubePort (por Smok)
# Launcher defensivo: log abierto antes de cualquier salida, GAMEDIR
# detectado (carpeta de la app junto al .sh, instalacion aplanada o
# ruta clasica de ports), chequeo de dependencias con mensaje en el
# log y gptokeyb matado solo por su PID (nunca pidof: podria ser de
# otra app). Ver COMO-SE-HIZO.md.

APP_NAME="TubePort"
APP_DIR_NAME="tubeport"
ENTRY="main.py"
GPTK="tubeport.gptk"

SCRIPTDIR="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"

# --- Log abierto ANTES de cualquier salida -------------------------------
# Preferimos la carpeta de la app; si la instalacion esta aplanada, la
# del propio .sh (solo si el .py esta ahi); si no se puede, /tmp.
LOGFILE=""
for d in "$SCRIPTDIR/$APP_DIR_NAME" "$SCRIPTDIR" "/tmp"; do
  [ -n "$d" ] && [ -d "$d" ] || continue
  if [ "$d" = "$SCRIPTDIR" ] && [ ! -f "$d/$ENTRY" ]; then continue; fi
  if : > "$d/log.txt" 2>/dev/null; then LOGFILE="$d/log.txt"; break; fi
done
[ -n "$LOGFILE" ] && exec >>"$LOGFILE" 2>&1

echo "=== $APP_NAME (PortMaster) ==="
echo "fecha: $(date)"
echo "script: $0"
echo "SCRIPTDIR: ${SCRIPTDIR:-<desconocido>}"
echo "log: ${LOGFILE:-<sin log, salida por consola>}"

# --- Entorno PortMaster ---------------------------------------------------
XDG_DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}
if [ -d "/opt/system/Tools/PortMaster/" ]; then
  controlfolder="/opt/system/Tools/PortMaster"
elif [ -d "/opt/tools/PortMaster/" ]; then
  controlfolder="/opt/tools/PortMaster"
elif [ -d "$XDG_DATA_HOME/PortMaster/" ]; then
  controlfolder="$XDG_DATA_HOME/PortMaster"
else
  controlfolder="/roms/ports/PortMaster"
fi

if [ -f "$controlfolder/control.txt" ]; then
  # shellcheck disable=SC1091
  source "$controlfolder/control.txt"
  [ -f "${controlfolder}/mod_${CFW_NAME}.txt" ] && source "${controlfolder}/mod_${CFW_NAME}.txt"
  type get_controls >/dev/null 2>&1 && get_controls
else
  echo "AVISO: no se encontro control.txt de PortMaster en $controlfolder"
  echo "       (¿ejecutando fuera de la consola? se sigue sin gptokeyb)"
fi
echo "directory: ${directory:-<sin definir>}  CFW: ${CFW_NAME:-<sin definir>}"

# --- GAMEDIR defensivo ------------------------------------------------------
# El .py puede estar en la subcarpeta de la app junto al .sh, aplanado
# junto al .sh, o en la ruta clasica /<directory>/ports/<app> (Knulli
# pasa $directory relativo, sin barra inicial: se normaliza).
CANDIDATES=""
[ -n "$SCRIPTDIR" ] && CANDIDATES="$CANDIDATES $SCRIPTDIR/$APP_DIR_NAME $SCRIPTDIR"
[ -n "${directory:-}" ] && CANDIDATES="$CANDIDATES /${directory#/}/ports/$APP_DIR_NAME /${directory#/}/ports"
CANDIDATES="$CANDIDATES /userdata/roms/ports/$APP_DIR_NAME /roms/ports/$APP_DIR_NAME /storage/roms/ports/$APP_DIR_NAME"

GAMEDIR=""
for d in $CANDIDATES; do
  if [ -f "$d/$ENTRY" ]; then GAMEDIR="$d"; break; fi
  if [ -f "$d/$APP_DIR_NAME/$ENTRY" ]; then GAMEDIR="$d/$APP_DIR_NAME"; break; fi
done
echo "candidatos:$CANDIDATES"
echo "GAMEDIR: ${GAMEDIR:-<no encontrado>}"

if [ -z "$GAMEDIR" ]; then
  echo "ERROR: no se encontro $ENTRY en ningun candidato."
  echo "Instala el paquete con PortMaster o copia la carpeta '$APP_DIR_NAME'"
  echo "junto a $APP_NAME.sh dentro de ports/."
  exit 1
fi

cd "$GAMEDIR" || { echo "ERROR: no se pudo entrar en $GAMEDIR"; exit 1; }

export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1

# --- Dependencias del firmware ----------------------------------------------
if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: falta python3 en el firmware; $APP_NAME no puede arrancar."
  exit 1
fi
echo "python3: $(python3 --version 2>&1) ($(command -v python3))"

if ! python3 -c 'import pygame; print("pygame:", pygame.version.ver)' 2>&1; then
  echo "ERROR: falta el modulo pygame para python3 en el firmware."
  echo "       $APP_NAME lo necesita para la interfaz; no se puede seguir."
  exit 1
fi

if ! command -v mpv >/dev/null 2>&1; then
  echo "ERROR: falta mpv en el firmware; se podra buscar pero NO reproducir."
  echo "       Revisa que tu firmware (Knulli/ROCKNIX) incluye mpv."
else
  echo "mpv: $(command -v mpv)"
fi
if [ ! -f "$GAMEDIR/yt-dlp.pyz" ]; then
  echo "AVISO: falta yt-dlp.pyz; la app intentara descargarlo al arrancar"
  echo "       (necesita red la primera vez; ver README)."
fi


# --- gptokeyb: guardar su PID y matar solo ese -------------------------------
GPTK_PID=""
cleanup() {
  if [ -n "$GPTK_PID" ]; then
    kill "$GPTK_PID" 2>/dev/null
    wait "$GPTK_PID" 2>/dev/null
    GPTK_PID=""
  fi
}
trap cleanup EXIT
trap 'cleanup; exit 130' INT TERM

if [ -n "${GPTOKEYB:-}" ] && command -v ${GPTOKEYB%% *} >/dev/null 2>&1; then
  # shellcheck disable=SC2086
  $GPTOKEYB "python3" -c "./$GPTK" &
  GPTK_PID=$!
  echo "gptokeyb: $GPTOKEYB (PID $GPTK_PID, mapa $GPTK)"
else
  echo "AVISO: gptokeyb no disponible (GPTOKEYB='${GPTOKEYB:-}');"
  echo "       el mando no generara teclas, solo teclado USB/BT."
fi

# --- A jugar -------------------------------------------------------------------
echo "lanzando: python3 $GAMEDIR/$ENTRY"
python3 "$GAMEDIR/$ENTRY"
RC=$?
echo "$APP_NAME termino con codigo $RC"

cleanup
trap - EXIT INT TERM
# Limpiar la consola de texto al volver al frontend, si existe.
printf '\033c' > /dev/tty1 2>/dev/null || true
exit $RC
