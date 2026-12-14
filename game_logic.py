"""
Lógica del juego Guerra Naval
"""
from copy import deepcopy
import random
import threading
#----------Constantes----------
TAMANO = 10
AGUA = "~"      #casilla sin explorar
BARCO = "B"     #parte de un barco (solo se ve en el tablero propio)
TOCADO = "X"    #barco impactado
FALLO = "o"     #disparo al agua
HUNDIDO = "#"   #barco completamente hundido
RES_AGUA = "AGUA"
RES_TOCADO = "TOCADO"   #resultados de un disparo
RES_HUNDIDO = "HUNDIDO"
RES_KRAKEN = "KRAKEN"                 #KRAKEN: disparo que golpea al Kraken
RES_KRAKEN_MUERTO = "KRAKEN_MUERTO"   #KRAKEN: disparo que lo derrota
KRAKEN_VIDA = 5                       #KRAKEN: puntos de vida
KRAKEN_APARICIONES = 2                #KRAKEN: veces que aparece en cada partida (minimo 2)
KRAKEN_MAX_TURNOS = 10                #KRAKEN: turnos que aguanta en el tablero antes de huir
FLOTA = [
    ("Portaaviones", 5),
    ("Acorazado", 4),
    ("Crucero", 3),
    ("Submarino", 3),
    ("Destructor", 2),
]

PUERTO = 5000 #por donde el servidor recibe conexiones 
SEP = ";"  #separador de mensajes de red
#-----------------Coordenadas y textos-----------
def parse_coordenada(texto):
    """Convierte lo que escribe el jugador en (fila, col) para el programa, si no entiende el texto devuelve None"""
    t = texto.strip().upper().replace(" ", "")
    try: #atrapa los errores cuando el texto no tiene sentido
        if "," in t:
            f, c = t.split(",")
            fila, col = int(f) - 1, int(c) - 1
        else:
            fila, col = ord(t[0]) - ord("A"), int(t[1:]) - 1
    except (ValueError, IndexError):
        return None
    if 0 <= fila < TAMANO and 0 <= col < TAMANO: #revisa que la fila y la columna esten dentro del tablero
        return fila, col
    return None

def etiqueta(fila, col):
    """(1, 6) a 'B7' (para mostrar al jugador)."""
    return f"{chr(ord('A') + fila)}{col + 1}" #chr convierte un numero en letra

def a_texto_red(fila, col): #prepara la coordenada para el mensaje de red
    """(2, 4) a '3,5' (formato fila,columna del protocolo, contando desde 1)"""
    return f"{fila + 1},{col + 1}"

def describir_jugada(resultado, atacante, fila, col, mio=False):
    """arma la frase que ve el jugador después de un disparo"""
    frases = {RES_AGUA: "agua", RES_TOCADO: "¡TOCADO!", RES_HUNDIDO: "¡HUNDIDO!",
              RES_KRAKEN: "¡KRAKEN GOLPEADO!",
              RES_KRAKEN_MUERTO: "¡KRAKEN DERROTADO!"} #diccionario
    quien = "Tú disparaste" if mio else f"{atacante} disparó"
    return f"{quien} a {etiqueta(fila, col)}: {frases[resultado]}"

def limpiar_nombre(nombre, defecto="Jugador"):
    """Quita el separador del protocolo y evita nombres vacíos"""
    nombre = "".join(ch for ch in (nombre or "") if ch.isprintable()).strip().replace(SEP, "")
    return nombre[:20] or defecto

# ---------- Frases y emojis (modo en red) ----------
# Cada frase es (emoji, texto, sonido o None). Por la red viaja SOLO el número de la frase,
# nunca texto escrito por el jugador: asi nadie puede enviar insultos ni romper el protocolo.
FRASES = [
    ("👋", "¡Hola, capitán!", "saludo"),
    ("🍀", "¡Buena suerte!", "suerte"),
    ("👍", "¡Buen tiro!", "acierto"),
    ("😅", "¡Uy, por poco!", "casi"),
    ("😮", "¡No me lo esperaba!", "sorpresa"),
    ("😀", "¡Qué alegría!", "alegria"),
    ("😢", "¡Qué mala suerte!", "tristeza"),
    ("😡", "¡Eso no se vale!", "enojo"),
    ("😏", "Tu flota está en peligro", "burla"),
    ("🤔", "Déjame pensar...", "pensar"),
    ("⏳", "¡Apúrate, capitán!", "prisa"),
    ("🤝", "¡Buena partida!", "respeto"),
    ("🔄", "¿Revancha?", "revancha"),
]
FRASE_ESPERA = 1.5   #segundos minimos entre dos frases del mismo jugador (evita el spam)

