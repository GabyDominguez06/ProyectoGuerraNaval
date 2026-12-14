"""
server juego Guerra Naval
Jugador 1 para el modo multijugador por LAN
El servidor es la autoridad de la partida: valida cada disparo, lo procesa,
actualiza los tableros y envía los resultados al cliente
"""
import json
import os
import random
import socket
import threading
import time

from game_logic import (
    PUERTO, Tablero, Canal, Kraken, BARCO, RES_HUNDIDO,
    parse_coordenada, a_texto_red, limpiar_nombre, TAMANO,
    indice_frase, FRASE_ESPERA,
)

def ip_local():
    """IP de esta maquina en la red, para decirsela al otro jugador"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80)) 
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"

def ips_locales():
    """Todas las IP de este equipo en la red (sin 127.0.0.1), la más probable primero.
    Sirve para que el otro jugador pruebe con otra si la primera no conecta (por ejemplo
    en máquinas virtuales o equipos con varias tarjetas de red)"""
    ips = []
    principal = ip_local()
    if principal:
        ips.append(principal)
    candidatas = []
    try:
        candidatas += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    try:
        candidatas += [r[4][0] for r in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    for ip in candidatas:
        if ip not in ips:
            ips.append(ip)
    # se descartan la IP de "esta misma computadora" y las direcciones sin red (169.254.x.x)
    return [ip for ip in ips if not ip.startswith(("127.", "169.254.", "0."))]


class ServidorJuego:
    def __init__(self, nombre, evento):
        self.nombre = limpiar_nombre(nombre, "Servidor")
        self.evento = evento
        self.nombre_rival = ""
        self.tab_srv = None      #tablero del servidor (Jugador 1)
        self.tab_cli = None      #tablero del cliente (Jugador 2)
        self.turno = None        #1 = servidor, 2 = cliente
        self.canal = None
        self.srv = None
        self.empezo = False
        self.terminada = False
        self.cerrado = False
        self.lock = threading.RLock()
        self.resp_srv = None    
        self.resp_cli = None
        self.kraken = Kraken()
        self.rondas_kraken = 0
        self.turnos_clima = 0
        self.tormenta_activa = False
        self._ultima_frase = {1: 0.0, 2: 0.0}   #cuando envio su ultima frase cada jugador

    # ---------conexion-------
    def iniciar(self, puerto=PUERTO): #abre el socket, lo une puerto 5000 y escucha
        """Abre el puerto y espera al cliente en segundo plano
        Devuelve la IP que debe usar el cliente. Lanza OSError si el puerto no esta libre"""
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":   # en Windows SO_REUSEADDR deja abrir dos servidores en el mismo puerto
            self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.srv.bind(("0.0.0.0", puerto))
            self.srv.listen(1)
        except OSError:
            self.srv.close()
            raise
        threading.Thread(target=self._atender, daemon=True).start()
        return ip_local()

    def _atender(self): #queda en bucle recibiendo mensajes 
        """Hilo de red, espera al cliente y procesa lo que va enviando"""
        try:
            while not self.cerrado:
                conn, _ = self.srv.accept()
                self.canal = Canal(conn)
                if self.cerrado:
                    return
                try:
                    conn.settimeout(10)
                    msg = self.canal.recibir()
                    if len(msg) != 2 or msg[0] != "NOMBRE":
                        raise ConnectionError("Saludo inválido")
                    self.nombre_rival = limpiar_nombre(msg[1], "Cliente")
                    self.canal.enviar("NOMBRE", self.nombre)
                    conn.settimeout(None)
                    break
                except (OSError, ValueError):
                    self.canal.cerrar()
                    self.canal = None
            if self.cerrado:
                return
            self.srv.close()  # sala completa
            self.evento("conectado", rival=self.nombre_rival)

            while not self.cerrado:
                msg = self.canal.recibir()
                if msg[0] == "FLOTA":
                    self._recibir_flota(msg)
                elif msg[0] == "DISPARO":
                    self._disparo_del_cliente(msg)
                elif msg[0] == "REVANCHA":
                    self._revancha_del_cliente(msg)
                elif msg[0] == "FRASE":
                    self._frase_del_cliente(msg)
        except (ConnectionError, OSError, ValueError):
            if not self.cerrado:
                self.evento("desconexion")
        finally:
            if self.canal:
                self.canal.cerrar()

    # ----------preparacion------------
    def fijar_flota(self, tablero):
        """La interfaz entrega el tablero ya armado del jugador servidor"""
        with self.lock:
            if self.tab_srv is not None:
                return
            self.tab_srv = tablero
            self._intentar_empezar()

    def _recibir_flota(self, msg):
        tablero = Tablero.desde_flota(msg[1]) if len(msg) > 1 else None
        if tablero is None:
            self.canal.enviar("ERROR", "FLOTA_INVALIDA")
            self.evento("error", texto="El otro jugador envió una flota inválida.")
            return
        with self.lock:
            if self.tab_cli is not None:
                return
            self.tab_cli = tablero
            self._intentar_empezar()

    def _intentar_empezar(self):
        """Empieza cuando los dos tableros estan listos por sorteo"""
        if self.empezo or self.tab_srv is None or self.tab_cli is None:
            return
        self.empezo = True
        self.turno = random.choice([1, 2])  # asignación aleatoria de quién empieza
        self._publicar_estado()
        self._publicar_kraken("estado", "El mar está en calma.")
        self._anunciar_turno()

    # -------------jugadas----------------
    def disparar(self, fila, col):
        """Disparo del jugador servidor, devuelve False si no se pudo"""
        with self.lock:
            if not (0 <= fila < TAMANO and 0 <= col < TAMANO):
                return False
            if not self.empezo or self.terminada or self.turno != 1:
                return False
            es_kraken = self.kraken.activo and (fila, col) in self.kraken.casillas
            if es_kraken:
                if (fila, col) in self.kraken.golpeadas:
                    return False
            elif (fila, col) in self.tab_cli.disparos:
                return False
            self._aplicar(1, fila, col)
            return True

    def _disparo_del_cliente(self, msg):
        with self.lock:
            coord = parse_coordenada(msg[1]) if len(msg) > 1 else None
            es_kraken = (coord is not None and self.kraken.activo
                         and coord in self.kraken.casillas)
            if (not self.empezo or self.terminada or self.turno != 2
                    or coord is None
                    or (es_kraken and coord in self.kraken.golpeadas)
                    or (not es_kraken and coord in self.tab_srv.disparos)):
                self.canal.enviar("ERROR", "COORDENADA_INVALIDA")
                return
            self._aplicar(2, coord[0], coord[1])

    def _aplicar(self, quien, fila, col): 
        """Procesa un disparo del jugador y revisa si hay ganador"""
        objetivo = self.tab_cli if quien == 1 else self.tab_srv
        if self.kraken.activo and (fila, col) in self.kraken.casillas:
            self.kraken.golpeadas.add((fila, col))
            resultado = self.kraken.recibir_golpe()
            self._publicar_kraken("golpe" if resultado != "KRAKEN_MUERTO" else "derrotado",
                                  "¡El Kraken ha recibido un impacto!" if resultado != "KRAKEN_MUERTO"
                                  else "¡El Kraken fue derrotado!")
        else:
            resultado = objetivo.recibir_disparo(fila, col)
        atacante = self.nombre if quien == 1 else self.nombre_rival

        self.canal.enviar("RESULTADO", resultado, quien, a_texto_red(fila, col))
        self._publicar_estado()
        self.evento("resultado", resultado=resultado, mio=(quien == 1),
                    atacante=atacante, fila=fila, col=col)

        if objetivo.todos_hundidos():
            self.terminada = True
            self.canal.enviar("FIN", "GANADOR", atacante)
            self.evento("fin", ganador=atacante, gane=(quien == 1))
            return

        self._avanzar_kraken()
        self.turno = 2 if quien == 1 else 1
        self._anunciar_turno()

    @staticmethod
    def _cod_casillas(casillas):
        return "|".join(f"{f},{c}" for f, c in sorted(casillas or []))

    def _publicar_kraken(self, evento, texto):
        k = self.kraken
        casillas = self._cod_casillas(k.casillas if k.activo else [])
        anterior = self._cod_casillas(k.anterior or [])
        texto_red = str(texto).replace(";", ",").replace("\n", " ")
        self._enviar_seguro("KRAKEN", int(k.activo), k.vida, casillas, anterior, evento, texto_red)
        self.evento("kraken", activo=k.activo, vida=k.vida,
                    casillas=set(k.casillas), anterior=set(k.anterior or []),
                    evento=evento, texto=texto)

    def _avanzar_kraken(self):
        """El servidor decide todos los eventos Kraken y los replica a ambos jugadores."""
        k = self.kraken
        self.rondas_kraken += 1
        self.turnos_clima += 1
        if self.tormenta_activa and self.turnos_clima >= 2:
            self.tormenta_activa = False
            self.turnos_clima = 0
            self._enviar_seguro("CLIMA", 0, "La tormenta se alejó.")
            self.evento("clima", activa=False, texto="La tormenta se alejó.")
        elif not self.tormenta_activa and self.turnos_clima >= 6 and random.random() < 0.22:
            self.tormenta_activa = True
            self.turnos_clima = 0
            self._enviar_seguro("CLIMA", 1, "¡TORMENTA EN EL OCÉANO!")
            self.evento("clima", activa=True, texto="¡TORMENTA EN EL OCÉANO!")
        cambio = False
        evento, texto = "estado", "El Kraken acecha bajo el agua."
        if k.activo:
            k.turnos += 1
            k.en_tablero += 1
            if k.turnos >= 2:
                k.turnos = 0
                # El ataque elige al azar entre flotas vulnerables y nunca las elimina.
                candidatos = {}
                for jugador, tablero in ((1, self.tab_srv), (2, self.tab_cli)):
                    libres = [(f, c) for f in range(TAMANO) for c in range(TAMANO)
                              if tablero.celdas[f][c] == BARCO]
                    if len(libres) > 1:
                        candidatos[jugador] = (tablero, libres)
                if candidatos:
                    jugador = random.choice(list(candidatos))
                    tablero, libres = candidatos[jugador]
                    f, c = random.choice(libres)
                    resultado = tablero.recibir_disparo(f, c)
                    self.evento("kraken_ataque", jugador=jugador, fila=f, col=c,
                                resultado=resultado)
                    self._enviar_seguro("KRAKEN_ATAQUE", jugador, f, c, resultado)
                    self._publicar_estado()
                    capitan = self.nombre if jugador == 1 else self.nombre_rival
                    evento, texto, cambio = "ataque", f"El Kraken atacó la flota del capitán {capitan}.", True
            k.mover()
            cambio = True
            if k.en_tablero >= 10:
                k.irse()
                evento, texto = "huida", "El Kraken se sumergió y huyó. Podría regresar."
        elif k.apariciones < 2:
            k.espera -= 1
            if k.espera <= 0:
                k.aparecer()
                evento = "aparicion"
                texto = "¡EL KRAKEN HA DESPERTADO! ¡Disparen a su zona para derrotarlo!"
                cambio = True
        if cambio:
            self._publicar_kraken(evento, texto)

    def _publicar_estado(self):
        """Envia al cliente su vista y avisa a la interfaz del servidor"""
        self.canal.enviar("ESTADO", self.tab_cli.codificar(False), self.tab_srv.codificar(True),
                          json.dumps(self.tab_srv.hundidos()))
        self.evento("estado", propio=self.tab_srv.codificar(False), rival=self.tab_cli.codificar(True),
                    hundidos=self.tab_cli.hundidos())

    def _anunciar_turno(self):
        self.canal.enviar("TURNO", self.turno)
        self.evento("turno", mio=(self.turno == 1), nombre=self.nombre_rival)

    # ----------frases y emojis-----------------
    def enviar_frase(self, indice):
        """Frase del jugador servidor. Devuelve False si no es válida o escribe muy seguido"""
        with self.lock:
            return self._publicar_frase(1, indice_frase(indice))

    def _frase_del_cliente(self, msg):
        with self.lock:
            self._publicar_frase(2, indice_frase(msg[1]) if len(msg) == 2 else None)   # formato exacto: FRASE;numero

    def _publicar_frase(self, quien, indice):
        """El servidor revisa la frase (número válido, partida en curso, no más de una cada
        FRASE_ESPERA segundos) y recién entonces la reenvía. quien: 1 = servidor, 2 = cliente"""
        ahora = time.monotonic()
        # se acepta un poco menos de FRASE_ESPERA para no perder frases por el retraso de la red
        if (indice is None or not self.empezo or self.canal is None
                or ahora - self._ultima_frase[quien] < FRASE_ESPERA * 0.8):
            return False
        self._ultima_frase[quien] = ahora
        self._enviar_seguro("FRASE", quien, indice)
        self.evento("frase", mio=(quien == 1), indice=indice,
                    nombre=self.nombre if quien == 1 else self.nombre_rival)
        return True

    # ----------revancha-----------------
    def responder_revancha(self, quiero):
        """La interfaz avisa si el jugador servidor quiere jugar otra ve"""
        with self.lock:
            self.resp_srv = quiero
            self._resolver_revancha()

    def _revancha_del_cliente(self, msg):
        with self.lock:
            if not self.terminada:
                return
            self.resp_cli = len(msg) > 1 and msg[1] == "SI"
            self._resolver_revancha()

    def _resolver_revancha(self):
        """Decide apenas se conocen las respuestas: si alguien dijo que no, termina,
        si los dos dijeron que si, se reinicia todo para una nueva partida"""
        if not self.terminada:
            return
        if self.resp_srv is False or self.resp_cli is False:
            self._enviar_seguro("REVANCHA", "NO")
            self.resp_srv = self.resp_cli = None
            self.evento("sin_revancha")
        elif self.resp_srv and self.resp_cli:
            self.tab_srv = self.tab_cli = self.turno = None
            self.empezo = self.terminada = False
            self.kraken = Kraken()
            self.rondas_kraken = 0
            self.turnos_clima = 0
            self.tormenta_activa = False
            self.resp_srv = self.resp_cli = None
            self._enviar_seguro("REVANCHA", "SI")
            self.evento("revancha")

    def _enviar_seguro(self, *campos):
        try:
            self.canal.enviar(*campos)
        except OSError:
            pass

    # ---------------cierre-------
    #usa un hilo para que la ventana no se congele mientras espera mensajes y un lock para que no haya choques entre hilos.
    def cerrar(self):
        self.cerrado = True
        if self.canal:
            if self.terminada:
                self._enviar_seguro("REVANCHA", "NO")      
            else:
                self._enviar_seguro("ERROR", "DESCONECTADO")
            self.canal.cerrar()
        if self.srv:
            try:
                self.srv.shutdown(socket.SHUT_RDWR)  
            except OSError:
                pass
            try:
                self.srv.close()
            except OSError:
                pass
