# 🐍 Apps Python para PortMaster — por Smok

Colección de apps propias en **Python + pygame/SDL2** para consolas
portátiles Linux con PortMaster (Knulli, ROCKNIX…): música, cómics,
radio y vídeo sin salir de la consola.

> ⚠️ **Experimental:** estas versiones mejoradas aún **no están probadas
> en hardware** (RG40XX H/Knulli). Están probadas en taller/Oracle;
> pendiente autoinstall, rótulos físicos, reproducción real y red en
> consola. Si las pruebas, deja el log de cada app.

![NaviPort](naviport/screenshots/cover.png)
![ComicPort](comicport/screenshots/cover.png)
![RadioPort](radioport/screenshots/cover.png)
![TubePort](tubeport/screenshots/cover.png)

## 📱 Las apps

| App | Qué hace | Versión | Estado |
|---|---|---|---|
| [🧭 NaviPort](naviport/README.md) | Cliente Navidrome/Subsonic, streaming con mpv, carátulas solo en RAM | v0.5.0 | ⚠️ Experimental, sin probar en hardware |
| [📚 ComicPort](comicport/README.md) | Lector CBZ/CBR con zooms y modo manga | v1.4.0 | ⚠️ Experimental, sin probar en hardware |
| [📻 RadioPort](radioport/README.md) | Radio online con Radio Browser + mpv y favoritas | v1.2.0 | ⚠️ Experimental, sin probar en hardware |
| [📺 TubePort](tubeport/README.md) | YouTube con mpv + yt-dlp autoactualizable | v1.4.0 | ⚠️ Experimental, sin probar en hardware |

Cada carpeta lleva su código completo, README con controles,
`COMO-SE-HIZO.md` (cómo se mejoró y por qué) y `PRUEBAS.md` (qué se
probó y qué falta). NaviPort también tiene su repo histórico propio:
[Smok8/naviport](https://github.com/Smok8/naviport).

## 📦 Instalación

Descarga el zip de la app en su release de este repo, déjalo en
`ports/autoinstall` de la SD, abre PortMaster y se instala solo.
Requiere `python3`/`pygame` del firmware; NaviPort, RadioPort y
TubePort además Wi-Fi y `mpv`.

## 🧩 Núcleo común

Las cuatro comparten `smokcore.py` idéntico: JSON atómico con backup,
lectura tolerante, batería validada y lectura de red con tope.
Envoltorio PortMaster estándar en todas: `port.json` autoinstall,
portada 640×480 y lanzador defensivo con log.

Canal: https://t.me/smok008
