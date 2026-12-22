# 📺 TubePort v1.4.0 — por Smok

> ⚠️ **Experimental v1.4.0:** versión mejorada aún **sin probar en hardware** (RG40XX H/Knulli). Probada en taller/Oracle; si la pruebas, deja el log. Instalación: zip de la release en `ports/autoinstall`, abrir PortMaster.

| Portada | Captura |
|---|---|
| [![Portada](screenshots/cover.png)](screenshots/cover.png) | [![Captura](screenshots/screenshot.png)](screenshots/screenshot.png) |

📦 **Descarga:** [tubeport-portmaster-v1.4.0.zip](https://github.com/Smok8/apps-python-portmaster/releases/download/tubeport-v1.4.0/tubeport-portmaster-v1.4.0.zip) · [release TubePort v1.4.0](https://github.com/Smok8/apps-python-portmaster/releases/tag/tubeport-v1.4.0) — déjalo en `ports/autoinstall`, abre PortMaster y se instala solo.

YouTube de bolsillo para tu handheld PortMaster: sin cuenta y sin
distracciones. Busca con el teclado virtual, navega con miniaturas y
dale a play; la reproducción la hace **mpv** a pantalla completa.

> Necesita **Wi-Fi** y el `mpv` + `python3`/`pygame` del firmware
> (Knulli/ROCKNIX los traen). Si falta algo, el lanzador lo deja
> escrito en `tubeport/log.txt` en vez de fallar en silencio.

## ✨ Novedades v1.4.0

- **Envoltorio PortMaster moderno**: `port.json` v4 (autoinstall),
  portada y screenshot 640×480, lanzador defensivo con log.
- **yt-dlp se autoactualiza solo, de forma segura**: en un hilo al
  arrancar, si han pasado más de 7 días desde el último chequeo,
  descarga la última release oficial de yt-dlp, verifica su SHA-256
  contra el `SHA2-256SUMS` oficial, la prueba antes de instalarla y
  guarda la anterior como `yt-dlp.pyz.bak` (rollback si algo falla).
  Sin red no pasa nada: arranca igual con el yt-dlp de siempre.
  También puedes forzarlo con **L2** en la lista de resultados.
- **Miniaturas con tope de descarga** de 512 KB (antes sin límite).
- Núcleo común `smokcore.py` compartido con ComicPort y fuera las
  fuentes antiguas `src/` que pesaban en el paquete.

El detalle técnico completo está en [COMO-SE-HIZO.md](COMO-SE-HIZO.md)
y las pruebas en [PRUEBAS.md](PRUEBAS.md).

## 🎮 Controles

### Teclado virtual (búsqueda)
| Botón | Acción |
|---|---|
| Cruceta | Mover por el teclado |
| A | Elegir letra / confirmar (OK) |
| B | Borrar último carácter |
| X | Cancelar y volver |

### Lista de resultados
| Botón | Acción |
|---|---|
| Cruceta ↑/↓ | Navegar la lista |
| A | Reproducir el vídeo |
| X | Nueva búsqueda |
| **L2** | **Actualizar yt-dlp ahora** (en segundo plano) |
| B | Salir de la app (o Select+Start) |

### Durante la reproducción (mpv)
| Botón | Acción |
|---|---|
| Cruceta ←/→ | Retroceder/avanzar 5 s |
| Cruceta ↑/↓ | Retroceder/avanzar 30 s |
| A | Pausa / reanudar |
| L1 / R1 | Velocidad −/+ 0,25× |
| B o X | Salir del vídeo |

La barra de progreso y el tiempo los muestra el OSD nativo de mpv.

## 📦 Instalación

Con PortMaster (autoinstall) o a mano: copia `TubePort.sh` y la
carpeta `tubeport/` a `ports/` de tu tarjeta.

```
ports/
├── TubePort.sh
└── tubeport/
    ├── main.py · smokcore.py · ytdlp_updater.py
    ├── tubeport.gptk · mpv_input.conf
    └── yt-dlp.pyz          (se autoactualiza; .bak = anterior)
```

## 🔧 Ajustes

| Qué | Dónde | Valores |
|---|---|---|
| Desactivar la autoactualización | variable `TUBEPORT_NO_UPDATE=1` en `TubePort.sh` (antes de lanzar python3) | `1` = no chequear nunca al arrancar (L2 sigue funcionando) |
| Calidad máxima | `FORMATO_VID` en `tubeport/main.py` | `"best[height<=480]"` por defecto; `360`/`720` según consola |
| Nº de resultados | `NUM_RESULTADOS` en `tubeport/main.py` | 30 por defecto |

## ⚠️ Limitaciones conocidas

- Sin runtime JavaScript en el firmware, YouTube puede servir menos
  formatos; no bloquea el uso normal.
- Algunos directos no tienen pista de audio aislada.
- Las URLs de stream caducan a las horas; no se cachean.
- La autoactualización escribe solo `yt-dlp.pyz`, su `.bak` y la
  marca `yt-dlp-update.json` junto a la app (el resto es zero-write).
  Si la tarjeta va en solo lectura, simplemente no actualiza.
