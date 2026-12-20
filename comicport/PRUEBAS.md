# 🧪 Pruebas — ComicPort v1.4.0

Fecha: 2026-12-17. Sin publicar y sin zip entregado: pruebas sobre la
copia en `mejoradas/comicport/` (el original v1.3.0, intacto).

## ✅ Probado

| Prueba | Cómo | Resultado |
|---|---|---|
| Sintaxis | `py_compile` de todos los `.py` (local y Oracle aarch64, Python 3.10) | OK |
| Tests unitarios | `python3 -m unittest discover -s ../tests` (24 tests entre ambas apps) | OK en local (3.12) y en el Oracle (aarch64, 3.10; 1 saltado por falta de PIL allí) |
| Progreso | guardar/restaurar página, clamp si hay menos páginas, invalidación si cambia tamaño/mtime del archivo, `progress.json` corrupto | OK |
| Dimensiones sin decodificar | cabeceras PNG/GIF/BMP construidas a mano + JPEG/WebP/PNG reales vía PIL; clasificación ok/reducir/rechazar y reducción por pasos | OK |
| Límite de memoria real | pygame real: JPEG 6000×6000 (36 MP) reducido a 3000×3000 antes de cachear; cabecera PNG 9000×9000 (81 MP) rechazada sin decodificar, con aviso en log | OK |
| Arranque real UI | pygame 2.6.1 dummy + CBZ de prueba de 6 páginas: navegador muestra `p.3` y miniatura, abre **restaurando en la página 3/6**, pasa a la 4, vuelve y `progress.json` queda en la página 4. Capturas revisadas | OK |
| Envoltorio | zip simulado en `/tmp` pasado por `autoinstall-check.py` | OK, sin avisos |
| Lanzador | arranque normal (log con GAMEDIR, pygame y avisos de `7zr`/`unrar` ausentes) y sin `.py` (log + salida 1) | OK |

## ❌ No probado (pendiente de hardware)

- **Consola real (RG40XX H / Knulli y ROCKNIX)**: autoinstall,
  portada en el frontend, gptokeyb y rótulos físicos A/B/X/Y/L1/R1,
  incluido el nuevo salto L1/R1 en el navegador.
- Cómics reales grandes y formatos CBR/7z con `unrar`/`7zr` del
  firmware (aquí no están): miniaturas y apertura de esos formatos
  sin reconfirmar en esta versión.
- Si el firmware trae PIL o no: el camino con PIL (draft JPEG) se
  probó en local; sin PIL el pico de RAM al reducir 24–64 MP existe
  aunque acotado. Comprobar en consola con una página grande y el
  log delante.
- `screenshot.png` es compuesto desde el icono, no captura real:
  sustituir por una captura de la consola antes de publicar.
