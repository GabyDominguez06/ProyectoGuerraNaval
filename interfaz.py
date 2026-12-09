"""
interfaz grafica del juego Guerra Naval hecha con tkinter
El archivo juego.py abre esta interfaz
"""
import math
import queue
import tkinter as tk
from tkinter import messagebox, simpledialog
from types import SimpleNamespace

from game_logic import (
    TAMANO, AGUA, BARCO, TOCADO, FALLO, HUNDIDO, FLOTA, PUERTO,
    Tablero, PartidaLocal, describir_jugada, limpiar_nombre,
    RES_AGUA, RES_HUNDIDO, RES_KRAKEN, RES_KRAKEN_MUERTO, KRAKEN_VIDA, FRASES,
)
from server import ServidorJuego
from client import ClienteJuego
from sonidos import Sonidos
from perfil import PerfilesCapitanes

# ------------------- Estilo------------------
CELDA = 36
MARGEN = 26
FONDO = "#0b2239"
PANEL = "#12304d"
TEXTO = "#eaf2f8"
ACENTO = "#f5b041"
COLOR_AGUA = "#2a7ab0"
COLOR_BARCO = "#8d99a6"
COLOR_TOCADO = "#c0392b"
COLOR_HUNDIDO = "#641e16"
COLOR_LINEA = "#154360"
AGUA_CLARA = "#3a9ad0"      #colores del mar (arriba claro, abajo oscuro)
AGUA_OSCURA = "#1b5e8e"
COLOR_OLA = "#8cc8ea"
REJILLA = "#2f7fb3"
PASOS_EXPLOSION = 10        #cuadros que dura una explosion (cada uno ~60 ms)
PASOS_KRAKEN = 14           #cuadros que dura que el Kraken emerja o se hunda
PASOS_NADO = 14             #cuadros que dura el nado del Kraken a su nueva zona
FUENTE = ("Times New Roman", 11)
FUENTE_NEGRITA = ("Times New Roman", 11, "bold")

REGLAS = (
    "Cada jugador tiene un tablero de 10x10 y una flota de 5 barcos:\n"
    "Portaaviones (5), Acorazado (4), Crucero (3), Submarino (3) y Destructor (2).\n\n"
    "1. Coloca tus barcos (horizontal o vertical, sin cruzarse).\n"
    "2. Por turnos, haz clic en una casilla del tablero ENEMIGO para disparar.\n"
    "3. Verás si fue agua, tocado o hundido.\n"
    "4. Gana quien hunda primero todos los barcos del rival.\n\n"
    "Mar azul = sin explorar, ondas blancas = agua, fuego = tocado, "
    "barco oscuro = hundido, barcos grises = los tuyos.\n\n"
    "¡La venganza del Kraken! (modo local y modo en red)\n"
    "Después de unos turnos puede despertar un Kraken (zona morada de 2x2) con 5 de vida.\n"
    "Disparen a su zona para golpearlo, ¡pero nada y cambia de lugar en cada turno!\n"
    "Cada 2 turnos ataca un barco de cualquiera de los dos.\n"
    "Puede aparecer hasta dos veces por partida.\n"
    "Si lo derrotan, ¡los héroes del océano salvan la flota!\n\n"
    "En modo red puedes enviar frases y emojis al otro jugador con el botón 💬 Frases."
)

def boton(master, texto, comando, ancho=None):
    return tk.Button(master, text=texto, command=comando, font=FUENTE_NEGRITA, bg=ACENTO,
                     fg="#1b1b1b", activebackground="#f8c471", relief="flat",
                     padx=12, pady=6, width=ancho)

def etiqueta_texto(master, texto, tam=11, negrita=False, color=TEXTO, fondo=FONDO):
    return tk.Label(master, text=texto, font=("Times New Roman", tam, "bold" if negrita else "normal"),
                    fg=color, bg=fondo)

def mezclar(c1, c2, t):
    """Color intermedio entre c1 y c2 (t de 0 a 1). Colores en formato '#rrggbb'"""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def celdas_de(tablero):
    """Casillas de cada barco de un Tablero (para dibujar los barcos exactos)"""
    return [b["celdas"] for b in tablero.barcos]

