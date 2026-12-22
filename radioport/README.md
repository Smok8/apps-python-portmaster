# 📻 RadioPort v1.2.0 (PortMaster)

> ⚠️ **Experimental v1.2.0:** versión mejorada aún **sin probar en hardware** (RG40XX H/Knulli). Probada en taller/Oracle; si la pruebas, deja el log. Instalación: zip de la release en `ports/autoinstall`, abrir PortMaster.

| Portada | Captura |
|---|---|
| [![Portada](screenshots/cover.png)](screenshots/cover.png) | [![Captura](screenshots/screenshot.png)](screenshots/screenshot.png) |

📦 **Descarga:** [radioport-portmaster-v1.2.0.zip](https://github.com/Smok8/apps-python-portmaster/releases/download/radioport-v1.2.0/radioport-portmaster-v1.2.0.zip) · [release RadioPort v1.2.0](https://github.com/Smok8/apps-python-portmaster/releases/tag/radioport-v1.2.0) — déjalo en `ports/autoinstall`, abre PortMaster y se instala solo.

Radio online para consolas Linux con PortMaster, de **Smok**. Busca emisoras
con [Radio Browser](https://www.radio-browser.info/), guarda tus favoritas
y reproduce los streams con mpv viendo los metadatos ICY (emisora/canción).

> Copia mejorada a partir de la v1.1.0, **experimental, sin probar aún en hardware**. El cómo
> está en [COMO-SE-HIZO.md](COMO-SE-HIZO.md) y las pruebas en
> [PRUEBAS.md](PRUEBAS.md).

![Portada](radioport/cover.png)

## ✨ Qué trae la v1.2.0

- **Favoritas separadas y a salvo**: viven en `radioport/favorites.json`
  con escritura atómica (temporal + rename) y copia `favorites.json.bak`.
  Un corte de luz guardando ya no corrompe la lista, y actualizar el
  paquete no las pisa. La primera vez se migran automáticamente desde el
  `stations.json` de la v1.1.0, sin perder ninguna.
- **`stations.json` intacto**: queda como lista de emisoras de serie, solo
  lectura; la app ya no lo reescribe nunca.
- **Reintento de stream**: si mpv muere solo (corte de red o del servidor),
  se relanza la misma emisora hasta 3 veces con espera de 2/5/10 s.
  Parar a mano no reintenta.
- **Envoltorio PortMaster estándar**: `port.json` (autoinstall), portada y
  screenshot 640×480, `gameinfo.xml` y lanzador defensivo con log.
- **Núcleo común `smokcore.py`**: JSON atómico, batería, truncado de texto
  y lectura HTTP con tope, compartido con NaviPort.

## 🕹️ Controles

Mapeo en `radioport/radioport.gptk` (gptokeyb → teclas → app). Cadena tal
cual quedó de la v1.1.0, pendiente de confirmar rótulos físicos en consola:

| Acción en la app | Tecla | Entrada gptk |
|---|---|---|
| Moverse / cambiar pestaña | Cruceta | `up/down/left/right` |
| Reproducir / confirmar en teclado | Enter | `b` |
| Detener / volver | Backspace | `a` |
| Buscar (teclado virtual) | `a` | `x` |
| Favorita sí/no | `f` | `y` |
| Pausa | Space | `start` |
| Volumen − / + | PageDown / PageUp | `l1` / `r1` |
| Salir | — | Select+Start (gptokeyb) |

⚠️ Los hints en pantalla de la v1.1.0 dicen `[A]Play [Select]Buscar
[X]Fav.`, que no casa del todo con la tabla anterior; queda como pendiente
de alinear tras confirmar los rótulos en hardware (ver PRUEBAS.md).

## 📦 Instalación

Requiere Wi-Fi y que el firmware traiga `python3`, `pygame` y `mpv`
(`amixer` para el volumen). Con el zip de la release: déjalo en la carpeta
de autoinstall de PortMaster y abre PortMaster. Estructura instalada:

```
ports/
├── RadioPort.sh
└── radioport/
    ├── radio.py  smokcore.py  radioport.gptk
    ├── stations.json     # emisoras de serie (solo lectura)
    ├── favorites.json    # tus favoritas (se crea/migra al arrancar)
    ├── cover.png  screenshot.png
    └── log.txt           # log del lanzador y de la app
```

Si no arranca, mira `radioport/log.txt`: el lanzador anota ahí el GAMEDIR
detectado y el chequeo de dependencias antes de cualquier salida.

## 🔧 Ajustes

- Reintentos de stream: `ESPERAS_REINTENTO` en `radio.py` (tupla de
  esperas en segundos; su longitud es el número de reintentos).
- Tope de respuesta de Radio Browser: 2 MB en `_rb_request` (`radio.py`).
- Volumen inicial y paso: variables `volumen`/`cambio_vol` en `radio.py`.
