# 🧪 Pruebas — TubePort v1.4.0

Fecha: 2026-12-17. Sin publicar y sin zip entregado: pruebas sobre la
copia en `mejoradas/tubeport/` (el original v1.3.0, intacto).

## ✅ Probado

| Prueba | Cómo | Resultado |
|---|---|---|
| Sintaxis | `py_compile` de todos los `.py` (local y Oracle aarch64, Python 3.10) | OK |
| Tests unitarios | `python3 -m unittest discover -s ../tests` (24 tests entre ambas apps) | OK en local (3.12) y en el Oracle (aarch64, 3.10; 1 saltado por falta de PIL allí) |
| smokcore | escritura atómica sin temporales, JSON corrupto/ausente, truncar, batería con `/sys` fingido, `limited_read` (tope exacto, exceso, Content-Length mentiroso/ilegible) | OK |
| Actualizador, red simulada | opener/runner falsos: actualización OK con `.bak`, sin cambios, hash malo no toca nada, offline anota intento y no reintenta, `--version` malo no instala, **rollback** si el instalado no arranca, chequeo >7 días / forzar, instalar si falta | OK |
| Envoltorio | zip simulado en `/tmp` pasado por `autoinstall-check.py` (reglas harbourmaster: esquema v4, reqs) | OK, sin avisos |
| Arranque real UI | pygame 2.6.1 con driver dummy: teclado virtual → lista inyectada → tecla `u` fuerza actualización (simulada) y se pinta el mensaje de estado → salir. Capturas revisadas | OK |
| Lanzador | arranque normal (log con GAMEDIR, pygame y aviso de mpv ausente), instalación aplanada (`.py` junto al `.sh`), y sin `.py` (log en `/tmp` + salida 1 con mensaje) | OK |

## ❌ No probado (pendiente de hardware)

- **Consola real (RG40XX H / Knulli y ROCKNIX)**: autoinstall desde
  la app de PortMaster, portada en el frontend, arranque con
  gptokeyb real y rótulos físicos A/B/X/Y **y el nuevo L2**.
- **Actualización real contra GitHub**: solo probada con red
  simulada. Falta una pasada con Wi-Fi en la consola (chequeo
  automático y L2) y comprobar que el yt-dlp nuevo busca/reproduce.
  El nombre del asset oficial (`yt-dlp`, no `yt-dlp.pyz`) se
  comprobó en la lista oficial de Release Files, no descargando.
- Búsqueda y reproducción reales (YouTube + mpv + DRM): sin cambios
  de código, pero sin reconfirmar en esta versión.
- `screenshot.png` es compuesto desde el icono, no captura real:
  sustituir por una captura de la consola antes de publicar.