# --------------Tablero dibujado------------
class TableroVista(tk.Canvas):
    def __init__(self, master, al_hacer_clic=None, al_pasar=None):
        lado = MARGEN + TAMANO * CELDA + 2
        super().__init__(master, width=lado, height=lado, bg=FONDO, highlightthickness=0)
        self.codigo = AGUA * (TAMANO * TAMANO)
        self.preview = None   
        self.ultima = None    
        self.al_hacer_clic = al_hacer_clic
        self.al_pasar = al_pasar
        self.barcos = None    #opcional: casillas exactas de cada barco (si no, se deducen del tablero)
        self.explosiones = [] #explosiones en curso: [fila, col, paso, tipo]
        self.ticks = 0        #contador del reloj de animacion
        self.kraken = None    #KRAKEN: casillas que ocupa (o None si no hay Kraken)
        self.fase = 0         #KRAKEN: cambia para mover los tentaculos y las llamas
        self.vivo = True      #False cuando se destruye el widget (para parar la animacion)
        self.golpe = 0        #KRAKEN: cuadros que se pone rojo despues de un golpe
        self.emerge = None    #KRAKEN: avance de su aparicion (None = ya esta completo)
        self.hundiendo = None #KRAKEN: [casillas, avance] mientras se hunde al morir
        self.nadando = None   #KRAKEN: [dx, dy, avance] mientras nada hacia su nueva zona
        self.tormenta = False
        self.sacudida = 0
        self.bind("<Button-1>", self._clic)
        self.bind("<Motion>", self._mover)
        self.bind("<Leave>", self._salir)
        self.bind("<Destroy>", self._destruido)
        self.dibujar()
        self._animar()

    def _destruido(self, evento):
        self.vivo = False

    def _animar(self):
        """Reloj de animaciones (cada 60 ms): avanza las explosiones y mueve al Kraken"""
        if not self.vivo:
            return
        self.ticks += 1
        cambio = False
        if self.explosiones:
            for e in self.explosiones:
                e[2] += 1
            self.explosiones = [e for e in self.explosiones if e[2] <= PASOS_EXPLOSION]
            cambio = True
        if self.kraken and self.ticks % 8 == 0:
            self.fase += 1
        if self.kraken and self.ticks % 2 == 0:      #los tentaculos se mueven suave
            cambio = True
        if self.tormenta and self.ticks % 2 == 0:
            cambio = True
        if self.sacudida > 0:
            self.sacudida -= 1
            cambio = True
        if self.golpe > 0:
            self.golpe -= 1
            cambio = True
        if self.emerge is not None:
            self.emerge += 1
            if self.emerge >= PASOS_KRAKEN:
                self.emerge = None
            cambio = True
        if self.hundiendo:
            self.hundiendo[1] += 1
            if self.hundiendo[1] >= PASOS_KRAKEN:
                self.hundiendo = None
            cambio = True
        if self.nadando:
            self.nadando[2] += 1
            if self.nadando[2] >= PASOS_NADO:
                self.nadando = None
            cambio = True
        if cambio:
            self.dibujar()
        self.after(60, self._animar)

    def explotar(self, fila, col, tipo):
        """Lanza una explosion animada en esa casilla (tipo: AGUA, TOCADO, HUNDIDO, KRAKEN...)"""
        self.explosiones.append([fila, col, 0, tipo])
        if tipo in (RES_KRAKEN, RES_KRAKEN_MUERTO):
            self.golpe = 5                     #el Kraken se pone rojo un momento

    def emerger(self):
        """KRAKEN: animacion de aparicion (sale del agua creciendo)"""
        self.emerge = 0

    def poner_tormenta(self, activa):
        """Activa un filtro meteorológico puramente visual."""
        self.tormenta = bool(activa)
        self.dibujar()

    def sacudir(self, intensidad=6):
        """Pequeña sacudida cinematográfica del tablero, sin afectar la lógica."""
        self.sacudida = max(self.sacudida, int(intensidad))
        self.dibujar()

    @staticmethod
    def _centro_zona(casillas):
        """Centro (x, y) en pixeles de una zona de casillas"""
        filas = [f for f, c in casillas]
        cols = [c for f, c in casillas]
        return MARGEN + (min(cols) + 1) * CELDA, MARGEN + (min(filas) + 1) * CELDA

    def nadar_kraken(self, desde, hasta):
        """KRAKEN: animacion de nado, el monstruo se desliza de la zona 'desde' a la zona 'hasta'"""
        x0, y0 = self._centro_zona(desde)
        x1, y1 = self._centro_zona(hasta)
        self.nadando = [x0 - x1, y0 - y1, 0]       #distancia que le falta recorrer

    def hundir_kraken(self, casillas):
        """KRAKEN: animacion de derrota (se encoge y se hunde)"""
        self.hundiendo = [set(casillas), 0]

    def celda_en(self, x, y):
        col = (x - MARGEN) // CELDA
        fila = (y - MARGEN) // CELDA
        if 0 <= fila < TAMANO and 0 <= col < TAMANO:
            return int(fila), int(col)
        return None

    def _clic(self, evento):
        celda = self.celda_en(evento.x, evento.y)
        if celda and self.al_hacer_clic:
            self.al_hacer_clic(celda[0], celda[1])

    def _mover(self, evento):
        self.ultima = self.celda_en(evento.x, evento.y)
        if self.al_pasar:
            self.al_pasar(self.ultima)

    def _salir(self, evento):
        self.ultima = None
        if self.al_pasar:
            self.al_pasar(None)

    def mostrar(self, codigo):
        self.codigo = codigo
        self.dibujar()

    def dibujar(self):
        self.delete("all")
        for i in range(TAMANO):
            centro = MARGEN + i * CELDA + CELDA / 2
            self.create_text(centro, MARGEN / 2, text=str(i + 1), fill=TEXTO, font=("Times New Roman", 9, "bold"))
            self.create_text(MARGEN / 2, centro, text=chr(ord("A") + i), fill=TEXTO, font=("Times New Roman", 9, "bold"))

        self._dibujar_agua()
        if self.tormenta:
            self.create_rectangle(MARGEN, MARGEN, MARGEN + TAMANO * CELDA,
                                  MARGEN + TAMANO * CELDA, fill="#071522", stipple="gray50", outline="")
            for i in range(18):
                x = MARGEN + ((i * 47 + self.ticks * 3) % (TAMANO * CELDA))
                y = MARGEN + ((i * 71 + self.ticks * 5) % (TAMANO * CELDA))
                self.create_line(x, y, x - 7, y + 15, fill="#a9cce3", width=1)
            if self.ticks % 18 < 3:
                self.create_line(MARGEN + 210, MARGEN + 10, MARGEN + 185, MARGEN + 95,
                                 MARGEN + 235, MARGEN + 145, fill="#fff3b0", width=3, smooth=True)
        for casillas, horizontal in self._grupos_barcos():
            self._dibujar_barco(casillas, horizontal)

        for f in range(TAMANO):
            for c in range(TAMANO):
                simbolo = self.codigo[f * TAMANO + c]
                cx, cy = MARGEN + c * CELDA + CELDA / 2, MARGEN + f * CELDA + CELDA / 2
                if simbolo == TOCADO:
                    self._llama(cx, cy, 1.0)
                elif simbolo == HUNDIDO:
                    self._llama(cx, cy, 0.7)
                elif simbolo == FALLO:      #disparo al agua: ondas
                    self.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, outline="white", width=2)
                    self.create_oval(cx - 11, cy - 11, cx + 11, cy + 11, outline="#d6eaf8")

        if self.kraken:
            esc = 1.0
            if self.emerge is not None:
                esc = 0.15 + 0.85 * self.emerge / PASOS_KRAKEN
            desp = (0, 0)
            if self.nadando:                     #va deslizandose hacia su nueva zona
                falta = (1 - self.nadando[2] / PASOS_NADO) ** 2
                desp = (self.nadando[0] * falta, self.nadando[1] * falta)
            self._dibujar_kraken(self.kraken, esc, False, desp)
        if self.hundiendo:
            casillas, paso = self.hundiendo
            self._dibujar_kraken(casillas, max(0.05, 1 - paso / PASOS_KRAKEN), True)

        for e in self.explosiones:
            self._dibujar_explosion(e)

        if self.preview:
            casillas, valido = self.preview
            color = "#2ecc71" if valido else "#e74c3c"
            for f, c in casillas:
                if 0 <= f < TAMANO and 0 <= c < TAMANO:
                    x0, y0 = MARGEN + c * CELDA, MARGEN + f * CELDA
                    self.create_rectangle(x0 + 2, y0 + 2, x0 + CELDA - 2, y0 + CELDA - 2,
                                          outline=color, width=3)
        if self.sacudida > 0:
            desplazamientos = (3, -3, 2, -2)
            self.move("all", desplazamientos[self.ticks % len(desplazamientos)], 0)

    # ---- mar ----
    def _dibujar_agua(self):
        """Mar: se oscurece hacia abajo, con cuadricula suave y olitas en cada casilla"""
        mov = 3 if (self.kraken and self.fase % 2) else 0    #las olas se mueven cuando hay Kraken
        for f in range(TAMANO):
            for c in range(TAMANO):
                x0, y0 = MARGEN + c * CELDA, MARGEN + f * CELDA
                t = f / (TAMANO - 1)
                if (f + c) % 2:
                    t = min(1, t + 0.06)
                self.create_rectangle(x0, y0, x0 + CELDA, y0 + CELDA,
                                      fill=mezclar(AGUA_CLARA, AGUA_OSCURA, t), outline=REJILLA)
                wy = y0 + 9 + ((f * 5 + c * 3) % 4) * 6
                ox = x0 + 4 + (f * 3 + c * 7) % 6 + mov
                self.create_line(ox, wy, ox + 6, wy - 3, ox + 12, wy, ox + 18, wy - 3,
                                 fill=COLOR_OLA, smooth=True)

    # ---- barcos ----
    def _grupos_barcos(self):
        """Devuelve [(casillas, horizontal)] con los barcos que hay que dibujar.
        Si se conocen las posiciones exactas (self.barcos) se usan; si no, se deducen
        mirando las casillas vecinas (asi funciona tambien en el modo LAN)"""
        T = TAMANO
        S = {(f, c) for f in range(T) for c in range(T)
             if self.codigo[f * T + c] in (BARCO, TOCADO, HUNDIDO)}
        if self.barcos:
            return [(list(cs), len(cs) < 2 or cs[0][0] == cs[1][0])
                    for cs in self.barcos if all(x in S for x in cs)]
        horiz, vert = set(), set()
        for f, c in S:
            h = (f, c - 1) in S or (f, c + 1) in S
            v = (f - 1, c) in S or (f + 1, c) in S
            (vert if v and not h else horiz).add((f, c))
        grupos = []
        for f, c in sorted(horiz):
            if (f, c - 1) in horiz:
                continue
            cs = [(f, c)]
            while (f, cs[-1][1] + 1) in horiz:
                cs.append((f, cs[-1][1] + 1))
            grupos.append((cs, True))
        for f, c in sorted(vert):
            if (f - 1, c) in vert:
                continue
            cs = [(f, c)]
            while (cs[-1][0] + 1, c) in vert:
                cs.append((cs[-1][0] + 1, c))
            grupos.append((cs, False))
        return grupos

    def _dibujar_barco(self, casillas, horizontal):
        """Barco visto desde arriba: casco con proa en punta, cubierta y cabinas"""
        n = len(casillas)
        hundido = all(self.codigo[f * TAMANO + c] == HUNDIDO for f, c in casillas)
        x0 = MARGEN + min(c for f, c in casillas) * CELDA
        y0 = MARGEN + min(f for f, c in casillas) * CELDA
        L, M = n * CELDA, CELDA      #largo y ancho del barco

        def pts(lista):              #convierte (largo, ancho) en coordenadas del canvas
            salida = []
            for u, v in lista:
                salida += [x0 + u, y0 + v] if horizontal else [x0 + v, y0 + u]
            return salida

        casco = "#4a3b38" if hundido else "#7f8c8d"
        cubierta = "#33302f" if hundido else "#aab7b8"
        cabina = "#252525" if hundido else "#5d6d7e"
        self.create_polygon(*pts([(3, 7), (L - 16, 7), (L - 3, M / 2), (L - 16, M - 7), (3, M - 7)]),
                            fill=casco, outline="#1b2631", width=2)
        self.create_polygon(*pts([(8, 12), (L - 18, 12), (L - 10, M / 2), (L - 18, M - 12), (8, M - 12)]),
                            fill=cubierta, outline="")
        if n == 5 and not hundido:   #el portaaviones tiene pista
            self.create_line(*pts([(14, M / 2), (L - 26, M / 2)]), fill="white", dash=(4, 3))
        for u in ([L * 0.35] if n == 2 else [L * 0.30, L * 0.58]):
            self.create_rectangle(*pts([(u - 7, M / 2 - 5), (u + 7, M / 2 + 5)]), fill=cabina, outline="")

    def _llama(self, cx, cy, escala):
        """Llama sobre una casilla tocada (se mueve un poco con self.fase)"""
        j = self.fase % 3
        s = escala
        self.create_polygon(cx - 9 * s, cy + 10, cx - 6 * s, cy - 1 - j, cx - 2 * s, cy + 3,
                            cx, cy - 12 * s - j, cx + 3 * s, cy + 1, cx + 7 * s, cy - 5 + j,
                            cx + 9 * s, cy + 10, fill="#e67e22", outline="")
        self.create_polygon(cx - 5 * s, cy + 10, cx - 1 * s, cy, cx + 1 * s, cy - 6 * s - j,
                            cx + 4 * s, cy + 10, fill="#f4d03f", outline="")

    # ---- explosiones ----
    def _dibujar_explosion(self, e):
        """Un cuadro de la animacion: bola de fuego que crece con chispas
        (o anillos blancos si fue agua, o morado si fue el Kraken)"""
        f, c, paso, tipo = e
        cx, cy = MARGEN + c * CELDA + CELDA / 2, MARGEN + f * CELDA + CELDA / 2
        t = paso / PASOS_EXPLOSION           #avance de 0 a 1
        if tipo == RES_AGUA:
            for retraso in (0.0, 0.3):
                tt = t - retraso
                if tt > 0:
                    r = 4 + 22 * tt
                    self.create_oval(cx - r, cy - r, cx + r, cy + r, outline="white",
                                     width=max(1, int(4 * (1 - tt))))
            return
        if tipo in (RES_KRAKEN, RES_KRAKEN_MUERTO):
            fuera, medio, centro = "#8e44ad", "#d2b4de", "#ffffff"
        else:
            fuera, medio, centro = "#e74c3c", "#f5b041", "#fcf3cf"
        escala = {RES_HUNDIDO: 1.6, RES_KRAKEN: 1.3, RES_KRAKEN_MUERTO: 2.2}.get(tipo, 1.0)
        r = (6 + 22 * t) * escala
        if t < 0.75:                         #bola de fuego
            self.create_oval(cx - r, cy - r, cx + r, cy + r,
                             fill=fuera if t > 0.4 else medio, outline="")
            r2 = r * 0.65 * (1 - 0.4 * t)
            self.create_oval(cx - r2, cy - r2, cx + r2, cy + r2,
                             fill=medio if t > 0.6 else centro, outline="")
        else:                                #se apaga: solo queda el anillo
            self.create_oval(cx - r, cy - r, cx + r, cy + r, outline=fuera, width=2)
        for i in range(10):                  #chispas
            ang = i * math.pi / 5 + t
            d1, d2 = r * 0.9, r * (1.2 + 0.5 * t)
            self.create_line(cx + d1 * math.cos(ang), cy + d1 * math.sin(ang),
                             cx + d2 * math.cos(ang), cy + d2 * math.sin(ang),
                             fill=centro, width=2)

    def _dibujar_kraken(self, casillas, escala=1.0, rojo=False, desp=(0, 0)):
        """KRAKEN: monstruo marino. Espuma y sombra en el agua, 8 tentaculos con ventosas que
        ondulan, cuerpo con brillo, ojos amarillos enojados y boca con colmillos.
        escala < 1 sirve para la aparicion y el hundimiento; rojo = recibio un golpe"""
        filas = [f for f, c in casillas]
        cols = [c for f, c in casillas]
        cx = MARGEN + min(cols) * CELDA + CELDA      #centro de la zona 2x2
        cy = MARGEN + min(filas) * CELDA + CELDA
        cx += desp[0] + 3 * math.sin(self.ticks * 0.11)    #nado hacia la nueva zona + vaiven suave
        cy += desp[1] + 3 * math.sin(self.ticks * 0.15)
        s = escala * 1.2                             #tamaño del monstruo (sobresale un poco de la zona)
        herido = rojo or self.golpe > 0
        fase = self.ticks * 0.3                      #fase de la ondulacion

        # espuma: anillos que se abren alrededor y una sombra oscura en el agua
        for k in range(3):
            r = (CELDA * 0.95 + (self.ticks * 0.8 + k * 8) % 24) * s
            self.create_oval(cx - r, cy - r * 0.8, cx + r, cy + r * 0.8, outline="#d6eaf8")
        self.create_oval(cx - 36 * s, cy - 28 * s, cx + 36 * s, cy + 32 * s,
                         fill="#0e3556", outline="#08233c", width=2)

        # 8 tentaculos que salen del cuerpo y ondulan
        color_t = "#b03a2e" if herido else "#7d3c98"
        color_v = "#f5b7b1" if herido else "#e8b4d9"
        n, tramos = 8, 10
        for i in range(n):
            base = i * 2 * math.pi / n + 0.2
            puntos = []
            for k in range(tramos + 1):
                u = k / tramos
                r = (12 + 40 * u) * s
                ang = base + 0.5 * (0.3 + u) * math.sin(fase * 1.3 + i * 1.7 + u * 3.5)
                puntos.append((cx + r * math.cos(ang), cy + r * 0.85 * math.sin(ang), u))
            for (xa, ya, u), (xb, yb, _) in zip(puntos, puntos[1:]):
                self.create_line(xa, ya, xb, yb, width=max(2, (11 * (1 - u) + 2) * s),
                                 fill=color_t, capstyle="round")
            for x, y, u in puntos[3:-1:2]:           #ventosas
                rv = max(1, 2.2 * (1 - 0.6 * u) * s)
                self.create_oval(x - rv, y - rv, x + rv, y + rv, fill=color_v, outline="")

        # cuerpo (manto) con brillo y manchas
        oscuro = "#922b21" if herido else "#4a1a6b"
        claro = "#e6786c" if herido else "#8e44ad"
        self.create_oval(cx - 25 * s, cy - 31 * s, cx + 25 * s, cy + 16 * s,
                         fill=oscuro, outline="#1b0a24", width=2)
        self.create_oval(cx - 18 * s, cy - 27 * s, cx + 4 * s, cy - 10 * s, fill=claro, outline="")
        for dx, dy in ((10, -22), (15, -11), (-2, -27), (-15, -14)):
            self.create_oval(cx + (dx - 3) * s, cy + (dy - 3) * s,
                             cx + (dx + 3) * s, cy + (dy + 3) * s, fill=claro, outline="")

        # ojos amarillos con pupila vertical y cejas enojadas
        for dx in (-11, 11):
            ex, ey = cx + dx * s, cy - 4 * s
            self.create_oval(ex - 8 * s, ey - 7 * s, ex + 8 * s, ey + 7 * s,
                             fill="#f7dc6f", outline="#1b1b1b", width=2)
            self.create_oval(ex - 2 * s, ey - 6 * s, ex + 2 * s, ey + 6 * s, fill="black", outline="")
            fuera = ex + (-10 if dx < 0 else 10) * s
            dentro = ex + (8 if dx < 0 else -8) * s
            self.create_line(fuera, ey - 11 * s, dentro, ey - 4 * s, width=max(2, 3 * s), fill="#1b0a24")

        # boca con colmillos
        self.create_oval(cx - 8 * s, cy + 5 * s, cx + 8 * s, cy + 14 * s, fill="#1b0a24", outline="")
        for dx in (-4, 4):
            self.create_polygon(cx + (dx - 1.5) * s, cy + 6 * s, cx + (dx + 1.5) * s, cy + 6 * s,
                                cx + dx * s, cy + 11 * s, fill="white", outline="")


