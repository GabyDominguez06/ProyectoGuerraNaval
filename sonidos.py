"""
sonidos.py
Efectos de sonido para Guerra Naval usando solo la biblioteca estándar.

Los sonidos se sintetizan al iniciar (archivos .wav temporales), así que no
hace falta descargar nada.

    agua, tocado, hundido, victoria, derrota,
    colocar, error, conectado, clic        (ej: sonidos/tocado.wav)

Cualquier otro nombre (ej: sonidos/bomba.wav) queda disponible como
self.sonido.reproducir("bomba").

Formatos: .wav siempre. .mp3 y .ogg solo si instalas pygame (pip install pygame).
"""

import atexit
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
import threading

FRECUENCIA = 22050
CARPETA_PROPIA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sonidos")


# ---------- Síntesis básica ----------

def _tono(freq, dur, vol=0.5, forma="seno", fin=None):
    """Tono que baja/sube de `freq` a `fin` (si se indica), con ataque y caída."""
    n = int(FRECUENCIA * dur)
    ataque = max(1, int(0.01 * FRECUENCIA))
    salida, fase = [], 0.0
    for i in range(n):
        t = i / n
        f = freq if fin is None else freq + (fin - freq) * t
        fase += 2 * math.pi * f / FRECUENCIA
        v = math.sin(fase) if forma == "seno" else (1.0 if math.sin(fase) >= 0 else -1.0)
        env = min(1.0, i / ataque) * (1 - t)
        salida.append(v * vol * env)
    return salida


def _ruido(dur, vol=0.5, suavizado=0.0):
    """Ruido blanco; con suavizado alto suena grave (explosión / chapoteo)."""
    n = int(FRECUENCIA * dur)
    salida, previo = [], 0.0
    for i in range(n):
        previo = previo * suavizado + random.uniform(-1, 1) * (1 - suavizado)
        salida.append(previo * vol * (1 - i / n) ** 2)
    return salida


def _silencio(dur):
    return [0.0] * int(FRECUENCIA * dur)


def _concat(*pistas):
    resultado = []
    for p in pistas:
        resultado.extend(p)
    return resultado


def _mezclar(*pistas):
    largo = max(len(p) for p in pistas)
    return [sum(p[i] for p in pistas if i < len(p)) for i in range(largo)]


def _guardar_wav(ruta, muestras):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(FRECUENCIA)
        datos = b"".join(
            struct.pack("<h", int(max(-1.0, min(1.0, m)) * 32767)) for m in muestras
        )
        w.writeframes(datos)


# ---------- Catálogo de efectos ----------

def _efectos():
    return {
        # 💦 chapoteo
        "agua": lambda: _mezclar(_ruido(0.4, 1.2, 0.85), _tono(600, 0.25, 0.25, fin=200)),
        # 💥 impacto
        "tocado": lambda: _mezclar(_ruido(0.5, 1.2, 0.6), _tono(120, 0.5, 0.7, fin=40)),
        # 🔥 hundido: explosión grande + segunda explosión retrasada
        "hundido": lambda: _mezclar(
            _ruido(1.0, 1.3, 0.7),
            _tono(100, 1.0, 0.9, fin=30),
            _concat(_silencio(0.3), _ruido(0.6, 1.0, 0.8)),
        ),
        # 🏆 fanfarria ascendente
        "victoria": lambda: _concat(
            _tono(523, 0.15, 0.5), _tono(659, 0.15, 0.5),
            _tono(784, 0.15, 0.5), _tono(1047, 0.45, 0.5),
        ),
        # 💀 melodía descendente
        "derrota": lambda: _concat(
            _tono(392, 0.25, 0.5), _tono(349, 0.25, 0.5),
            _tono(311, 0.25, 0.5), _tono(262, 0.6, 0.5),
        ),
        # 🚢 colocar barco
        "colocar": lambda: _tono(200, 0.08, 0.7, fin=120),
        # ❌ acción inválida
        "error": lambda: _tono(140, 0.18, 0.3, forma="cuadrada"),
        # 🔗 conexión LAN
        "conectado": lambda: _concat(_tono(660, 0.1, 0.5), _tono(880, 0.18, 0.5)),
        # 🖱️ clic
        "clic": lambda: _tono(900, 0.03, 0.4),
        # Rugido profundo y burbujeante del Kraken
        "kraken": lambda: _mezclar(_ruido(1.8, 1.25, 0.94), _tono(72, 1.8, 0.85, fin=28),
                                     _concat(_tono(110, .45, .35, forma="cuadrada", fin=55), _silencio(.12),
                                             _tono(82, .8, .55, fin=35))),
        # Trueno grave y lluvia breve para los eventos meteorológicos.
        "tormenta": lambda: _mezclar(_ruido(1.2, 0.9, 0.97), _tono(95, 1.15, 0.75, fin=35),
                                       _concat(_silencio(.08), _ruido(.55, .55, .82))),
        # Reacciones rápidas para el modo multijugador
        "alegria": lambda: _concat(_tono(660, 0.10, 0.45), _tono(880, 0.12, 0.45), _tono(1047, 0.18, 0.45)),
        "tristeza": lambda: _concat(_tono(440, 0.18, 0.4, fin=350), _tono(330, 0.28, 0.4, fin=220)),
        "enojo": lambda: _concat(_tono(180, 0.12, 0.5, forma="cuadrada", fin=110), _tono(130, 0.18, 0.5, forma="cuadrada", fin=80)),
        "burla": lambda: _concat(_tono(740, 0.10, 0.4), _tono(520, 0.10, 0.4), _tono(740, 0.10, 0.4), _tono(520, 0.18, 0.4)),
    }


