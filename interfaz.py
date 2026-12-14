"""
interfaz grafica del juego Guerra Naval hecha con tkinter
El archivo juego.py abre esta interfaz
"""
import math
from escenas import AvisoKraken, Costa, Radio, premiacion
import ipaddress
import queue
import tkinter as tk
from tkinter import messagebox, simpledialog
from types import SimpleNamespace

from game_logic import (
    TAMANO, AGUA, BARCO, TOCADO, FALLO, HUNDIDO, FLOTA, PUERTO,
    Tablero, PartidaLocal, describir_jugada, limpiar_nombre,
    RES_AGUA, RES_HUNDIDO, RES_KRAKEN, RES_KRAKEN_MUERTO, KRAKEN_VIDA, FRASES,
)
from server import ServidorJuego, ips_locales
from client import ClienteJuego
from sonidos import Sonidos
from perfil import PerfilesCapitanes

# ------------------- Estilo------------------
CELDA = 36
MARGEN = 26
FONDO = "#061928"
PANEL = "#12344c"
TEXTO = "#eaf2f8"
ACENTO = "#ffbc60"
COLOR_AGUA = "#2a7ab0"
COLOR_BARCO = "#8d99a6"
COLOR_TOCADO = "#c0392b"
COLOR_HUNDIDO = "#641e16"
COLOR_LINEA = "#154360"
AGUA_CLARA = "#147e93"      #colores del mar (arriba claro, abajo oscuro)
AGUA_OSCURA = "#0a3456"
COLOR_OLA = "#8cc8ea"
REJILLA = "#30889d"
PASOS_EXPLOSION = 10        #cuadros que dura una explosion (cada uno ~60 ms)
PASOS_KRAKEN = 14           #cuadros que dura que el Kraken emerja o se hunda
PASOS_NADO = 14             #cuadros que dura el nado del Kraken a su nueva zona
PAUSA_TURNO_MS = 2200       #modo local: tiempo que se ve el resultado antes de pasar el turno solo
AZUL_PROPIO = "#116778"     #tu tablero
ROJO_ENEMIGO = "#b34346"    #tablero enemigo (donde se dispara)
VERDE_TURNO = "#1e8449"     #es tu turno
GRIS_ESPERA = "#566573"     #esperando
FUENTE = ("Segoe UI", 11)
FUENTE_NEGRITA = ("Segoe UI", 11, "bold")

REGLAS = (
    "Cada jugador tiene un tablero de 10x10 y una flota de 5 barcos:\n"
    "Portaaviones (5), Acorazado (4), Crucero (3), Submarino (3) y Destructor (2).\n\n"
    "1. Coloca tus barcos (horizontal o vertical, sin cruzarse).\n"
    "2. Por turnos, haz clic en una casilla del tablero ENEMIGO para disparar.\n"
    "3. Verás si fue agua, tocado o hundido.\n"
    "4. Gana quien hunda primero todos los barcos del rival.\n\n"
    "Mar azul = sin explorar, ondas blancas = agua, brasas = tocado, "
    "barco cruz = hundido, barcos grises = los tuyos.\n\n"
    "¡La venganza del Kraken! (modo local y modo en red)\n"
    "Después de unos turnos puede despertar un Kraken (zona morada de 2x2) con 5 de vida.\n"
    "Disparen a su zona para golpearlo, ¡pero nada y cambia de lugar en cada turno!\n"
    "Cada 2 turnos lanza una esfera de tinta a distancia contra una de las flotas.\n"
    "Aparece 2 veces por partida: si lo derrotan, o se cansa y huye, vuelve más tarde.\n"
    "Si lo derrotan, ¡los héroes del océano salvan la flota!\n\n"
    "En modo red puedes enviar frases y emojis al otro jugador con el botón 💬 Frases."
)

def boton(master, texto, comando, ancho=None):
    return tk.Button(master, text=texto, command=comando, font=FUENTE_NEGRITA, bg=ACENTO,
                     fg="#1b1b1b", activebackground="#f8c471", relief="flat",
                     cursor="hand2", padx=12, pady=5, width=ancho)