# ---------------Pantallas------------
class PantallaMenu(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=FONDO)
        cabecera = tk.Frame(self, bg=PANEL, highlightthickness=2, highlightbackground=ACENTO)
        cabecera.pack(pady=(42, 22), ipadx=28, ipady=15)
        etiqueta_texto(cabecera, "⚔  GUERRA NAVAL  ⚔", 38, True, ACENTO, PANEL).pack(pady=(8, 5))
        etiqueta_texto(cabecera, "¡Hunde la flota enemiga antes de que hunda la tuya!", 15, False, TEXTO, PANEL).pack(pady=(0, 8))
        menu = tk.Frame(self, bg=FONDO)
        menu.pack(pady=8)
        opciones = [
            ("⚓   Jugar en modo local (2 jugadores)", app.iniciar_local),
            ("🌐   Crear partida en red LAN (servidor)", app.iniciar_servidor),
            ("🔗   Unirse a partida en red LAN (cliente)", app.iniciar_cliente),
            ("🏅   Perfil y estadísticas", app.mostrar_perfil),
            ("📜   Reglas", app.mostrar_reglas),
            ("✕   Salir", app.salir),
        ]
        # Control de música: solo suena en el menú, nunca durante la partida.
        self.musica_var = tk.BooleanVar(value=app.musica_habilitada)
        control_musica = tk.Checkbutton(
            self, text="♫ Música de fondo", variable=self.musica_var,
            command=lambda: app.configurar_musica(self.musica_var.get()),
            font=("Times New Roman", 12, "bold"), bg=FONDO, fg=TEXTO,
            activebackground=FONDO, activeforeground=ACENTO,
            selectcolor=PANEL, cursor="hand2")
        control_musica.pack(pady=(0, 12))

        for texto, accion in opciones:
            b = boton(menu, texto, accion, 38)
            b.configure(font=("Times New Roman", 12, "bold"), pady=10, cursor="hand2",
                         highlightthickness=1, highlightbackground=ACENTO)
            b.pack(pady=7, ipadx=8, fill="x")
            b.bind("<Enter>", lambda e, w=b: w.configure(bg="#f8c471"))
            b.bind("<Leave>", lambda e, w=b: w.configure(bg=ACENTO))