EXTENSIONES = (".wav", ".ogg", ".mp3")


class Sonidos:
    """Genera y reproduce los efectos. Nunca lanza errores si no hay audio."""

    def __init__(self, activo=True):
        self.activo = activo
        self.rutas = {}
        self._cache = {}
        self._pygame = self._iniciar_pygame()
        self._comando = self._detectar_reproductor()
        self._musica_activa = False
        self._temporizador_musica = None
        try:
            self._dir = tempfile.mkdtemp(prefix="guerra_naval_")
            atexit.register(shutil.rmtree, self._dir, True)
            for nombre, crear in _efectos().items():
                ruta = os.path.join(self._dir, nombre + ".wav")
                _guardar_wav(ruta, crear())
                self.rutas[nombre] = ruta
            # Tema ambiental original: melodía lenta con acordes suaves.
            notas = [392, 440, 523, 440, 349, 392, 494, 392,
                     330, 392, 440, 392, 294, 349, 440, 349]
            pista = []
            for i, nota in enumerate(notas):
                dur = 0.48
                tono = _tono(nota, dur, 0.16, fin=nota * 0.985)
                bajo = _tono(nota / 2, dur, 0.10, fin=nota / 2 * 0.99)
                pista.extend(_mezclar(tono, bajo))
            _guardar_wav(os.path.join(self._dir, "musica.wav"), pista)
            self.rutas["musica"] = os.path.join(self._dir, "musica.wav")
        except Exception:
            self.rutas = {}
        self._cargar_propios()

    def _cargar_propios(self):
        """Los archivos de la carpeta 'sonidos' reemplazan o amplían los efectos."""
        if not os.path.isdir(CARPETA_PROPIA):
            return
        for archivo in sorted(os.listdir(CARPETA_PROPIA)):
            nombre, ext = os.path.splitext(archivo)
            ext = ext.lower()
            if ext not in EXTENSIONES:
                continue
            if ext != ".wav" and not self._pygame:
                print(f"Aviso: {archivo} necesita pygame (pip install pygame). Se ignora.")
                continue
            self.rutas[nombre.lower()] = os.path.join(CARPETA_PROPIA, archivo)

    @staticmethod
    def _iniciar_pygame():
        try:
            import pygame
            pygame.mixer.init()
            return pygame
        except Exception:
            return None

    @staticmethod
    def _detectar_reproductor():
        if sys.platform.startswith("win"):
            return None  # se usa winsound
        if sys.platform == "darwin":
            return ["afplay"]
        for cmd in (["paplay"], ["aplay", "-q"], ["play", "-q"],
                    ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]):
            if shutil.which(cmd[0]):
                return cmd
        return None

    def iniciar_musica(self):
        """Inicia en bucle una banda sonora ambiental original."""
        if not self.activo or self._musica_activa or "musica" not in self.rutas:
            return
        self._musica_activa = True
        self._poner_musica()

    def _poner_musica(self):
        if not self._musica_activa:
            return
        ruta = self.rutas.get("musica")
        try:
            if self._pygame:
                self._pygame.mixer.music.load(ruta)
                self._pygame.mixer.music.set_volume(0.22)
                self._pygame.mixer.music.play(-1)
            elif sys.platform.startswith("win"):
                import winsound
                winsound.PlaySound(ruta, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
            elif self._comando:
                # Reproductores externos no ofrecen un bucle uniforme; pygame es la opción recomendada.
                pass
        except Exception:
            pass

    def detener_musica(self):
        self._musica_activa = False
        if self._temporizador_musica:
            self._temporizador_musica.cancel()
            self._temporizador_musica = None
        try:
            if self._pygame:
                self._pygame.mixer.music.stop()
            elif sys.platform.startswith("win"):
                import winsound
                winsound.PlaySound(None, 0)
        except Exception:
            pass

    def reproducir(self, nombre):
        if not self.activo:
            return
        ruta = self.rutas.get(nombre)
        if not ruta:
            return
        try:
            if self._pygame:
                if ruta not in self._cache:
                    self._cache[ruta] = self._pygame.mixer.Sound(ruta)
                self._cache[ruta].play()
            elif sys.platform.startswith("win"):
                import winsound
                winsound.PlaySound(ruta, winsound.SND_FILENAME | winsound.SND_ASYNC)
                if self._musica_activa:
                    duraciones = {"agua": .5, "tocado": .6, "hundido": 1.7,
                                  "victoria": .9, "derrota": 1.4, "colocar": .2,
                                  "conectado": .4, "error": .3, "kraken": 2.0}
                    if self._temporizador_musica:
                        self._temporizador_musica.cancel()
                    self._temporizador_musica = threading.Timer(
                        duraciones.get(nombre, .8), self._poner_musica)
                    self._temporizador_musica.daemon = True
                    self._temporizador_musica.start()
            elif self._comando:
                subprocess.Popen(self._comando + [ruta],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
