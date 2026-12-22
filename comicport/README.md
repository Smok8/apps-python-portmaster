# 📚 ComicPort v1.4.0 — por Smok

> ⚠️ **Experimental v1.4.0:** versión mejorada aún **sin probar en hardware** (RG40XX H/Knulli). Probada en taller/Oracle; si la pruebas, deja el log. Instalación: zip de la release en `ports/autoinstall`, abrir PortMaster.

| Portada | Captura |
|---|---|
| [![Portada](screenshots/cover.png)](screenshots/cover.png) | [![Captura](screenshots/screenshot.png)](screenshots/screenshot.png) |

📦 **Descarga:** [comicport-portmaster-v1.4.0.zip](https://github.com/Smok8/apps-python-portmaster/releases/download/comicport-v1.4.0/comicport-portmaster-v1.4.0.zip) · [release ComicPort v1.4.0](https://github.com/Smok8/apps-python-portmaster/releases/tag/comicport-v1.4.0) — déjalo en `ports/autoinstall`, abre PortMaster y se instala solo.

Lector de cómics y manga nativo para PortMaster: abre **CBZ** y
**CBR** desde la consola, con detección del formato real por firma
mágica (aunque la extensión mienta), miniaturas de portada, cuatro
zooms y modo manga.

> Solo necesita `python3`/`pygame` del firmware. Para CBR/7z hacen
> falta `unrar`/`7zr` si el firmware los trae; CBZ funciona sin ellos.
> Si falta algo, el lanzador lo deja en `comicport/log.txt`.

## ✨ Novedades v1.4.0

- **Progreso de lectura guardado**: `progress.json` atómico junto a
  la app. Al reabrir un cómic retomas en tu página, y el navegador
  muestra `p.N` en cada título. La clave es ruta + fecha + tamaño:
  si cambias el archivo por otra edición, no te deja en una página
  que ya no existe.
- **Límite de memoria por página**: las páginas de más de 24 MP se
  reducen por pasos antes de cachear y las de más de 64 MP se
  rechazan sin decodificar, en vez de tumbar la app por falta de RAM
  en consolas de 1 GB. Miniaturas también limitadas.
- **Envoltorio PortMaster moderno**: `port.json` v4 (autoinstall),
  portada y screenshot 640×480, lanzador defensivo con log.
- Núcleo común `smokcore.py` compartido con TubePort.

Detalle técnico en [COMO-SE-HIZO.md](COMO-SE-HIZO.md) y pruebas en
[PRUEBAS.md](PRUEBAS.md).

## 🎮 Controles

### Navegador
| Botón | Acción |
|---|---|
| Cruceta ↑/↓ | Navegar la lista |
| A | Abrir cómic (retoma tu página) |
| L1 / R1 | Saltar 10 en la lista |
| Select+Start | Salir |

### Lector
| Botón | Acción |
|---|---|
| Cruceta ←/→ | Página anterior/siguiente (invertido en modo manga) |
| Cruceta ↑/↓ | Scroll vertical (modos ancho y 2x) |
| L1 / R1 | ±10 páginas (en 2x: página anterior/siguiente) |
| X | Cambiar zoom: ancho → alto → pantalla → 2x |
| Y | Ocultar/mostrar HUD (forzado) |
| Start | Modo manga (lectura derecha→izquierda) |
| B | Volver al navegador (guarda tu página) |

## 📦 Instalación y dónde van los cómics

Con PortMaster (autoinstall) o a mano: copia `ComicPort.sh` y la
carpeta `comicport/` a `ports/`. Luego, una de dos:

1. Copia tus `.cbz`/`.cbr` en **`comicport/comics/`**, o
2. Crea `comicport/config.json` apuntando a tu carpeta:

```json
{
    "comics_dir": "/roms/comics",
    "zoom_default": "fit_width"
}
```

`zoom_default` admite `fit_width`, `fit_height`, `fit_screen` y
`zoom_2x`.

## ⚠️ Limitaciones conocidas

- Al abrir, todas las páginas del cómic se leen a RAM (comprimidas):
  un CBZ enorme sigue pesando lo suyo, aunque cada página ya no
  pueda explotar al decodificar. Lectura perezosa por página,
  pendiente.
- Una página de más de 64 MP se muestra como no cargada en vez de
  arriesgar un cierre por falta de memoria.
- La única escritura es `progress.json` (y el `log.txt` del
  lanzador). Si la tarjeta va en solo lectura, se lee igual, solo
  que no recuerda la página entre sesiones.