class PantallaEspera(tk.Frame):

    def __init__(self, master, app, titulo, detalle):
        super().__init__(master, bg=FONDO)
        etiqueta_texto(self, titulo, 22, True, ACENTO).pack(pady=(120, 12))
        etiqueta_texto(self, detalle, 13).pack(pady=6)
        boton(self, "Cancelar", app.volver_menu, 14).pack(pady=30)

class PantallaRelevo(tk.Frame):

    def __init__(self, master, texto, al_continuar):
        super().__init__(master, bg=FONDO)
        etiqueta_texto(self, texto, 22, True, ACENTO).pack(pady=(150, 24))
        boton(self, "Estoy listo", al_continuar, 16).pack()

class PantallaColocacion(tk.Frame):
    """El jugador coloca sus 5 barcos con el mouse"""

    def __init__(self, master, titulo, al_terminar):
        super().__init__(master, bg=FONDO)
        self.tablero = Tablero()
        self.indice = 0           
        self.horizontal = True
        self.al_terminar = al_terminar

        etiqueta_texto(self, titulo, 20, True, ACENTO).pack(pady=(18, 4))
        self.etiqueta_info = etiqueta_texto(self, "", 12)
        self.etiqueta_info.pack(pady=4)

        self.vista = TableroVista(self, al_hacer_clic=self.colocar, al_pasar=self.previsualizar)
        self.vista.pack(pady=6)
        self.vista.bind("<Button-3>", lambda e: self.rotar())   #clic derecho para rotar
        self.vista.bind("<Button-2>", lambda e: self.rotar())   

        barra = tk.Frame(self, bg=FONDO)
        barra.pack(pady=8)
        self.botones = [
            boton(barra, "Rotar (H/V)", self.rotar),
            boton(barra, "Aleatorio", self.aleatorio),
            boton(barra, "Reiniciar", self.reiniciar),
        ]
        for b in self.botones:
            b.pack(side="left", padx=6)
        self.boton_listo = boton(barra, "Listo", self.listo)
        self.boton_listo.pack(side="left", padx=6)
        self.actualizar()

    def actualizar(self):
        self.vista.barcos = celdas_de(self.tablero)
        self.vista.mostrar(self.tablero.codificar(False))
        if self.indice < len(FLOTA):
            nombre, tam = FLOTA[self.indice]
            orientacion = "horizontal" if self.horizontal else "vertical"
            self.etiqueta_info.config(
                text=f"Haz clic para colocar: {nombre} ({tam} casillas) - {orientacion}. "
                     "Clic derecho o 'Rotar' para girar")
            self.boton_listo.config(state="disabled")
        else:
            self.etiqueta_info.config(text="¡Flota completa! Presiona 'Listo' (o reinicia / pide aleatorio).")
            self.boton_listo.config(state="normal")

    def previsualizar(self, celda):
        if celda is None or self.indice >= len(FLOTA):
            self.vista.preview = None
        else:
            _, tam = FLOTA[self.indice]
            casillas = self.tablero.celdas_de_barco(tam, celda[0], celda[1], self.horizontal)
            self.vista.preview = (casillas, self.tablero.puede_colocar(tam, celda[0], celda[1], self.horizontal))
        self.vista.dibujar()

    def colocar(self, fila, col):
        if self.indice >= len(FLOTA):
            return
        nombre, tam = FLOTA[self.indice]
        if self.tablero.colocar_barco(nombre, tam, fila, col, self.horizontal):
            self.indice += 1
            self.master.reproducir_sonido("colocar")
            self.vista.preview = None
            self.actualizar()
        else:
            self.etiqueta_info.config(text="Ahí no cabe o se cruza con otro barco. Prueba en otra casilla.")

    def rotar(self):
        self.horizontal = not self.horizontal
        self.actualizar()
        self.previsualizar(self.vista.ultima)

    def aleatorio(self):
        self.tablero.colocar_aleatorio()
        self.indice = len(FLOTA)
        self.vista.preview = None
        self.actualizar()

    def reiniciar(self):
        self.tablero.limpiar()
        self.indice = 0
        self.vista.preview = None
        self.actualizar()

    def listo(self):
        if self.indice >= len(FLOTA):
            self.al_terminar(self.tablero)

    def esperar(self):
        """Después de 'Listo' en modo red: se bloquea todo hasta que empiece la partida"""
        for b in self.botones + [self.boton_listo]:
            b.config(state="disabled")
        self.vista.al_hacer_clic = None
        self.vista.preview = None
        self.vista.dibujar()
        self.etiqueta_info.config(text="Flota lista. Esperando al otro jugador...")


