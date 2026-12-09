"""Perfiles, estadísticas y recompensas persistentes de Guerra Naval 2.0."""
from __future__ import annotations
import json
import os
import tempfile
from datetime import datetime

RANGOS = ((0, "Grumete"), (3, "Marinero"), (8, "Teniente"),
          (15, "Capitán"), (30, "Almirante"))

class PerfilesCapitanes:
    def __init__(self, ruta=None):
        raiz = os.path.dirname(os.path.abspath(__file__))
        self.ruta = ruta or os.path.join(raiz, "datos", "perfiles.json")
        self.datos = {"capitanes": {}}
        self._cargar()

    def _cargar(self):
        try:
            with open(self.ruta, "r", encoding="utf-8") as archivo:
                datos = json.load(archivo)
            if isinstance(datos, dict) and isinstance(datos.get("capitanes"), dict):
                self.datos = datos
        except (OSError, ValueError, TypeError):
            pass

    def _guardar(self):
        os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
        fd, temporal = tempfile.mkstemp(prefix="perfiles_", suffix=".json",
                                        dir=os.path.dirname(self.ruta))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as archivo:
                json.dump(self.datos, archivo, ensure_ascii=False, indent=2)
            os.replace(temporal, self.ruta)
        finally:
            if os.path.exists(temporal):
                os.unlink(temporal)

    def obtener(self, nombre):
        nombre = (nombre or "Capitán").strip()[:20] or "Capitán"
        base = {"victorias": 0, "derrotas": 0, "barcos_hundidos": 0,
                "medallas": [], "historial": [], "torneos_ganados": 0}
        actual = self.datos["capitanes"].setdefault(nombre, base.copy())
        for k, v in base.items():
            actual.setdefault(k, v.copy() if isinstance(v, list) else v)
        return actual

    def registrar_partida(self, nombre, victoria, barcos_hundidos=0, modo="local"):
        perfil = self.obtener(nombre)
        perfil["victorias" if victoria else "derrotas"] += 1
        perfil["barcos_hundidos"] += max(0, int(barcos_hundidos))
        perfil["historial"].append({"fecha": datetime.now().isoformat(timespec="seconds"),
                                    "resultado": "Victoria" if victoria else "Derrota",
                                    "modo": modo})
        perfil["historial"] = perfil["historial"][-50:]
        medallas = perfil["medallas"]
        if perfil["victorias"] >= 1 and "Primera victoria" not in medallas:
            medallas.append("Primera victoria")
        if perfil["victorias"] >= 10 and "Diez victorias" not in medallas:
            medallas.append("Diez victorias")
        if perfil["barcos_hundidos"] >= 25 and "Cazaflotas" not in medallas:
            medallas.append("Cazaflotas")
        self._guardar()
        return perfil

    def registrar_torneo(self, nombre):
        perfil = self.obtener(nombre)
        perfil["torneos_ganados"] += 1
        if "Campeón de torneo" not in perfil["medallas"]:
            perfil["medallas"].append("Campeón de torneo")
        self._guardar()
        return perfil

    @staticmethod
    def rango(perfil):
        victorias = int(perfil.get("victorias", 0))
        return next(nombre for minimo, nombre in reversed(RANGOS) if victorias >= minimo)

    def resumen(self, nombre):
        perfil = self.obtener(nombre)
        return {**perfil, "nombre": nombre, "rango": self.rango(perfil)}