def indice_frase(valor):
    """Convierte lo que llegó por la red en el número de una frase válida, o None."""
    try:
        i = int(valor)
    except (ValueError, TypeError):
        return None
    return i if 0 <= i < len(FRASES) else None

# ----------Tablero------------
class Tablero:
    """Tablero de un jugador, guarda sus barcos y los disparos recibidos"""
    def __init__(self):   #tablero vacio
        self.limpiar()

    def limpiar(self):
        self.celdas = [[AGUA for _ in range(TAMANO)] for _ in range(TAMANO)]
        self.barcos = []      
        self.disparos = set()  

    def celdas_de_barco(self, tam, fila, col, horizontal):
        """Casillas que ocuparia un barco"""
        return [(fila, col + i) if horizontal else (fila + i, col) for i in range(tam)]

    def puede_colocar(self, tam, fila, col, horizontal): #recorre las casillas que ocuparía el barco
        for f, c in self.celdas_de_barco(tam, fila, col, horizontal):
            if not (0 <= f < TAMANO and 0 <= c < TAMANO) or self.celdas[f][c] != AGUA:
                return False
        return True

    def colocar_barco(self, nombre, tam, fila, col, horizontal):
        """Coloca un barco si cabe y no se cruza con otro, true si se pudo"""
        if not self.puede_colocar(tam, fila, col, horizontal):
            return False
        celdas = self.celdas_de_barco(tam, fila, col, horizontal)
        for f, c in celdas:
            self.celdas[f][c] = BARCO
        self.barcos.append({
            "nombre": nombre, "tam": tam, "fila": fila, "col": col,
            "horizontal": horizontal, "celdas": celdas, "tocadas": set(),
        })
        return True

    def colocar_aleatorio(self):
        """Coloca toda la flota en posiciones aleatorias validas"""
        self.limpiar()
        for nombre, tam in FLOTA:
            while True:
                if self.colocar_barco(nombre, tam, random.randrange(TAMANO),
                                      random.randrange(TAMANO), random.choice([True, False])):
                    break

    def recibir_disparo(self, fila, col):
        """Procesa un disparo y devuelve RES_AGUA, RES_TOCADO o RES_HUNDIDO
        Lanza ValueError si la coordenada es invalida o ya fue atacada"""
        if not (0 <= fila < TAMANO and 0 <= col < TAMANO):
            raise ValueError("Coordenada fuera del tablero.")
        if (fila, col) in self.disparos:
            raise ValueError("Esa casilla ya fue atacada.")
        self.disparos.add((fila, col))

        if self.celdas[fila][col] != BARCO:
            self.celdas[fila][col] = FALLO
            return RES_AGUA

        self.celdas[fila][col] = TOCADO
        for barco in self.barcos:
            if (fila, col) in barco["celdas"]:
                barco["tocadas"].add((fila, col))
                if len(barco["tocadas"]) == barco["tam"]:
                    for f, c in barco["celdas"]:
                        self.celdas[f][c] = HUNDIDO
                    return RES_HUNDIDO
                break
        return RES_TOCADO

    def todos_hundidos(self): #determina al ganador cuando todas las casillas fueron disparadas
        return bool(self.barcos) and all(len(b["tocadas"]) == b["tam"] for b in self.barcos)

    def codificar(self, ocultar_barcos):
        """Tablero como texto de 100 caracteres 
        Con ocultar_barcos=True no revela donde hay barcos sin tocar"""
        texto = "".join("".join(fila) for fila in self.celdas)
        return texto.replace(BARCO, AGUA) if ocultar_barcos else texto

    def hundidos(self):
        """Solo se comparte la geometría de los barcos ya destruidos."""
        return [b["celdas"] for b in self.barcos if len(b["tocadas"]) == b["tam"]]

    def serializar_flota(self):
        """Posición de los barcos como texto, para enviarla por la red"""
        return ",".join(
            f"{b['nombre']}:{b['fila']}:{b['col']}:{'H' if b['horizontal'] else 'V'}"
            for b in self.barcos
        )

    @classmethod #etiqueta(decorador) pertenece a clase
    def desde_flota(cls, texto):
        """Reconstruye un tablero desde serializar_flota()
        Devuelve None si la flota es inválida"""
        esperado = dict(FLOTA)
        tablero = cls()
        vistos = set()
        try:
            for item in texto.split(","):
                nombre, fila, col, ori = item.split(":")
                if nombre not in esperado or nombre in vistos or ori not in ("H", "V"):
                    return None
                vistos.add(nombre)
                if not tablero.colocar_barco(nombre, esperado[nombre], int(fila), int(col), ori == "H"):
                    return None
        except ValueError:
            return None
        return tablero if len(vistos) == len(esperado) else None


