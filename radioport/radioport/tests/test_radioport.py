"""Tests de RadioPort mejorado: smokcore + favoritas atómicas/migración.
Ejecutar: python3 -m unittest discover -s tests -v   (desde radioport/)
No necesita pygame real ni red: se sustituye pygame por un stub.
"""
import hashlib, io, json, os, sys, tempfile, unittest
from unittest import mock

sys.modules.setdefault("pygame", mock.MagicMock())
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import smokcore
import radio


class FakeResp:
    def __init__(self, data, headers=None):
        self._buf = io.BytesIO(data); self.headers = headers or {}
    def read(self, n=-1): return self._buf.read(n)


class TestSmokcore(unittest.TestCase):
    def test_atomic_write_y_backup(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "x.json")
            smokcore.atomic_write_json(p, [{"a": 1}])
            smokcore.atomic_write_json(p, [{"a": 2}], backup=True)
            self.assertEqual(smokcore.read_json(p), [{"a": 2}])
            self.assertEqual(smokcore.read_json(p + ".bak"), [{"a": 1}])
            self.assertEqual([f for f in os.listdir(td) if f.startswith(".tmp")], [])

    def test_atomic_write_modo_600(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "c.json")
            smokcore.atomic_write_json(p, {}, mode=0o600)
            self.assertEqual(os.stat(p).st_mode & 0o777, 0o600)

    def test_read_json_corrupto_usa_bak(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "x.json")
            smokcore.atomic_write_json(p, [1]); smokcore.atomic_write_json(p, [2], backup=True)
            with open(p, "w") as f: f.write("{corrupto")
            self.assertEqual(smokcore.read_json(p, default=[]), [1])
            self.assertEqual(smokcore.read_json(os.path.join(td, "no.json"), default="d"), "d")

    def test_truncar(self):
        self.assertEqual(smokcore.truncar("hola", 10), "hola")
        self.assertEqual(smokcore.truncar("hola mundo", 7), "hola...")
        self.assertEqual(smokcore.truncar("hola", 3), "hol")
        self.assertEqual(smokcore.truncar(None, 5), "")

    def test_leer_bateria(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "capacity")
            with open(p, "w") as f: f.write("87\n")
            self.assertEqual(smokcore.leer_bateria([p]), "87%")
            self.assertEqual(smokcore.leer_bateria([os.path.join(td, "no")]), "??")

    def test_limited_read(self):
        self.assertEqual(smokcore.limited_read(FakeResp(b"abc"), 10), b"abc")
        self.assertIsNone(smokcore.limited_read(FakeResp(b"x" * 100), 10))
        self.assertIsNone(smokcore.limited_read(
            FakeResp(b"abc", {"Content-Length": "999"}), 10))


class TestFavoritas(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.stations = os.path.join(self.td.name, "stations.json")
        self.favs = os.path.join(self.td.name, "favorites.json")
        self.serie = [{"name": "Serie", "url": "https://ejemplo/serie.mp3",
                       "tags": "pop", "country": "ES", "bitrate": 128}]
        with open(self.stations, "w") as f: json.dump(self.serie, f)
        with open(self.stations, "rb") as f: self.hash_serie = hashlib.md5(f.read()).hexdigest()
        self._old = (radio.STATIONS_PATH, radio.FAVORITES_PATH)
        radio.STATIONS_PATH, radio.FAVORITES_PATH = self.stations, self.favs

    def tearDown(self):
        radio.STATIONS_PATH, radio.FAVORITES_PATH = self._old
        self.td.cleanup()

    def assertSerieIntacta(self):
        with open(self.stations, "rb") as f:
            self.assertEqual(hashlib.md5(f.read()).hexdigest(), self.hash_serie)

    def test_migracion_desde_stations_sin_tocarlo(self):
        favs = radio.cargar_favoritas()
        self.assertEqual([f["name"] for f in favs], ["Serie"])
        self.assertTrue(os.path.exists(self.favs))
        with open(self.favs) as f: self.assertEqual(json.load(f)[0]["url"], self.serie[0]["url"])
        self.assertSerieIntacta()

    def test_guardar_y_eliminar_atomico_con_bak(self):
        radio.cargar_favoritas()  # migra
        self.assertTrue(radio.guardar_favorita(
            {"name": "Nueva", "url": "https://ejemplo/nueva.mp3"}))
        self.assertFalse(radio.guardar_favorita(
            {"name": "Dup", "url": "https://ejemplo/nueva.mp3"}))
        self.assertEqual(len(radio.cargar_favoritas()), 2)
        self.assertTrue(os.path.exists(self.favs + ".bak"))  # estado anterior
        self.assertTrue(radio.eliminar_favorita("https://ejemplo/nueva.mp3"))
        self.assertEqual([f["name"] for f in radio.cargar_favoritas()], ["Serie"])
        self.assertSerieIntacta()

    def test_lista_vacia_no_remigra(self):
        radio.cargar_favoritas()
        radio.eliminar_favorita(self.serie[0]["url"])
        self.assertEqual(radio.cargar_favoritas(), [])  # vaciado a propósito
        self.assertSerieIntacta()

    def test_favorites_corrupto_recupera_bak(self):
        radio.cargar_favoritas()
        radio.guardar_favorita({"name": "Nueva", "url": "https://ejemplo/n.mp3"})
        with open(self.favs, "w") as f: f.write("###")
        self.assertEqual([f["name"] for f in radio.cargar_favoritas()], ["Serie"])


if __name__ == "__main__":
    unittest.main()