class PantallaJuego(tk.Frame):
    """Tablero propio a la izquierda, tablero enemigo a la derecha"""

    def __init__(self, master, app):
        super().__init__(master, bg=FONDO)
        self.app = app
        self.mi_turno = False
        self.etiqueta_estado = etiqueta_texto(self, "", 15, True, ACENTO)
        self.etiqueta_estado.pack(pady=(14, 6))
        #KRAKEN: barra de vida y aviso rojo (solo se muestran en modo local cuando hay Kraken)
        self.etiqueta_kraken = etiqueta_texto(self, "", 13, True, "#e59866")
        self.banner = tk.Label(self, text="", font=("Times New Roman", 16, "bold"),
                               fg="white", bg="#c0392b")
        centro = tk.Frame(self, bg=FONDO)
        centro.pack()
        izq = tk.Frame(centro, bg=FONDO)
        izq.pack(side="left", padx=14)
        etiqueta_texto(izq, "TU FLOTA", 12, True).pack()
        self.vista_propia = TableroVista(izq)
        self.vista_propia.pack()

        der = tk.Frame(centro, bg=FONDO)
        der.pack(side="left", padx=14)
        etiqueta_texto(der, "FLOTA ENEMIGA (haz clic para disparar)", 12, True).pack()
        self.vista_rival = TableroVista(der, al_hacer_clic=self.clic_rival)
        self.vista_rival.pack()

        self.etiqueta_mensaje = etiqueta_texto(self, "", 13)
        self.etiqueta_mensaje.pack(pady=10)
        if app.modo in ("servidor", "cliente"):   #las frases solo existen cuando hay dos computadoras
            self.etiqueta_chat = etiqueta_texto(self, "", 12, False, "#f9e79f")
            self.etiqueta_chat.pack(pady=(0, 6))
        else:
            self.etiqueta_chat = None


        barra = tk.Frame(self, bg=FONDO)
        barra.pack()
        self.boton_turno = boton(barra, "Terminar turno", lambda: None)
        self.boton_revancha = boton(barra, "Jugar otra vez", lambda: None)
        boton(barra, "Salir al menú", app.confirmar_salida).pack(side="left", padx=6)
        if self.etiqueta_chat is not None:
            boton(barra, "💬 Frases", app.abrir_frases).pack(side="left", padx=6)

    def actualizar_tableros(self, propio, rival, barcos_propio=None, barcos_rival=None):
        self.vista_propia.barcos = barcos_propio
        self.vista_rival.barcos = barcos_rival
        self.vista_propia.mostrar(propio)
        self.vista_rival.mostrar(rival)

    def poner_turno(self, mio, nombre_rival):
        self.mi_turno = mio
        if mio:
            self.etiqueta_estado.config(text="Tu turno: dispara al tablero enemigo")
        else:
            self.etiqueta_estado.config(text=f"Turno de {nombre_rival}...")
        self.vista_rival.config(cursor="crosshair" if mio else "arrow")

    def mostrar_mensaje(self, texto):
        self.etiqueta_mensaje.config(text=texto)

    def clic_rival(self, fila, col):
        if not self.mi_turno:
            return
        if self.app.disparar(fila, col):
            self.mi_turno = False
            self.vista_rival.config(cursor="arrow")
        else:
            self.mostrar_mensaje("Esa casilla ya fue atacada. Elige otra.")

    def pedir_terminar_turno(self, comando):
        """Modo local:después de disparar, hay que presionar para pasar la computadora"""
        self.etiqueta_estado.config(text="Disparo realizado")
        self.boton_turno.config(command=comando)
        self.boton_turno.pack(side="left", padx=6)

    def mostrar_revancha(self, comando):
        """Al terminar la partida: boton para jugar otra vez"""
        self.boton_revancha.config(command=comando, state="normal")
        self.boton_revancha.pack(side="left", padx=6)

    def esperando_revancha(self):
        self.boton_revancha.config(state="disabled")
        self.etiqueta_estado.config(text="Esperando la respuesta del otro jugador...")

    def terminar(self, texto):
        self.mi_turno = False
        self.etiqueta_estado.config(text=texto)
        self.vista_rival.config(cursor="arrow")

    def mostrar_frase(self, texto, propia):
        """Muestra la última frase (enviada o recibida) y la borra a los pocos segundos"""
        if self.etiqueta_chat is None:
            return
        self.etiqueta_chat.config(text=texto, fg="#aed6f1" if propia else "#f9e79f")
        self.after(8000, lambda: self._borrar_frase(texto))

    def _borrar_frase(self, texto):
        try:
            if self.etiqueta_chat.cget("text") == texto:
                self.etiqueta_chat.config(text="")
        except tk.TclError:     #la pantalla ya se cerró
            pass

    # ---- KRAKEN ----
    def poner_kraken(self, kraken):
        """Muestra u oculta al Kraken en el tablero enemigo y su barra de vida"""
        previo = self.vista_rival.kraken
        if previo and not kraken.activo:
            self.vista_rival.hundir_kraken(previo)     #se hunde (animacion)
        self.vista_rival.kraken = set(kraken.casillas) if kraken.activo else None
        if kraken.activo and kraken.anterior and previo is None:
            self.vista_rival.nadar_kraken(kraken.anterior, kraken.casillas)   #nada a su nueva zona
        self.vista_rival.dibujar()
        if kraken.activo:
            barra = "■" * kraken.vida + "□" * (KRAKEN_VIDA - kraken.vida)
            self.etiqueta_kraken.config(text=f"🐙 KRAKEN  {barra}  {kraken.vida}/{KRAKEN_VIDA}")
            self.etiqueta_kraken.pack(after=self.etiqueta_estado, pady=2)
        else:
            self.etiqueta_kraken.pack_forget()

    def poner_kraken_estado(self, datos):
        """Actualiza el Kraken recibido desde el servidor LAN."""
        estado = SimpleNamespace(activo=datos.get("activo", False),
                                 vida=datos.get("vida", KRAKEN_VIDA),
                                 casillas=datos.get("casillas", set()),
                                 anterior=datos.get("anterior", set()))
        self.poner_kraken(estado)

    def alerta(self, texto, color="#c0392b", veces=6):
        """Banner que parpadea unos segundos (rojo para alerta, verde para victoria)"""
        self.banner.config(text=texto)
        self.banner.pack(before=self.etiqueta_estado, fill="x")
        self._parpadear(veces, color)

    def _parpadear(self, veces, color):
        try:
            if veces == 0:
                self.banner.pack_forget()
                return
            self.banner.config(bg=color if veces % 2 == 0 else FONDO)
            self.after(300, lambda: self._parpadear(veces - 1, color))
        except tk.TclError:     #la pantalla ya se cerró
            pass