# ---------- KRAKEN (modo local y modo LAN) ---------
class Kraken:
    """Monstruo que aparece al azar, ocupa 2x2 casillas y tiene 5 puntos de vida.
    Aparece KRAKEN_APARICIONES veces por partida: si lo derrotan (o si se va solo) vuelve despues"""

    def __init__(self):
        self.activo = False      #True mientras esta en el tablero
        self.derrotado = False   #True si el ultimo Kraken fue vencido
        self.vida = KRAKEN_VIDA
        self.casillas = set()    #las 4 casillas que ocupa
        self.turnos = 0          #turnos desde su ultimo ataque
        self.en_tablero = 0      #turnos que lleva en el tablero
        self.anterior = None     #zona donde estaba antes de moverse (para animar el nado)
        self.apariciones = 0     #cuantas veces ha aparecido en esta partida
        self.espera = random.randint(4, 10)   #turnos que faltan para que aparezca
        self.golpeadas = set()   #casillas donde ya lo golpearon en esta aparicion

    def aparecer(self):
        """Elige una zona de 2x2 al azar (0 a 8 para que quepa en el tablero)"""
        fila = random.randrange(TAMANO - 1)
        col = random.randrange(TAMANO - 1)
        self.casillas = self._zona(fila, col)
        self.golpeadas = set()
        self.anterior = None
        self.activo = True
        self.derrotado = False
        self.vida = KRAKEN_VIDA
        self.turnos = 0
        self.en_tablero = 0
        self.apariciones += 1

    def _zona(self, fila, col):
        """Las 4 casillas de un cuadro de 2x2 cuya esquina de arriba a la izquierda es (fila, col)"""
        return {(fila, col), (fila + 1, col), (fila, col + 1), (fila + 1, col + 1)}

    def mover(self):
        """Nada a otra zona cercana (hasta 3 casillas de distancia) distinta de la actual"""
        self.anterior = set(self.casillas)
        fila = min(f for f, c in self.casillas)
        col = min(c for f, c in self.casillas)
        while True:
            nueva_fila = max(0, min(TAMANO - 2, fila + random.randint(-3, 3)))
            nueva_col = max(0, min(TAMANO - 2, col + random.randint(-3, 3)))
            if (nueva_fila, nueva_col) != (fila, col):
                break
        self.casillas = self._zona(nueva_fila, nueva_col)

    def _desaparecer(self):
        """Se va del tablero y se decide cuanto falta para la siguiente aparicion"""
        self.activo = False
        self.casillas = set()
        self.golpeadas = set()   #al irse, esas casillas vuelven a ser disparables
        self.anterior = None
        self.espera = random.randint(4, 8)

    def irse(self):
        """Se sumerge y huye (nadie lo derroto a tiempo)"""
        self._desaparecer()

    def recibir_golpe(self):
        """Le quita 1 de vida. Devuelve RES_KRAKEN o RES_KRAKEN_MUERTO"""
        self.vida -= 1
        if self.vida <= 0:
            self.derrotado = True
            self._desaparecer()
            return RES_KRAKEN_MUERTO
        return RES_KRAKEN


