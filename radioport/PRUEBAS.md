# 🧪 Pruebas — RadioPort v1.2.0 (copia mejorada)

Fecha: 2026-12-17. Lo probado aquí es lógica y envoltorio; **nada de esto
sustituye la prueba en la RG40XX H** (rótulos físicos, Mali, audio real).

## ✅ Probado

- **py_compile** de `radio.py` y `smokcore.py`: OK en local (Python
  3.12) y en el Oracle (aarch64, Python 3.10).
- **Tests unitarios** (`radioport/tests/test_radioport.py`, pygame
  sustituido por stub, sin red): **10/10 OK** en local y en el Oracle.
  Cubren: escritura atómica + `.bak` + modo 600, `read_json` recuperando
  desde `.bak`, `truncar`, `leer_bateria`, `limited_read` (tope y
  Content-Length), migración de favoritas desde `stations.json` **con el
  MD5 de stations.json intacto**, guardar/eliminar con backup, lista
  vacía que no re-migra y `favorites.json` corrupto recuperado del `.bak`.
  Comando: `cd radioport && python3 -m unittest discover -s tests -v`
- **Lanzador** (sandbox en /tmp con entry stub y pygame stub): estructura
  con subcarpeta OK, código de salida propagado (7), gptokeyb falso
  matado por su PID sin tocar un proceso ajeno, y caso «entry ausente»
  con log escrito antes de salir con código 1. `bash -n` OK en local y
  Oracle.
- **port.json**: zip temporal en /tmp pasado por
  `~/workspace/terminal/tools/autoinstall-check.py`: **OK** (version=4,
  reqs=[], sin rutas ilegales). El zip no se entregó.
- **Oracle** (`~/mise-test/apps-python-mejoradas-2026-12-17/`): py_compile
  + tests + `bash -n` + smoke de importación bajo Xvfb con
  `SDL_VIDEODRIVER=dummy`. Ojo: el Oracle **no tiene pygame real** (ni
  pip), así que el smoke usa un stub: valida imports y lógica en aarch64,
  no el render.
- **Imágenes**: cover/screenshot 640×480 verificadas con PIL; portada
  vista a ojo.
- **Originales intactos**: `stations.json` de la copia con el mismo MD5
  que el original (`61c00a1f…`); no se escribió nada fuera de
  `mejoradas/radioport/` (salvo la copia de pruebas en el Oracle).

## ⏳ Pendiente (hardware / decisión de Smok)

- Arrancar en la RG40XX H (Knulli/ROCKNIX): autoinstall desde zip,
  portada en la app de PortMaster y en el frontend.
- Confirmar rótulos físicos A/B/X/Y contra la tabla del README y alinear
  los hints en pantalla (`[A]Play [Select]Buscar [X]Fav.`) con el `.gptk`.
- Reproducir una emisora real, cortar el Wi-Fi y ver el reintento
  (2/5/10 s) en `log.txt`; parar a mano y comprobar que no reintenta.
- Migrar con un `stations.json` de uso real (favoritas de la v1.1.0) y
  comprobar que aparecen todas en `favorites.json`.
- Sustituir `screenshot.png` (composición) por captura real de consola.
- Decidir si se publica (repo/release/Telegram) y con qué nombre de zip;
  de momento, sin publicar.