class PanelFrases(tk.Toplevel):
    """Ventanita con todas las frases: un clic envía la frase y la ventanita se cierra"""

    def __init__(self, app):
        super().__init__(app)
        self.title("Frases")
        self.configure(bg=FONDO)
        self.resizable(False, False)
        self.transient(app)
        etiqueta_texto(self, "Elige una frase para enviar", 13, True, ACENTO).grid(
            row=0, column=0, columnspan=2, padx=14, pady=(12, 6))
        for i, (emoji, texto, _) in enumerate(FRASES):
            boton(self, f"{emoji}  {texto}", lambda i=i: self.elegir(app, i), 26).grid(
                row=1 + i // 2, column=i % 2, padx=8, pady=4, sticky="ew")
        boton(self, "Cerrar", self.destroy, 12).grid(
            row=2 + (len(FRASES) - 1) // 2, column=0, columnspan=2, pady=(8, 12))

    def elegir(self, app, indice):
        self.destroy()
        app.enviar_frase(indice)


# ---------------Aplicacion-------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Guerra Naval")
        self.configure(bg=FONDO)
        self.geometry("900x660")
        self.minsize(860, 640)
        self.cola = queue.Queue()
        self.hundidos_lan = 0
        self.sonidos = Sonidos(activo=True)
        self.perfiles = PerfilesCapitanes()
        self.musica_habilitada = True
        self.sonidos.iniciar_musica()
        self.pantalla = None
        self.modo = None            # "local", "servidor" o "cliente"
        self.motor = None           # ServidorJuego o ClienteJuego
        self.partida = None         # PartidaLocal
        self.panel_frases = None    # ventanita de frases (si está abierta)
        self.protocol("WM_DELETE_WINDOW", self.salir)
        self.mostrar(PantallaMenu(self, self))
        self.after(100, self.revisar_cola)

    # ----------navegacion-------
    def mostrar(self, pantalla):
        if not isinstance(pantalla, PantallaJuego):
            self.cerrar_panel_frases()      #la ventanita de frases solo existe durante la partida
        if self.pantalla is not None:
            self.pantalla.destroy()
        self.pantalla = pantalla
        self.pantalla.pack(fill="both", expand=True)

    def configurar_musica(self, habilitada):
        """La música ambiental está reservada para el menú principal."""
        self.musica_habilitada = bool(habilitada)
        if self.musica_habilitada and self.modo is None:
            self.sonidos.iniciar_musica()
        else:
            self.sonidos.detener_musica()

    def volver_menu(self):
        if self.motor:
            self.motor.cerrar()
        self.motor = None
        self.partida = None
        self.modo = None
        self.mostrar(PantallaMenu(self, self))
        if self.musica_habilitada:
            self.sonidos.iniciar_musica()

    def confirmar_salida(self):
        if messagebox.askyesno("Salir", "¿Seguro que quieres abandonar la partida?"):
            self.volver_menu()

    def salir(self):
        if self.motor:
            self.motor.cerrar()
        self.sonidos.detener_musica()
        self.destroy()

    def mostrar_reglas(self):
        messagebox.showinfo("Reglas", REGLAS)

    def mostrar_perfil(self):
        nombre = self.preguntar("Perfil de capitán", "Nombre del capitán:", "Capitán")
        if not nombre:
            return
        perfil = self.perfiles.resumen(nombre)
        medallas = ", ".join(perfil["medallas"]) or "Todavía no hay medallas"
        texto = (f"⚓ {nombre}\nRango: {perfil['rango']}\n\n"
                 f"Victorias: {perfil['victorias']}\nDerrotas: {perfil['derrotas']}\n"
                 f"Barcos hundidos: {perfil['barcos_hundidos']}\n"
                 f"Torneos ganados: {perfil['torneos_ganados']}\n\nMedallas: {medallas}")
        messagebox.showinfo("Perfil del capitán", texto)

    def registrar_resultado_perfil(self, nombre, victoria, hundidos, modo):
        try:
            self.perfiles.registrar_partida(nombre, victoria, hundidos, modo=modo)
        except OSError:
            pass  # Un error de guardado no interrumpe el final de la partida.

    def preguntar(self, titulo, texto, inicial=""):
        respuesta = simpledialog.askstring(titulo, texto, initialvalue=inicial, parent=self)
        return None if respuesta is None else respuesta.strip()

    # -------------eventos de red------------
    def encolar(self, tipo, **datos):
        self.cola.put((tipo, datos))

    def revisar_cola(self):
        try:
            while True:
                tipo, datos = self.cola.get_nowait()
                self.manejar_evento(tipo, datos)
        except queue.Empty:
            pass
        finally:
            self.after(100, self.revisar_cola)

    def pantalla_de_juego(self):
        if not isinstance(self.pantalla, PantallaJuego):
            self.mostrar(PantallaJuego(self, self))
        return self.pantalla

    def reproducir_sonido(self, nombre):
        """Reproduce un efecto de sonido sin interrumpir la interfaz."""
        try:
            self.sonidos.reproducir(nombre)
        except Exception:
            pass

    def manejar_evento(self, tipo, d):
        if self.motor is None:   #ya se salio de la partida
            return

        if tipo == "conectado":
            self.hundidos_lan = 0
            self.mostrar(PantallaColocacion(self, f"Coloca tus barcos (rival: {d['rival']})",
                                            self.flota_lista_red))
        elif tipo == "estado":
            self.pantalla_de_juego().actualizar_tableros(d["propio"], d["rival"])
        elif tipo == "turno":
            self.pantalla_de_juego().poner_turno(d["mio"], d["nombre"])
        elif tipo == "kraken":
            pantalla = self.pantalla_de_juego()
            pantalla.poner_kraken_estado(d)
            evento = d.get("evento", "estado")
            if evento == "aparicion":
                self.reproducir_sonido("kraken")
                pantalla.vista_rival.emerger()
                pantalla.alerta("⚠ ¡EL KRAKEN HA DESPERTADO! ⚠")
            elif evento == "derrotado":
                self.reproducir_sonido("victoria")
                pantalla.alerta("🏆 ¡KRAKEN DERROTADO! 🏆", "#b8860b", 10)
            elif evento == "huida":
                self.reproducir_sonido("kraken")
                pantalla.alerta("¡EL KRAKEN SE HA SUMERGIDO!", "#7d3c98")
            elif evento == "golpe":
                self.reproducir_sonido("kraken")
        elif tipo == "clima":
            pantalla = self.pantalla_de_juego()
            if d.get("activa", False):
                self.reproducir_sonido("tormenta")
            pantalla.vista_propia.poner_tormenta(d.get("activa", False))
            pantalla.vista_rival.poner_tormenta(d.get("activa", False))
            pantalla.alerta(d.get("texto", "Cambio del clima"), "#34495e", 8)
        elif tipo == "kraken_ataque":
            pantalla = self.pantalla_de_juego()
            jugador = d.get("jugador")
            es_mio = (jugador == 1) if self.modo == "servidor" else (jugador == 2)
            vista = pantalla.vista_propia if es_mio else pantalla.vista_rival
            vista.explotar(d["fila"], d["col"], d.get("resultado", RES_HUNDIDO))
            vista.sacudir(7)
            self.reproducir_sonido("kraken")
            pantalla.alerta("¡ATAQUE DEL KRAKEN!", "#7d3c98")
        elif tipo == "resultado":
            resultado = d["resultado"]
            if d["mio"] and resultado == RES_HUNDIDO:
                self.hundidos_lan += 1
            if resultado == RES_AGUA:
                self.reproducir_sonido("agua")
            elif resultado == RES_HUNDIDO:
                self.reproducir_sonido("hundido")
            elif resultado == "TOCADO":
                self.reproducir_sonido("tocado")
            elif resultado in (RES_KRAKEN, RES_KRAKEN_MUERTO):
                self.reproducir_sonido("kraken")
            texto = describir_jugada(d["resultado"], d["atacante"], d["fila"], d["col"], d["mio"])
            self.pantalla_de_juego().mostrar_mensaje(texto)
            pantalla = self.pantalla_de_juego()
            vista = pantalla.vista_rival if d["mio"] else pantalla.vista_propia
            vista.explotar(d["fila"], d["col"], d["resultado"])      #animacion de la explosion
            vista.sacudir(8 if resultado == RES_HUNDIDO else 5)
        elif tipo == "frase":
            emoji, texto, sonido = FRASES[d["indice"]]
            quien = "Tú" if d["mio"] else d["nombre"]
            self.pantalla_de_juego().mostrar_frase(f"{quien} {emoji}: {texto}", d["mio"])
            if sonido:
                self.reproducir_sonido(sonido)
        elif tipo == "rechazado":
            self.pantalla_de_juego().mostrar_mensaje("El servidor rechazó ese disparo. Intenta con otra casilla.")
            self.pantalla_de_juego().poner_turno(True, "")
        elif tipo == "fin":
            texto = "¡GANASTE🏆!" if d["gane"] else f"Ganó {d['ganador']}"
            if self.motor:
                # Solo se guarda el resultado del jugador de ESTA computadora, no el del rival
                self.registrar_resultado_perfil(self.motor.nombre, d["gane"], self.hundidos_lan, "LAN")
            pantalla = self.pantalla_de_juego()
            pantalla.terminar(texto)
            pantalla.alerta("🏆 " + texto + " 🏆", "#b8860b", 10)
            pantalla.mostrar_revancha(self.pedir_revancha)
            self.after(900, lambda: messagebox.showinfo("Fin de la partida", texto))
        elif tipo == "revancha":
            self.hundidos_lan = 0
            self.mostrar(PantallaColocacion(self, "¡Revancha! Coloca tus barcos", self.flota_lista_red))
        elif tipo == "sin_revancha":
            messagebox.showinfo("Revancha", "El otro jugador no quiere jugar otra vez.")
            self.volver_menu()
        elif tipo in ("desconexion", "error_conexion", "error"):
            mensajes = {
                "desconexion": "Se perdió la conexión con el otro jugador. La partida terminó.",
                "error_conexion": d.get("texto", "No se pudo conectar."),
                "error": d.get("texto", "Ocurrió un error."),
            }
            messagebox.showwarning("Aviso", mensajes[tipo])
            self.volver_menu()

    def flota_lista_red(self, tablero):
        self.motor.fijar_flota(tablero)
        self.pantalla.esperar()

    def pedir_revancha(self):
        self.motor.responder_revancha(True)
        self.pantalla.esperando_revancha()

    def abrir_frases(self):
        """Botón 'Frases': abre (o trae al frente) la ventanita con las frases"""
        try:
            if self.panel_frases is not None and self.panel_frases.winfo_exists():
                self.panel_frases.lift()
                return
        except tk.TclError:
            pass
        self.panel_frases = PanelFrases(self)

    def cerrar_panel_frases(self):
        try:
            if self.panel_frases is not None:
                self.panel_frases.destroy()
        except tk.TclError:
            pass
        self.panel_frases = None

    def enviar_frase(self, indice):
        """Menú 'Frases': envía una frase predefinida al otro jugador"""
        if self.motor is None or not isinstance(self.pantalla, PantallaJuego):
            return
        if not self.motor.enviar_frase(indice):
            self.pantalla.mostrar_frase("⏳ Espera un momento antes de enviar otra frase.", True)

    def disparar(self, fila, col):
        if self.modo == "local":
            return self.disparar_local(fila, col)
        return self.motor.disparar(fila, col)

    # -----------modo servidor/cliente----------
    def iniciar_servidor(self):
        nombre = self.preguntar("Crear partida", "Tu nombre:", "Servidor")
        if nombre is None:
            return
        self.sonidos.detener_musica()
        self.modo = "servidor"
        self.motor = ServidorJuego(limpiar_nombre(nombre, "Servidor"), self.encolar)
        try:
            ip = self.motor.iniciar(PUERTO)
        except OSError as e:
            messagebox.showerror("Error", f"No se pudo abrir el puerto {PUERTO}.\n{e}")
            self.volver_menu()
            return
        self.mostrar(PantallaEspera(self, self, "Esperando al otro jugador...",
                                    f"Dile que se una a la IP:  {ip}   (puerto {PUERTO})"))

    def iniciar_cliente(self):
        nombre = self.preguntar("Unirse a partida", "Tu nombre:", "Cliente")
        if nombre is None:
            return
        host = self.preguntar("Unirse a partida", "IP del servidor (ej. 192.168.1.10):", "127.0.0.1")
        if not host:
            return
        self.sonidos.detener_musica()
        self.modo = "cliente"
        self.motor = ClienteJuego(limpiar_nombre(nombre, "Cliente"), self.encolar)
        self.motor.conectar(host, PUERTO)
        self.mostrar(PantallaEspera(self, self, "Conectando...", f"Buscando al servidor en {host}"))

    # -----------modo local------------
    def iniciar_local(self):
        n1 = self.preguntar("Modo local", "👤Nombre del Jugador 1:", "Jugador 1")
        if n1 is None:
            return
        n2 = self.preguntar("Modo local", "👤Nombre del Jugador 2:", "Jugador 2")
        if n2 is None:
            return
        n1 = limpiar_nombre(n1, "Jugador 1")
        n2 = limpiar_nombre(n2, "Jugador 2")
        while n2.casefold() == n1.casefold():
            messagebox.showinfo("Perfiles de capitán", "Usen nombres distintos para guardar sus resultados.")
            nombre = self.preguntar("Modo local", "Nombre del Jugador 2:", "Jugador 2")
            if nombre is None:
                return
            n2 = limpiar_nombre(nombre, "Jugador 2")
        self.sonidos.detener_musica()
        self.modo = "local"
        self.partida = PartidaLocal(n1, n2)
        self.local_colocar(1)

    def local_colocar(self, jugador):
        nombre = self.partida.nombres[jugador]
        self.mostrar(PantallaColocacion(
            self, f"{nombre}: coloca tus barcos ({self.partida.nombres[3 - jugador]} no debe mirar)",
            lambda tablero: self.local_flota_lista(jugador, tablero)))
    def local_flota_lista(self, jugador, tablero):
        self.partida.tableros[jugador] = tablero
        if jugador == 1:
            self.mostrar(PantallaRelevo(self, f"Pasa la computadora a {self.partida.nombres[2]}",
                                        lambda: self.local_colocar(2)))
        else:
            quien = self.partida.nombres[self.partida.turno]
            self.mostrar(PantallaRelevo(self, f"Empieza {quien} (sorteo). Pásale la computadora.",
                                        self.local_turno))
    def local_turno(self):
        p = self.partida
        pantalla = PantallaJuego(self, self)
        self.mostrar(pantalla)
        rival = 3 - p.turno
        pantalla.actualizar_tableros(p.tableros[p.turno].codificar(False),
                                     p.tableros[rival].codificar(True),
                                     celdas_de(p.tableros[p.turno]))
        pantalla.poner_turno(True, "")
        pantalla.etiqueta_estado.config(text=f"Turno de {p.nombres[p.turno]}: dispara al tablero enemigo")
        pantalla.poner_kraken(p.kraken)           #KRAKEN
        pantalla.vista_propia.poner_tormenta(p.tormenta_activa)
        pantalla.vista_rival.poner_tormenta(p.tormenta_activa)
        self.mostrar_avisos_kraken(pantalla)      #KRAKEN

    def mostrar_avisos_kraken(self, pantalla):
        """KRAKEN: cuenta, uno por uno, lo que hizo el Kraken al terminar el turno anterior"""
        self.update_idletasks()
        p = self.partida
        if p is None or not p.avisos or self.pantalla is not pantalla:
            return
        tipo, texto, *extra = p.avisos.pop(0)
        espera = 0
        if tipo == "tormenta":
            self.reproducir_sonido("tormenta")
            pantalla.vista_propia.poner_tormenta(True)
            pantalla.vista_rival.poner_tormenta(True)
            pantalla.alerta("⚡ ¡TORMENTA MARINA! ⚡", "#34495e", 10)
            espera = 500
        elif tipo == "calma":
            pantalla.vista_propia.poner_tormenta(False)
            pantalla.vista_rival.poner_tormenta(False)
        elif tipo == "alarma":
            self.reproducir_sonido("kraken")
            titulo = "¡EL KRAKEN HA VUELTO!" if "VUELTO" in texto else "¡EL KRAKEN HA DESPERTADO!"
            pantalla.alerta(f"⚠ {titulo} ⚠")
            pantalla.vista_rival.emerger()    #sale del agua creciendo
            espera = 1100                     #se deja ver antes del mensaje
        elif tipo == "ataque":
            self.reproducir_sonido("kraken")
            jugador, f, c, resultado = extra
            vista = pantalla.vista_propia if jugador == p.turno else pantalla.vista_rival
            vista.explotar(f, c, resultado)
            espera = 900                  #se deja ver la explosion antes del mensaje
        self.after(espera, lambda: self._decir_aviso(pantalla, tipo, texto))

    def _decir_aviso(self, pantalla, tipo, texto):
        if self.pantalla is not pantalla:     #el jugador ya cambio de pantalla
            return
        if tipo == "tormenta":
            pantalla.alerta("⚡ ¡TORMENTA MARINA! ⚡", "#34495e", 10)
        elif tipo == "calma":
            pantalla.vista_propia.poner_tormenta(False)
            pantalla.vista_rival.poner_tormenta(False)
            pantalla.alerta("El mar vuelve a la calma", "#2a7ab0", 4)
        elif tipo == "alarma":
            messagebox.showwarning("¡ALERTA MARINA!", texto)
        elif tipo == "ataque":
            messagebox.showwarning("¡ATAQUE DEL KRAKEN!", texto)
        else:
            messagebox.showinfo("El Kraken se fue", texto)
        self.mostrar_avisos_kraken(pantalla)    #siguiente aviso, si queda alguno

    def disparar_local(self, fila, col):
        p = self.partida
        jugador, rival = p.turno, 3 - p.turno
        try:
            resultado = p.disparar(fila, col)
        except ValueError:
            return False
        pantalla = self.pantalla
        if resultado == RES_AGUA:
            self.reproducir_sonido("agua")
        elif resultado == RES_HUNDIDO:
            self.reproducir_sonido("hundido")
        elif resultado == "TOCADO":
            self.reproducir_sonido("tocado")
        if resultado in (RES_KRAKEN, RES_KRAKEN_MUERTO):      #KRAKEN: el disparo fue al monstruo
            self.reproducir_sonido("kraken")
            pantalla.poner_kraken(p.kraken)
            pantalla.vista_rival.explotar(fila, col, resultado)
            pantalla.vista_rival.sacudir(7)
            pantalla.mostrar_mensaje(describir_jugada(resultado, p.nombres[jugador], fila, col))
            if resultado == RES_KRAKEN_MUERTO:
                self.reproducir_sonido("victoria")
                pantalla.alerta("🏆 ¡LOS HÉROES DEL OCÉANO HAN SALVADO LA FLOTA! 🏆", "#27ae60", 8)
                self.after(900, lambda: messagebox.showinfo(
                    "¡JEFE DERROTADO!",
                    "🏆 ¡LOS HÉROES DEL OCÉANO HAN SALVADO LA FLOTA!\n\n"
                    "¡El Kraken fue derrotado!"))
            else:
                self.reproducir_sonido("tocado")
            pantalla.pedir_terminar_turno(self.local_siguiente_turno)
            return True
        if p.ganador:
            for participante, nombre in p.nombres.items():
                self.registrar_resultado_perfil(
                    nombre, participante == p.ganador, p.hundidos[participante], "local"
                )
            # al final se revelan los dos tableros completos
            pantalla.actualizar_tableros(p.tableros[jugador].codificar(False),
                                         p.tableros[rival].codificar(False),
                                         celdas_de(p.tableros[jugador]), celdas_de(p.tableros[rival]))
            pantalla.vista_rival.explotar(fila, col, resultado)
            texto = f"¡Ganó {p.nombres[jugador]}🏆!"
            pantalla.terminar(texto)
            pantalla.alerta("🏆 " + texto + " 🏆", "#b8860b", 10)
            pantalla.mostrar_mensaje(describir_jugada(resultado, p.nombres[jugador], fila, col))
            pantalla.mostrar_revancha(self.local_revancha)
            self.after(900, lambda: messagebox.showinfo("Fin de la partida", texto))
        else:
            pantalla.actualizar_tableros(p.tableros[jugador].codificar(False),
                                         p.tableros[rival].codificar(True),
                                         celdas_de(p.tableros[jugador]))
            pantalla.vista_rival.explotar(fila, col, resultado)
            pantalla.vista_rival.sacudir(7)
            pantalla.mostrar_mensaje(describir_jugada(resultado, p.nombres[jugador], fila, col))
            pantalla.pedir_terminar_turno(self.local_siguiente_turno)
        return True

    def local_revancha(self):
        """Modo local: otra partida con los mismos jugadores"""
        p = self.partida
        self.partida = PartidaLocal(p.nombres[1], p.nombres[2])
        self.local_colocar(1)

    def local_siguiente_turno(self):
        self.partida.pasar_turno()
        self.partida.avanzar_kraken()     #KRAKEN: puede aparecer o atacar
        self.mostrar(PantallaRelevo(
            self, f"Turno de {self.partida.nombres[self.partida.turno]}. Pásale la computadora.",
            self.local_turno))


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