def etiqueta_texto(master, texto, tam=11, negrita=False, color=TEXTO, fondo=FONDO):
    return tk.Label(master, text=texto, font=("Segoe UI", tam, "bold" if negrita else "normal"),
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
        self.barcos = None    # casillas exactas de cada barco conocido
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
        elif self.ticks % 3 == 0 and not self.kraken and TOCADO in self.codigo:
            self._animar_brasas()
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
            self.create_text(centro, MARGEN / 2, text=str(i + 1), fill=TEXTO, font=("Segoe UI", 9, "bold"))
            self.create_text(MARGEN / 2, centro, text=chr(ord("A") + i), fill=TEXTO, font=("Segoe UI", 9, "bold"))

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
                    self._impacto(cx, cy)
                elif simbolo == HUNDIDO:
                    self._naufragio(cx, cy)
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

        self.dibujar_tinta()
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
    def dibujar_tinta(self):
        self.delete("esfera")
        for x, y, radio, tono in getattr(self, "tinta", ()):
            self.create_oval(x-radio,y-radio,x+radio,y+radio,fill=tono,outline="",tags="esfera")

    def _grupos_barcos(self):
        """Nunca unir impactos vecinos. Cada casco tiene su propia lista."""
        return [(cs, cs[0][0] == cs[1][0]) for cs in self.barcos or []
                if len(cs) >= 2 and all(self.codigo[f*TAMANO+c] in (BARCO, TOCADO, HUNDIDO)
                                       for f,c in cs)]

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

        tinta = "#071e32"
        borde = "#75453f" if hundido else "#e0f1ec"
        cubierta = "#513638" if hundido else "#6c98ae"
        def casco(d, color):
            a = M/2
            puntos = [(4+d,6+d),(L-19,6+d),(L-4-d,a),(L-19,M-6-d),(4+d,M-6-d)]
            self.create_polygon(*pts(puntos),fill=color,outline=tinta)
        casco(0,borde)
        casco(3,cubierta)
        if hundido or n == 1:
            return
        a = M/2
        if n == 5:
            self.create_line(*pts([(12,a),(L-17,a)]),fill="white",width=2,dash=(7,4))
            self.create_rectangle(*pts([(L*.4,7),(L*.6,13)]),fill=tinta)
        else:
            for u in (L*.29,L*.67):
                self.create_oval(*pts([(u-6,a-6),(u+6,a+6)]),fill=tinta,outline=borde)
                self.create_oval(*pts([(u-2,a-2),(u+2,a+2)]),fill=ACENTO,outline="")
            u=L*.48
            self.create_rectangle(*pts([(u-5,a-7),(u+5,a+7)]),fill=borde,outline=tinta)
            self.create_line(*pts([(u+2,a-5),(u+2,a+5)]),fill=tinta,width=3)
        self.create_line(*pts([(10,9),(10,M-9)]),fill="#ff754f",width=4)

    def _naufragio(self, x, y):
        """Remache oscuro con una cruz de cobre sobre el casco hundido."""
        r = CELDA*.21
        self.create_oval(x-r,y-r,x+r,y+r,fill="#251c29",outline="#ed886c")
        for signo in (-1,1):
            self.create_line(x-r*.53,y-r*.53*signo,x+r*.53,y+r*.53*signo,
                             fill="#ffbc93",width=2,capstyle="round")

    def _impacto(self, x, y):
        r = CELDA*.36
        self.create_oval(x-r,y-r,x+r,y+r,fill="#421f2a",outline="#ff8451",width=2)
        for angulo in (30,150,210,330):
            a = math.radians(angulo)
            self.create_line(x+r*.78*math.cos(a),y+r*.78*math.sin(a),
                             x+r*1.22*math.cos(a),y+r*1.22*math.sin(a),
                             fill="#ffdfa0",width=2)
        self._brasas(x,y)

    def _brasas(self,x,y):
        # Los puntos están expresados en proporción al tamaño de la celda.
        t = self.ticks*.35+x*.07+y*.15
        k = CELDA/36
        def llama(color, escala):
            puntos = [(-9,5),(-7,-6),(-4,0),(2*math.sin(t),-15+2*math.cos(t)),
                      (5,-1),(8,-6),(9,6),(3,10),(-5,10)]
            coords = [(x+a*k*escala,y+k*(8+(b-8)*escala)) for a,b in puntos]
            self.create_polygon(coords,fill=color,smooth=True,tags="brasas")
        llama("#ff5634",1)
        llama("#ffad26",.75)
        llama("#fff3ad",.45)
        for j in (-1,1):
            u = x+k*(6*j+math.sin(t))
            v = y-k*(5+(self.ticks*.55+j*4+x)%9)
            self.create_oval(u-1,v-1,u+1,v+1,fill="#ffe496",outline="",tags="brasas")

    def _animar_brasas(self):
        self.delete("brasas")
        for i, valor in enumerate(self.codigo):
            if valor == TOCADO:
                f,c = divmod(i,TAMANO)
                self._brasas(MARGEN+(c+.5)*CELDA,MARGEN+(f+.5)*CELDA)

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
            fuera, medio, centro = "#e74c3c", "#ffbc60", "#fcf3cf"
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
def horizonte(master):
    """Puerto al atardecer dibujado con formas de Canvas."""
    c = tk.Canvas(master, width=820, height=215, bg=FONDO, highlightthickness=0)
    c.pack(pady=(14, 8))
    for y in range(215):
        tono = (mezclar("#123958", "#ff9969", (y/145)**2) if y < 145
                else mezclar("#157383", FONDO, (y-145)/69))
        c.create_line(0,y,820,y,fill=tono)
    c.create_oval(593,38,727,172,fill="#ffdf96",outline="")
    for x,y in [(482,57),(510,43),(543,62),(754,33)]:
        c.create_line(x-10,y,x-4,y-1,x,y+4,x+5,y-1,x+11,y,fill=FONDO,smooth=True,width=2)
    for x,y in [(0,139),(375,145),(708,144)]:
        c.create_polygon(x,y,x+40,y-12,x+60,y-9,x+95,y-28,x+170,146,x,146,fill="#31506a")
    c.create_rectangle(0,145,820,156,fill="#197584",outline="")
    for i in range(94):
        x,y=(i*157)%815,146+(i*19)%63
        c.create_line(x,y,x+8+i%34,y,fill="#ffc988" if 594<x<709 else "#3d99a1")
    def barco(x,y,k):
        def forma(color,*puntos):
            c.create_polygon(*[v*k+(x if i%2==0 else y) for i,v in enumerate(puntos)],fill=color)
        forma("#071d31",0,-25,203,-25,280,-39,250,0,15,0)
        forma("#e87351",10,-9,257,-9,250,0,15,0)
        forma("#14334b",30,-25,43,-45,169,-45,201,-25)
        forma("#082339",73,-45,65,-70,88,-70,99,-45)
        forma("#254962",107,-45,119,-78,152,-78,167,-45)
        forma("#081f32",108,-65,104,-79,166,-79,157,-65)
        forma("#091f33",128,-78,132,-123,135,-123,138,-78)
        forma("#ff704c",135,-122,165,-116,135,-110)
        for j in range(6):
            a=112+j*8
            forma("#ffe6a3",a,-76,a+5,-76,a+4,-71,a,-71)
        for j in range(11):
            a=31+j*17
            forma("#8fcdd1",a,-19,a+6,-19,a+6,-16,a,-16)
        c.create_line(x-55*k,y,x+251*k,y,fill="#abf2df",width=2)
    barco(136,157,.37)
    barco(326,165,.51)
    barco(494,182,1.04)
    c.create_text(38,32,text="★   F L O T A    D E L    P A C Í F I C O",anchor="w",fill="#ffdb91",font=("Segoe UI", -13,"bold"))
    c.create_text(34,76,text="GUERRA NAVAL",anchor="w",fill="#fff7e4",font=("Segoe UI Black",-54,"bold"))
    c.create_text(39,115,text="Despliega tu flota y sobrevive al Kraken.",anchor="w",fill="#081d31",font=("Segoe UI",-17,"bold"))


class PantallaMenu(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=FONDO)
        horizonte(self)
        etiqueta_texto(self,"ELIGE CÓMO JUGAR",11,True,"#88ded7").pack(pady=7)
        menu = tk.Frame(self, bg=FONDO)
        menu.pack(pady=8)
        opciones = [
            ("Dos jugadores", "En este equipo", app.iniciar_local),
            ("Crear partida", "Servidor LAN", app.iniciar_servidor),
            ("Unirse a partida", "Cliente LAN", app.iniciar_cliente),
        ]
        for i,(titulo,sub,accion) in enumerate(opciones):
            color = (ACENTO,"#126477","#244669")[i]
            b = boton(menu, titulo+"\n"+sub, accion, 19)
            b.config(bg=color,fg=FONDO if not i else TEXTO,pady=19,
                     font=("Segoe UI",-17,"bold"),cursor="hand2")
            b.pack(side="left",padx=7)
            b.bind("<Enter>",lambda e,w=b: w.config(bg="#8ae9db",fg=FONDO))
            b.bind("<Leave>",lambda e,w=b,f=color: w.config(bg=f,fg=FONDO if f==ACENTO else TEXTO))
        enlaces=tk.Frame(self,bg=FONDO)
        enlaces.pack(pady=15)
        for nombre,accion in [("Perfil y estadísticas",app.mostrar_perfil),
                              ("Reglas",app.mostrar_reglas),("Salir",app.salir)]:
            b=boton(enlaces,nombre,accion)
            b.config(bg=PANEL,fg=TEXTO)
            b.pack(side="left",padx=5)
        # Control de música: menú y preparación de las flotas.
        self.musica_var = tk.BooleanVar(value=app.musica_habilitada)
        control_musica = tk.Checkbutton(
            self, text="♫ Música de fondo", variable=self.musica_var,
            command=lambda: app.configurar_musica(self.musica_var.get()),
            font=("Segoe UI", 12, "bold"), bg=FONDO, fg=TEXTO,
            activebackground=FONDO, activeforeground=ACENTO,
            selectcolor=PANEL, cursor="hand2")
        control_musica.pack(pady=(0, 8))
        Costa(self)


class PantallaEspera(tk.Frame):

    def __init__(self, master, app, titulo, detalle):
        super().__init__(master, bg=FONDO)
        horizonte(self)
        etiqueta_texto(self, titulo, 22, True, ACENTO).pack(pady=(6, 12))
        tk.Label(self,text=detalle,wraplength=780,font=FUENTE_NEGRITA,bg=PANEL,fg=TEXTO,pady=14,padx=12).pack(pady=6)
        boton(self, "Cancelar", app.volver_menu, 14).pack(pady=30)

class PantallaRelevo(tk.Frame):

    def __init__(self, master, texto, al_continuar):
        super().__init__(master, bg=FONDO)
        etiqueta_texto(self, "🔒", 48).pack(pady=(110, 0))
        etiqueta_texto(self, texto, 22, True, ACENTO).pack(pady=(10, 8))
        etiqueta_texto(self, "La pantalla está oculta para que nadie vea la flota del otro.", 12).pack(pady=(0, 22))
        b = boton(self, "Estoy listo ▶", al_continuar, 18)
        b.pack()
        b.bind("<Return>", lambda e: al_continuar())     #con Enter o con la barra espaciadora también se continúa
        b.focus_set()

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

        zona = tk.Frame(self,bg=FONDO)
        zona.pack()
        self.inventario = tk.Canvas(zona,width=228,height=324,bg=PANEL,highlightthickness=0)
        self.inventario.pack(side="right",padx=(32,0))
        self.vista = TableroVista(zona, al_hacer_clic=self.colocar, al_pasar=self.previsualizar)
        self.vista.pack(side="left",pady=6)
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
        boton(barra, "Menú", master.confirmar_salida).pack(side="left", padx=6)
        self.actualizar()

    def actualizar(self):
        c = self.inventario
        c.delete("all")
        c.create_text(18,24,text=f"TU FLOTA     {self.indice} / {len(FLOTA)}",anchor="w",font=FUENTE_NEGRITA,fill=TEXTO)
        for i,(nombre,tam) in enumerate(FLOTA):
            y = 60 + 55*i
            tono = "#74e6c6" if i < self.indice else ACENTO if i == self.indice else "#96b2c5"
            if i == self.indice:
                c.create_rectangle(0,y-16,228,y+37,fill="#224964",outline="")
            c.create_text(18,y,text=nombre,anchor="w",font=FUENTE_NEGRITA,fill=tono)
            c.create_text(206,y,text="✓" if i < self.indice else str(tam),anchor="e",font=FUENTE_NEGRITA,fill=tono)
            fin = 18 + tam*29
            c.create_polygon(18,y+15,fin,y+15,fin-10,y+25,24,y+25,fill=tono)
            c.create_rectangle(32,y+10,fin-20,y+14,fill=tono,outline="")
            for j in range(tam-1):
                x = 47+29*j
                c.create_line(x,y+15,x,y+25,fill=PANEL,width=2)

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
        self.etiqueta_estado = tk.Label(self, text="", font=("Segoe UI", 16, "bold"),
                                        fg="white", bg=GRIS_ESPERA)
        self.etiqueta_estado.pack(fill="x", padx=14, pady=(10, 6), ipady=4)
        #KRAKEN: barra de vida y aviso rojo (solo se muestran en modo local cuando hay Kraken)
        self.etiqueta_kraken = etiqueta_texto(self, "", 13, True, "#e59866")
        self.banner = tk.Label(self, text="", font=("Segoe UI", 16, "bold"),
                               fg="white", bg="#c0392b")
        centro = tk.Frame(self, bg=FONDO)
        centro.pack()
        izq = tk.Frame(centro, bg=FONDO)
        izq.pack(side="left", padx=14)
        self.titulo_propio = tk.Label(izq, text="⚓ TU FLOTA", font=("Segoe UI", 12, "bold"),
                                      fg="white", bg=AZUL_PROPIO)
        self.titulo_propio.pack(fill="x", pady=(0, 4), ipady=2)
        self.vista_propia = TableroVista(izq)
        self.vista_propia.config(highlightthickness=3, highlightbackground=AZUL_PROPIO)
        self.vista_propia.pack()

        der = tk.Frame(centro, bg=FONDO)
        der.pack(side="left", padx=14)
        self.titulo_rival = tk.Label(der, text="🎯 FLOTA ENEMIGA · dispara aquí",
                                     font=("Segoe UI", 12, "bold"), fg="white", bg=ROJO_ENEMIGO)
        self.titulo_rival.pack(fill="x", pady=(0, 4), ipady=2)
        self.vista_rival = TableroVista(der, al_hacer_clic=self.clic_rival, al_pasar=self.apuntar)
        self.vista_rival.config(highlightthickness=3, highlightbackground=ROJO_ENEMIGO)
        self.vista_rival.pack()

        etiqueta_texto(self, "Mar azul = sin explorar  ·  ondas = agua  ·  brasas = tocado  ·  cruz = hundido",
                       10, False, "#aab7c4").pack(pady=(6, 0))
        self.etiqueta_mensaje = etiqueta_texto(self, "", 13)
        self.etiqueta_mensaje.pack(pady=(4, 4))
        if app.modo in ("servidor", "cliente"):   #las frases solo existen cuando hay dos computadoras
            self.etiqueta_chat = Radio(self)
            self.etiqueta_chat.pack(pady=(0, 6))
        else:
            self.etiqueta_chat = None


        barra = tk.Frame(self, bg=FONDO)
        barra.pack()
        self.boton_turno = boton(barra, "Terminar turno", lambda: None)
        self.boton_revancha = boton(barra, "Jugar otra vez", lambda: None)
        boton(barra, "Salir al menú", app.confirmar_salida).pack(side="left", padx=6)
        self.boton_sonido = boton(barra, "🔊 Sonido" if app.sonidos.activo else "🔇 Silencio", self.alternar_sonido)
        self.boton_sonido.pack(side="left", padx=6)
        self.musica = tk.BooleanVar(value=app.musica_habilitada)
        tk.Checkbutton(barra, text="♫ Música", variable=self.musica, font=FUENTE,
                       bg=FONDO, fg=TEXTO, selectcolor=PANEL, activebackground=PANEL,
                       activeforeground=ACENTO, cursor="hand2",
                       command=lambda: app.configurar_musica(self.musica.get())).pack(side="left", padx=4)
        if self.etiqueta_chat is not None:
            boton(barra, "💬 Frases", app.abrir_frases).pack(side="left", padx=6)

        Costa(self)
        self.pulpo = AvisoKraken(self)

    def actualizar_tableros(self, propio, rival, barcos_propio=None, barcos_rival=None):
        self.vista_propia.barcos = barcos_propio
        self.vista_rival.barcos = barcos_rival
        self.vista_propia.mostrar(propio)
        self.vista_rival.mostrar(rival)

    def poner_nombres(self, propio, rival):
        """Rotula los tableros con los nombres para que nadie confunda cuál es cuál"""
        self.titulo_propio.config(text=f"⚓ TU FLOTA · {propio}")
        self.titulo_rival.config(text=f"RIVAL  ·  {rival}")

    def poner_turno(self, mio, nombre_rival):
        self.mi_turno = mio
        self.vista_rival.preview = None
        if mio:
            self.etiqueta_estado.config(text="TU TURNO   •   Elige una casilla en el tablero derecho", bg=VERDE_TURNO)
        else:
            self.etiqueta_estado.config(text=f"⏳ Turno de {nombre_rival}... espera", bg=GRIS_ESPERA)
        self.vista_rival.config(cursor="crosshair" if mio else "arrow")

    def apuntar(self, celda):
        """Resalta la casilla bajo el mouse en el tablero enemigo: verde = se puede disparar, roja = ya atacada"""
        v = self.vista_rival
        if not self.mi_turno or celda is None:
            if v.preview is not None:
                v.preview = None
                v.dibujar()
            return
        if v.preview and v.preview[0] == [celda]:
            return
        fila, col = celda
        libre = v.codigo[fila * TAMANO + col] == AGUA or (v.kraken is not None and celda in v.kraken)
        v.preview = ([celda], libre)
        v.dibujar()

    def alternar_sonido(self):
        activo = self.app.alternar_sonido()
        self.boton_sonido.config(text="🔊 Sonido" if activo else "🔇 Silencio")

    def mostrar_mensaje(self, texto):
        self.etiqueta_mensaje.config(text=texto)

    def lanzar_tinta(self, destino, fila, col, resultado, origen, al_llegar=None):
        """Mantiene visible el punto de lanzamiento hasta que llega la esfera."""
        self.en_vuelo = True
        rival = self.vista_rival
        final = rival.kraken
        rival.kraken = origen
        rival.nadando = None
        rival.dibujar()
        flota = "Tu flota" if destino is self.vista_propia else "Flota rival"
        efecto = "barco hundido" if resultado == RES_HUNDIDO else "impacto"
        self.pulpo.anunciar("ataque", f"{flota}   •   {chr(65+fila)}{col+1}   •   {efecto}")
        self.app.reproducir_sonido("kraken")
        x0, y0 = rival._centro_zona(origen)
        x1 = MARGEN + (col+.5)*CELDA
        y1 = MARGEN + (fila+.5)*CELDA
        vistas = (rival, self.vista_propia)
        def paso(n):
            for v in vistas:
                v.tinta = []
            if n < 25:
                dx = destino.winfo_rootx()-rival.winfo_rootx()
                dy = destino.winfo_rooty()-rival.winfo_rooty()
                for j in range(8,-1,-1):
                    t = max(0,(n-j*.55)/24)
                    x = x0+(x1+dx-x0)*t
                    y = y0+(y1+dy-y0)*t
                    y -= min(72,y-14)*math.sin(math.pi*t)
                    for v in vistas:
                        u = x+rival.winfo_rootx()-v.winfo_rootx()
                        a = y+rival.winfo_rooty()-v.winfo_rooty()
                        v.tinta.append((u,a,12-j,"#ae73ff" if j else "#59268a"))
                        if not j:
                            v.tinta.append((u-2,a-3,6,"#f8ddff"))
                self.after(30,paso,n+1)
            else:
                rival.kraken = final
                self.en_vuelo = False
                if al_llegar:
                    al_llegar()
                destino.explotar(fila,col,resultado)
                destino.sacudir(7)
                self.app.reproducir_sonido("hundido" if resultado == RES_HUNDIDO else "tocado")
            for v in vistas:
                if n < 25:
                    v.dibujar_tinta()
                else:
                    v.dibujar()
        paso(0)

    def clic_rival(self, fila, col):
        if getattr(self,"en_vuelo",False) or not self.mi_turno:
            return
        if self.app.disparar(fila, col):
            self.mi_turno = False
            self.vista_rival.config(cursor="arrow")
        else:
            self.mostrar_mensaje("Esa casilla ya fue atacada. Elige otra.")

    def pedir_terminar_turno(self, comando):
        """Modo local:después de disparar, hay que presionar para pasar la computadora"""
        self.etiqueta_estado.config(text="Disparo realizado. Pasando el turno...", bg=GRIS_ESPERA)
        self.boton_turno.config(command=comando, text="Siguiente ▶")
        self.boton_turno.pack(side="left", padx=6)

    def mostrar_revancha(self, comando):
        """Al terminar la partida: boton para jugar otra vez"""
        self.boton_revancha.config(command=comando, state="normal")
        self.boton_revancha.pack(side="left", padx=6)

    def esperando_revancha(self):
        self.boton_revancha.config(state="disabled")
        self.etiqueta_estado.config(text="Esperando la respuesta del otro jugador...", bg=GRIS_ESPERA)

    def terminar(self, texto):
        self.mi_turno = False
        self.etiqueta_estado.config(text=texto, bg="#b8860b")
        self.vista_rival.config(cursor="arrow")

    def mostrar_frase(self, texto, propia):
        if self.etiqueta_chat is not None:
            self.etiqueta_chat.emitir(texto, propia)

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
        self.banner.place(x=0,y=8,relwidth=1)
        self.banner.lift()
        self._parpadear(veces, color)

    def _parpadear(self, veces, color):
        try:
            if veces == 0:
                self.banner.place_forget()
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
        try:   #que la ventana quepa también en pantallas bajas (laptops de 768 px de alto)
            alto = max(600, min(760, self.winfo_screenheight() - 90))
        except (TypeError, tk.TclError):
            alto = 700
        global CELDA
        CELDA = 28 if alto < 650 else 32 if alto < 700 else 36
        self.geometry(f"900x{alto}")
        self.minsize(860, min(alto, 640))
        self.cola = queue.Queue()
        self.sonidos = Sonidos(activo=True)
        self.perfiles = PerfilesCapitanes()
        self.musica_habilitada = True
        self.sonidos.iniciar_musica()
        self.pantalla = None
        self.modo = None            # "local", "servidor" o "cliente"
        self.motor = None           # ServidorJuego o ClienteJuego
        self.partida = None         # PartidaLocal
        self.panel_frases = None    # ventanita de frases (si está abierta)
        self._relevo_id = None      # modo local: temporizador que pasa el turno solo
        self.local_relevo = True    # modo local: ¿mostrar pantalla de relevo entre turnos?
        self.protocol("WM_DELETE_WINDOW", self.salir)
        self.mostrar(PantallaMenu(self, self))
        self.after(100, self.revisar_cola)

    # ----------navegacion-------
    def mostrar(self, pantalla):
        if not isinstance(pantalla, PantallaJuego):
            self.cerrar_panel_frases()      #la ventanita de frases solo existe durante la partida
        if self.pantalla is not None:
            self.pantalla.destroy()
        if self.musica_habilitada and not isinstance(pantalla, PantallaRelevo):
            self.sonidos.iniciar_musica(isinstance(pantalla, PantallaJuego))
        self.pantalla = pantalla
        self.pantalla.pack(fill="both", expand=True)

    def configurar_musica(self, habilitada):
        """El volumen baja durante la partida."""
        self.musica_habilitada = bool(habilitada)
        if self.musica_habilitada:
            self.sonidos.iniciar_musica(isinstance(self.pantalla, PantallaJuego))
        else:
            self.sonidos.detener_musica()

    def volver_menu(self):
        self._cancelar_relevo()
        if self.motor:
            self.motor.cerrar()
        self.motor = None
        self.cola = queue.Queue()
        self.partida = None
        self.modo = None
        self.mostrar(PantallaMenu(self, self))
        if self.musica_habilitada:
            self.sonidos.iniciar_musica()

    def confirmar_salida(self):
        if messagebox.askyesno("Salir", "¿Seguro que quieres abandonar la partida?"):
            self.volver_menu()

    def salir(self):
        self._cancelar_relevo()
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

    def registrar_resultado_perfiles(self, nombres, ganador, modo):
        for nombre in nombres:
            if nombre:
                try:
                    self.perfiles.registrar_partida(nombre, nombre == ganador, modo=modo)
                except OSError:
                    pass   # si no se puede guardar el perfil, la partida igual debe terminar bien

    def preguntar(self, titulo, texto, inicial=""):
        respuesta = simpledialog.askstring(titulo, texto, initialvalue=inicial, parent=self)
        return None if respuesta is None else respuesta.strip()

    # -------------eventos de red------------
    def receptor(self):
        # Las respuestas tardías de una sala cancelada quedan en su cola anterior.
        cola = self.cola
        return lambda tipo, **datos: cola.put((tipo, datos))

    def revisar_cola(self):
        try:
            while not getattr(self.pantalla, "en_vuelo", False):
                tipo, datos = self.cola.get_nowait()
                self.manejar_evento(tipo, datos)
        except queue.Empty:
            pass
        finally:
            self.after(100, self.revisar_cola)

    def pantalla_de_juego(self):
        if not isinstance(self.pantalla, PantallaJuego):
            self.mostrar(PantallaJuego(self, self))
            if self.motor is not None:
                self.pantalla.poner_nombres(getattr(self.motor, "nombre", "Tú"),
                                            getattr(self.motor, "nombre_rival", "el rival"))
        return self.pantalla

    def alternar_sonido(self):
        """Silencia o activa todos los sonidos. Devuelve True si quedaron activados"""
        self.sonidos.activo = not self.sonidos.activo
        if not self.sonidos.activo:
            self.sonidos.detener_musica()
        elif self.musica_habilitada:
            self.sonidos.iniciar_musica(isinstance(self.pantalla, PantallaJuego))
        return self.sonidos.activo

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
            self.mostrar(PantallaColocacion(self, f"Coloca tus barcos (rival: {d['rival']})",
                                            self.flota_lista_red))
        elif tipo == "estado":
            self.pantalla_de_juego().actualizar_tableros(d["propio"], d["rival"], self.flota_propia, d.get("hundidos", []))
        elif tipo == "turno":
            self.pantalla_de_juego().poner_turno(d["mio"], d["nombre"])
        elif tipo == "kraken":
            pantalla = self.pantalla_de_juego()
            pantalla.poner_kraken_estado(d)
            evento = d.get("evento", "estado")
            if evento == "aparicion":
                self.reproducir_sonido("kraken")
                pantalla.vista_rival.emerger()
                pantalla.pulpo.anunciar("alarma")
            elif evento == "derrotado":
                self.reproducir_sonido("victoria")
                pantalla.pulpo.anunciar("derrota")
            elif evento == "huida":
                self.reproducir_sonido("kraken")
                pantalla.pulpo.anunciar("huye")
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
            pantalla.lanzar_tinta(vista, d["fila"], d["col"], d["resultado"],
                                   pantalla.vista_rival.kraken)
        elif tipo == "resultado":
            resultado = d["resultado"]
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
                mi_nombre = getattr(self.motor, "nombre", "")
                self.registrar_resultado_perfiles([mi_nombre], mi_nombre if d["gane"] else "", "LAN")
            pantalla = self.pantalla_de_juego()
            pantalla.terminar(texto)
            pantalla.mostrar_revancha(self.pedir_revancha)
            premiacion(pantalla, d["ganador"], d["gane"])
            pantalla.after(450, lambda: self.reproducir_sonido('victoria' if d['gane'] else 'derrota'))
        elif tipo == "revancha":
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
        self.flota_propia = celdas_de(tablero)
        try:
            self.motor.fijar_flota(tablero)
        except OSError:
            self.manejar_evento("desconexion", {})
            return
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
        try:
            return self.motor.disparar(fila, col)
        except OSError:
            self.cola.put(("desconexion", {}))
            return False

    # -----------modo servidor/cliente----------
    def iniciar_servidor(self):
        nombre = self.preguntar("Crear partida", "Tu nombre:", "Servidor")
        if nombre is None:
            return
        self.modo = "servidor"
        self.motor = ServidorJuego(limpiar_nombre(nombre, "Servidor"), self.receptor())
        try:
            puerto = PUERTO
            try:
                self.motor.iniciar(puerto)
            except OSError as error:
                if error.errno not in (48, 98, 10048):
                    raise
                puerto = PUERTO + 1
                self.motor.iniciar(puerto)
        except OSError as e:
            messagebox.showerror(
                "No se pudo crear la partida",
                f"No se pudo abrir el puerto {puerto}.\n\nLo más probable es que ya haya otro juego abierto "
                f"como servidor en esta computadora. Ciérralo e inténtalo de nuevo.\n\nDetalle técnico: {e}")
            self.volver_menu()
            return
        ips = ips_locales()
        detalle = "En la misma red, comparte esta dirección\n" + (
            "   ·   ".join(f"{ip}:{puerto}" for ip in ips)
            or "Consulta la IPv4 de Wi-Fi con ipconfig y añade :" + str(puerto))
        detalle += f"\n\nPara jugar en dos ventanas de esta computadora usa 127.0.0.1:{puerto}"
        self.mostrar(PantallaEspera(self, self, "Esperando al otro jugador...", detalle))

    def iniciar_cliente(self):
        nombre = self.preguntar("Unirse a partida", "Tu nombre:", "Cliente")
        if nombre is None:
            return
        host = self.preguntar("Unirse a partida", "IP del servidor (ej. 192.168.1.10) o IP:puerto.\nEn el mismo equipo usa 127.0.0.1.")
        if not host:
            return
        direccion, separador, numero = host.partition(":")
        try:
            host = str(ipaddress.IPv4Address(direccion.strip())) if direccion.lower() != "localhost" else "127.0.0.1"
            puerto = int(numero) if separador else PUERTO
            if not 1 <= puerto <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror("Dirección inválida", "Escribe una IPv4 como 192.168.1.10 o 192.168.1.10:5000.")
            return
        self.modo = "cliente"
        self.motor = ClienteJuego(limpiar_nombre(nombre, "Cliente"), self.receptor())
        self.motor.conectar(host, puerto)
        self.mostrar(PantallaEspera(self, self, "Conectando...",
                                    f"Buscando al servidor en {host}:{puerto}\n(si no responde en 10 segundos, te diré qué revisar)"))

    # -----------modo local------------
    def iniciar_local(self):
        n1 = self.preguntar("Modo local", "👤Nombre del Jugador 1:", "Jugador 1")
        if n1 is None:
            return
        n2 = self.preguntar("Modo local", "👤Nombre del Jugador 2:", "Jugador 2")
        if n2 is None:
            return
        self.local_relevo = messagebox.askyesno(
            "Modo local",
            "¿Ocultar la pantalla entre turnos?\n\n"
            "SÍ: aparece una pantalla de relevo para que cada jugador tape su flota "
            "(recomendado si comparten la computadora).\n"
            "NO: el turno pasa directo, más rápido.")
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
        # La flota dañada conserva su aspecto anterior hasta el impacto.
        propios, enemigos = p.tableros[p.turno], p.tableros[rival]
        for aviso in p.avisos:
            if aviso[0] == "ataque":
                if aviso[2] == p.turno:
                    propios = aviso[-1]
                else:
                    enemigos = aviso[-1]
        pantalla.actualizar_tableros(propios.codificar(False), enemigos.codificar(True),
                                     celdas_de(propios), enemigos.hundidos())
        pantalla.poner_turno(True, "")
        pantalla.poner_nombres(p.nombres[p.turno], p.nombres[rival])
        pantalla.etiqueta_estado.config(
            text=f"🎯 Turno de {p.nombres[p.turno]}: haz clic en el tablero ROJO (el enemigo)")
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
            pantalla.alerta("El mar vuelve a la calma", "#2a7ab0", 4)
            pantalla.vista_propia.poner_tormenta(False)
            pantalla.vista_rival.poner_tormenta(False)
        elif tipo == "alarma":
            self.reproducir_sonido("kraken")
            pantalla.pulpo.anunciar("regreso" if "VUELTO" in texto else "alarma")
            pantalla.vista_rival.emerger()
        elif tipo == "huye":
            pantalla.pulpo.anunciar("huye")
        elif tipo == "ataque":
            jugador, f, c, resultado, origen, anterior = extra
            vista = pantalla.vista_propia if jugador == p.turno else pantalla.vista_rival
            def impacto():
                tablero = p.tableros[jugador]
                oculto = jugador != p.turno
                vista.barcos = tablero.hundidos() if oculto else celdas_de(tablero)
                vista.mostrar(tablero.codificar(oculto))
                pantalla.after(550, lambda: self.mostrar_avisos_kraken(pantalla))
            pantalla.lanzar_tinta(vista, f, c, resultado, origen, impacto)
            return
        pantalla.after(espera, lambda: self.mostrar_avisos_kraken(pantalla))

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
                pantalla.pulpo.anunciar("derrota")
            else:
                self.reproducir_sonido("tocado")
            self._despues_de_disparar_local(pantalla)
            return True
        if p.ganador:
            self.registrar_resultado_perfiles(list(p.nombres.values()), p.nombres[p.ganador], "local")
            # al final se revelan los dos tableros completos
            pantalla.actualizar_tableros(p.tableros[jugador].codificar(False),
                                         p.tableros[rival].codificar(False),
                                         celdas_de(p.tableros[jugador]), celdas_de(p.tableros[rival]))
            pantalla.vista_rival.explotar(fila, col, resultado)
            texto = f"¡Ganó {p.nombres[jugador]}🏆!"
            pantalla.terminar(texto)
            pantalla.mostrar_mensaje(describir_jugada(resultado, p.nombres[jugador], fila, col))
            pantalla.mostrar_revancha(self.local_revancha)
            premiacion(pantalla, p.nombres[jugador], True)
            pantalla.after(450, lambda: self.reproducir_sonido('victoria'))
        else:
            pantalla.actualizar_tableros(p.tableros[jugador].codificar(False),
                                         p.tableros[rival].codificar(True),
                                         celdas_de(p.tableros[jugador]), p.tableros[rival].hundidos())
            pantalla.vista_rival.explotar(fila, col, resultado)
            pantalla.vista_rival.sacudir(7)
            pantalla.mostrar_mensaje(describir_jugada(resultado, p.nombres[jugador], fila, col))
            self._despues_de_disparar_local(pantalla)
        return True

    def local_revancha(self):
        """Modo local: otra partida con los mismos jugadores"""
        p = self.partida
        self.partida = PartidaLocal(p.nombres[1], p.nombres[2])
        self.local_colocar(1)

    def _despues_de_disparar_local(self, pantalla):
        """Modo local: se ve el resultado un momento y el turno pasa solo, sin botones que apretar"""
        pantalla.pedir_terminar_turno(self.local_siguiente_turno)   #botón «Siguiente» por si quieren saltar la pausa
        self._cancelar_relevo()
        self._relevo_id = self.after(PAUSA_TURNO_MS, self.local_siguiente_turno)

    def _cancelar_relevo(self):
        if self._relevo_id is not None:
            try:
                self.after_cancel(self._relevo_id)
            except tk.TclError:
                pass
            self._relevo_id = None

    def local_siguiente_turno(self):
        self._cancelar_relevo()
        if self.modo != "local" or self.partida is None:     #ya salieron de la partida
            return
        self.partida.pasar_turno()
        self.partida.avanzar_kraken()     #KRAKEN: puede aparecer o atacar
        if self.local_relevo:
            self.mostrar(PantallaRelevo(
                self, f"Turno de {self.partida.nombres[self.partida.turno]}. Pásale la computadora.",
                self.local_turno))
        else:
            self.local_turno()


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
