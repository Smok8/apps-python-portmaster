# 🐍 Apps Python para PortMaster — por Smok

Colección de apps propias en **Python + pygame/SDL2** para consolas
portátiles Linux con PortMaster (Knulli, ROCKNIX…): música, cómics,
radio y vídeo sin salir de la consola.

> ⚠️ **Experimental:** estas versiones mejoradas aún **no están probadas
> en hardware** (RG40XX H/Knulli). Están probadas en taller/Oracle;
> pendiente autoinstall, rótulos físicos, reproducción real y red en
> consola. Si las pruebas, deja el log de cada app.

## 📸 Capturas

| App | Portada | Captura |
|---|---|---|
| 🧭 **NaviPort** | [![Portada de NaviPort](naviport/screenshots/cover.png)](naviport/screenshots/cover.png) | [![Captura de NaviPort](naviport/screenshots/screenshot.png)](naviport/screenshots/screenshot.png) |
| 📚 **ComicPort** | [![Portada de ComicPort](comicport/screenshots/cover.png)](comicport/screenshots/cover.png) | [![Captura de ComicPort](comicport/screenshots/screenshot.png)](comicport/screenshots/screenshot.png) |
| 📻 **RadioPort** | [![Portada de RadioPort](radioport/screenshots/cover.png)](radioport/screenshots/cover.png) | [![Captura de RadioPort](radioport/screenshots/screenshot.png)](radioport/screenshots/screenshot.png) |
| 📺 **TubePort** | [![Portada de TubePort](tubeport/screenshots/cover.png)](tubeport/screenshots/cover.png) | [![Captura de TubePort](tubeport/screenshots/screenshot.png)](tubeport/screenshots/screenshot.png) |

Pulsa una miniatura para verla a tamaño completo.

## 📱 Las apps

| App | Qué hace | Versión | Descarga | Estado |
|---|---|---|---|---|
| [🧭 NaviPort](naviport/README.md) | Cliente Navidrome/Subsonic, streaming con mpv, carátulas solo en RAM | v0.5.0 | [📦 naviport-portmaster-v0.5.0.zip](https://github.com/Smok8/apps-python-portmaster/releases/download/naviport-v0.5.0/naviport-portmaster-v0.5.0.zip) ([release](https://github.com/Smok8/apps-python-portmaster/releases/tag/naviport-v0.5.0)) | ⚠️ Experimental, sin probar en hardware |
| [📚 ComicPort](comicport/README.md) | Lector CBZ/CBR con zooms y modo manga | v1.4.0 | [📦 comicport-portmaster-v1.4.0.zip](https://github.com/Smok8/apps-python-portmaster/releases/download/comicport-v1.4.0/comicport-portmaster-v1.4.0.zip) ([release](https://github.com/Smok8/apps-python-portmaster/releases/tag/comicport-v1.4.0)) | ⚠️ Experimental, sin probar en hardware |
| [📻 RadioPort](radioport/README.md) | Radio online con Radio Browser + mpv y favoritas | v1.2.0 | [📦 radioport-portmaster-v1.2.0.zip](https://github.com/Smok8/apps-python-portmaster/releases/download/radioport-v1.2.0/radioport-portmaster-v1.2.0.zip) ([release](https://github.com/Smok8/apps-python-portmaster/releases/tag/radioport-v1.2.0)) | ⚠️ Experimental, sin probar en hardware |
| [📺 TubePort](tubeport/README.md) | YouTube con mpv + yt-dlp autoactualizable | v1.4.0 | [📦 tubeport-portmaster-v1.4.0.zip](https://github.com/Smok8/apps-python-portmaster/releases/download/tubeport-v1.4.0/tubeport-portmaster-v1.4.0.zip) ([release](https://github.com/Smok8/apps-python-portmaster/releases/tag/tubeport-v1.4.0)) | ⚠️ Experimental, sin probar en hardware |

Cada carpeta lleva su código completo, README con controles,
`COMO-SE-HIZO.md` (cómo se mejoró y por qué) y `PRUEBAS.md` (qué se
probó y qué falta). NaviPort también tiene su repo histórico propio:
[Smok8/naviport](https://github.com/Smok8/naviport).

## 📦 Instalación

Descarga el zip de la app desde su enlace **📦** de la tabla
(descarga directa; también están en [Releases](https://github.com/Smok8/apps-python-portmaster/releases),
una release experimental por app con su descripción y su zip), déjalo en
`ports/autoinstall` de la SD, abre PortMaster y se instala solo.
Requiere `python3`/`pygame` del firmware; NaviPort, RadioPort y
TubePort además Wi-Fi y `mpv`.

## 🧩 Núcleo común

Las cuatro comparten `smokcore.py` idéntico: JSON atómico con backup,
lectura tolerante, batería validada y lectura de red con tope.
Envoltorio PortMaster estándar en todas: `port.json` autoinstall,
portada 640×480 y lanzador defensivo con log.

Canal: https://t.me/smok008