# ---------- Partida local---------
class PartidaLocal:
    """Dos jugadores en la misma computadoran por turnos"""

    def __init__(self, nombre1, nombre2):
        self.nombres = {1: limpiar_nombre(nombre1, "Jugador 1"), 2: limpiar_nombre(nombre2, "Jugador 2")}
        self.tableros = {1: Tablero(), 2: Tablero()}
        self.turno = random.choice([1, 2])  #asignacion aleatoria de quien empieza
        self.ganador = None
        self.kraken = Kraken()   #KRAKEN
        self.rondas = 0          #KRAKEN: turnos jugados
        self.avisos = []         # avisos pendientes para la interfaz
        self.turnos_desde_evento = 0
        self.tormenta_activa = False

    def disparar(self, fila, col):
        """El jugador en turno dispara al rival. Devuelve el resultado
        Lanza ValueError si la casilla es invalida o repetida"""
        # KRAKEN: el mismo disparo no puede dañar dos veces al monstruo mientras esté en el tablero.
        if self.kraken.activo and (fila, col) in self.kraken.casillas:
            if (fila, col) in self.kraken.golpeadas:
                raise ValueError("Esa casilla ya fue atacada.")
            self.kraken.golpeadas.add((fila, col))
            return self.kraken.recibir_golpe()
        rival = 3 - self.turno
        resultado = self.tableros[rival].recibir_disparo(fila, col)
        if self.tableros[rival].todos_hundidos():
            self.ganador = self.turno
        return resultado

    def pasar_turno(self):
        self.turno = 3 - self.turno

    # ---- KRAKEN: aparicion y ataques ----
    def avanzar_kraken(self):
        """Se llama al terminar cada turno: puede hacer aparecer al Kraken,
        hacer que ataque (cada 2 turnos) o que se vaya. Deja avisos para la interfaz"""
        k = self.kraken
        self.rondas += 1
        self.turnos_desde_evento += 1
        # Evento visual equilibrado: no modifica precisión ni reglas de disparo.
        if self.tormenta_activa and self.turnos_desde_evento >= 2:
            self.tormenta_activa = False
            self.avisos.append(("calma", "La tormenta se alejó. El mar vuelve a la calma."))
        elif (not self.tormenta_activa and self.turnos_desde_evento >= 6
              and random.random() < 0.22):
            self.tormenta_activa = True
            self.turnos_desde_evento = 0
            self.avisos.append(("tormenta", "¡TORMENTA EN EL OCÉANO!\nRayos y lluvia cubren el mar. Las reglas de disparo no cambian."))
        if k.activo:
            k.turnos += 1
            k.en_tablero += 1
            if k.turnos >= 2:
                k.turnos = 0
                self._ataque_kraken()
            k.mover()                 #el Kraken nada a otra zona cada turno
            if k.en_tablero >= KRAKEN_MAX_TURNOS:
                k.irse()
                if k.apariciones < KRAKEN_APARICIONES:
                    self.avisos.append(("huye", "El Kraken se sumergió y desapareció...\n¡Pero volverá!"))
                else:
                    self.avisos.append(("huye", "El Kraken se sumergió y se alejó del tablero."))
        elif k.apariciones < KRAKEN_APARICIONES:
            k.espera -= 1
            if k.espera <= 0:
                k.aparecer()
                if k.apariciones == 1:
                    texto = ("¡EL KRAKEN HA DESPERTADO!\n\n"
                             "¡Un monstruo gigante apareció en el mar!\n"
                             "¡Derrótenlo entre los dos disparando a su zona!")
                else:
                    texto = ("¡EL KRAKEN HA VUELTO!\n\n"
                             "¡Regresó más furioso que antes!\n"
                             "¡Derrótenlo otra vez!")
                self.avisos.append(("alarma", texto))

    def _ataque_kraken(self):
        """El Kraken daña un pedazo de barco de un jugador al azar.
        Nunca destruye la última casilla de barco de nadie: así el Kraken no decide la partida"""
        candidatos = {}
        for j in (1, 2):
            t = self.tableros[j]
            libres = [(f, c) for f in range(TAMANO) for c in range(TAMANO) if t.celdas[f][c] == BARCO]
            if len(libres) > 1:
                candidatos[j] = libres
        if not candidatos:
            return
        j = random.choice(list(candidatos))
        f, c = random.choice(candidatos[j])
        anterior = deepcopy(self.tableros[j])
        resultado = self.tableros[j].recibir_disparo(f, c)
        texto = f"¡El Kraken atacó un barco de {self.nombres[j]} en {etiqueta(f, c)}!"
        if resultado == RES_HUNDIDO:
            texto += "\n¡Y lo HUNDIÓ!"
        self.avisos.append(("ataque", texto, j, f, c, resultado, set(self.kraken.casillas), anterior))

# -------------Canal por socket------------
class Canal:
    """Envia y recibe mensajes de una línea con campos separados por ';'"""

    def __init__(self, sock):
        self.sock = sock
        self.lector = sock.makefile("r", encoding="utf-8", newline="\n")
        # Varios hilos pueden enviar a la vez (interfaz y red). Evita que
        # dos mensajes se mezclen y rompan el protocolo de líneas.
        self._lock_envio = threading.Lock()

    def enviar(self, *campos):
        linea = SEP.join(str(c) for c in campos) + "\n"
        with self._lock_envio:
            self.sock.sendall(linea.encode("utf-8"))

    def recibir(self):
        """Lista de campos del siguiente mensaje, connectionError si el otro lado se fue"""
        linea = self.lector.readline(4097)
        if len(linea) > 4096 or (linea and not linea.endswith("\n")):
            raise ConnectionError("Mensaje incompleto o demasiado largo")
        if not linea:
            raise ConnectionError("El otro jugador se desconecto")
        return linea.strip().split(SEP)

    def cerrar(self): #cierra lector y socket
        import socket
        try:
            self.sock.shutdown(socket.SHUT_RDWR) 
        except OSError:
            pass
        try:
            self.lector.close()
        except (OSError, ValueError):
            pass
        try:
            self.sock.close()
        except OSError:
            pass
