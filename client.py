"""
Cliente juego Guerra Naval (Jugador 2) para el modo multijugador por LAN
El cliente se conecta al servidor, envía su flota y, en su turno, sus disparos
Todo lo que ve (tableros, resultados, turnos) viene del servidor
"""
import json
import socket
import threading
import time
from game_logic import (
    PUERTO, AGUA, TAMANO, Canal,
    parse_coordenada, a_texto_red, limpiar_nombre,
    indice_frase, FRASE_ESPERA,
)

def explicar_error_conexion(error, host, puerto):
    """Convierte un error de red en una explicación con lo que hay que revisar"""
    base = f"No se pudo conectar a {host}:{puerto}."
    codigo = getattr(error, "winerror", None) or getattr(error, "errno", None)
    if isinstance(error, socket.gaierror):
        causa = "La dirección IP no es válida. Revisa que esté bien escrita (por ejemplo 192.168.1.10)."
    elif isinstance(error, ConnectionRefusedError) or codigo in (111, 10061):
        causa = ("El equipo respondió, pero no hay ninguna partida esperando. "
                 "Primero el otro jugador debe elegir «Crear partida» y dejarla abierta.")
    elif isinstance(error, TimeoutError) or codigo in (110, 10060):
        causa = ("El equipo no respondió. Revisa tres cosas: (1) que la IP sea la que muestra el servidor, "
                 "(2) que las dos computadoras estén en la misma red (en máquinas virtuales, con adaptador "
                 "en modo puente) y (3) que el firewall del servidor permita el puerto " + str(puerto) + ".")
    elif codigo in (101, 113, 10051, 10065):
        causa = "No hay camino de red hasta esa IP. Revisa que las dos computadoras estén en la misma red."
    else:
        causa = f"Detalle técnico: {error}"
    return base + "\n\n" + causa


class ClienteJuego:
    def __init__(self, nombre, evento):
        self.nombre = limpiar_nombre(nombre, "Cliente")
        self.evento = evento
        self.nombre_rival = ""
        self.canal = None
        self.mi_turno = False
        self.terminada = False
        self.cerrado = False
        self.cod_vista = AGUA * (TAMANO * TAMANO)  #lo que se del tablero enemigo
        self.kraken_casillas = set()
        self._pendiente = None                     #resultado que espera a su estado
        self._ultimo_quien = None                  #quien hizo el ultimo disparo
        self._ultima_frase = 0.0                   #cuando envio su ultima frase

    # -------------conexion-----------------
    def conectar(self, host, puerto=PUERTO):   #se conecta con create_connection en un hilo
        """Conecta en segundo plano para no congelar la ventana"""
        threading.Thread(target=self._atender, args=(host, puerto), daemon=True).start()

    def _atender(self, host, puerto):
        try:
            sock = socket.create_connection((host, puerto), timeout=10)
        except OSError as e:
            self.evento("error_conexion", texto=explicar_error_conexion(e, host, puerto))
            return
        self.canal = Canal(sock)
        try:
            if self.cerrado:
                return
            self.canal.enviar("NOMBRE", self.nombre)
            msg = self.canal.recibir()
            if msg[0] != "NOMBRE" or len(msg) < 2:
                raise ConnectionError("Mensaje inicial inesperado.")
            sock.settimeout(None)
            self.nombre_rival = limpiar_nombre(msg[1], "Servidor")
            self.evento("conectado", rival=self.nombre_rival)

            while not self.cerrado:
                self._procesar(self.canal.recibir())
        except (ConnectionError, OSError, ValueError):
            if not self.cerrado:
                if self.nombre_rival:
                    self.evento("desconexion")
                else:
                    self.evento("error_conexion", texto=f"{host}:{puerto} no completó el saludo. Verifica que sea una sala de Guerra Naval disponible.")
        finally:
            self.canal.cerrar()

    # ------------mensajes del servidor-----------
    def _procesar(self, msg): #segun el mensaje que llega, reacciona
        tipo = msg[0]
        if tipo == "CLIMA" and len(msg) >= 3:
            self.evento("clima", activa=(msg[1] == "1"), texto=msg[2])

        elif tipo == "KRAKEN_ATAQUE" and len(msg) >= 5:
            self.evento("kraken_ataque", jugador=int(msg[1]), fila=int(msg[2]),
                        col=int(msg[3]), resultado=msg[4])

        elif tipo == "KRAKEN" and len(msg) >= 7:
            def decodificar(valor):
                salida = set()
                for par in valor.split("|"):
                    try:
                        f, c = par.split(",")
                        salida.add((int(f), int(c)))
                    except (ValueError, TypeError):
                        continue
                return salida
            self.kraken_casillas = decodificar(msg[3]) if msg[1] == "1" else set()
            self.evento("kraken", activo=(msg[1] == "1"), vida=int(msg[2]),
                        casillas=self.kraken_casillas, anterior=decodificar(msg[4]),
                        evento=msg[5], texto=msg[6])

        elif tipo == "RESULTADO" and len(msg) >= 4:     #resultado guarda el resultado
            self._pendiente = (msg[1], msg[2], msg[3])
            self._ultimo_quien = msg[2]

        elif tipo == "ESTADO" and len(msg) >= 3:   #estado actualiza los tableros
            self.cod_vista = msg[2]
            hundidos = [[tuple(pos) for pos in barco] for barco in json.loads(msg[3])] if len(msg)>3 else []
            self.evento("estado", propio=msg[1], rival=msg[2], hundidos=hundidos)
            if self._pendiente:
                resultado, quien, coord_texto = self._pendiente
                self._pendiente = None
                coord = parse_coordenada(coord_texto)
                if coord:
                    mio = (quien == "2")
                    atacante = self.nombre if mio else self.nombre_rival
                    self.evento("resultado", resultado=resultado, mio=mio,
                                atacante=atacante, fila=coord[0], col=coord[1])

        elif tipo == "TURNO" and len(msg) >= 2:   #turno dice si le toca al jugador
            self.mi_turno = (msg[1] == "2")
            self.evento("turno", mio=self.mi_turno, nombre=self.nombre_rival)

        elif tipo == "FIN" and len(msg) >= 3:   #fin anuncia el jugador 
            self.terminada = True
            self.mi_turno = False
            self.evento("fin", ganador=msg[2], gane=(self._ultimo_quien == "2"))

        elif tipo == "FRASE" and len(msg) == 3:   #frase predefinida (del rival o la propia confirmada)
            indice = indice_frase(msg[2])
            if indice is not None and msg[1] in ("1", "2"):
                mio = (msg[1] == "2")
                self.evento("frase", mio=mio, indice=indice,
                            nombre=self.nombre if mio else self.nombre_rival)

        elif tipo == "REVANCHA" and len(msg) >= 2:   #revancha reinicia
            if msg[1] == "SI":
                self.terminada = False
                self.mi_turno = False
                self.cod_vista = AGUA * (TAMANO * TAMANO)
                self.kraken_casillas = set()
                self._pendiente = None
                self._ultimo_quien = None
                self.evento("revancha")
            else:
                self.evento("sin_revancha")

        elif tipo == "ERROR":   #error avisa problemas o fallas
            if len(msg) >= 2 and msg[1] == "COORDENADA_INVALIDA":
                self.mi_turno = True
                self.evento("rechazado")
            else:
                raise ConnectionError("El servidor cerró la partida.")

    # ----------acciones del jugador-----------------
    def fijar_flota(self, tablero):
        """La interfaz entrega el tablero ya armado se envía al servidor"""
        self.canal.enviar("FLOTA", tablero.serializar_flota())

    def disparar(self, fila, col):
        """Envia un disparo. Devuelve False si no se pudo (no es su turno, repetido)"""
        if not (0 <= fila < TAMANO and 0 <= col < TAMANO):
            return False
        if not self.mi_turno or self.terminada or self.canal is None:
            return False
        if (self.cod_vista[fila * TAMANO + col] != AGUA and
                (fila, col) not in self.kraken_casillas):
            return False
        self.mi_turno = False
        try:
            self.canal.enviar("DISPARO", a_texto_red(fila, col))
        except OSError:
            return False
        return True

    def enviar_frase(self, indice):
        """Envia una frase predefinida. Devuelve False si no es válida o escribe muy seguido"""
        indice = indice_frase(indice)
        ahora = time.monotonic()
        if indice is None or self.canal is None or ahora - self._ultima_frase < FRASE_ESPERA:
            return False
        try:
            self.canal.enviar("FRASE", indice)
        except OSError:
            return False
        self._ultima_frase = ahora
        return True

    def responder_revancha(self, quiero):
        """La interfaz avisa si el jugador quiere jugar otra vez"""
        if self.terminada and self.canal:
            try:
                self.canal.enviar("REVANCHA", "SI" if quiero else "NO")
            except OSError:
                pass

    # -----------cierre------------
    def cerrar(self):
        self.cerrado = True
        if self.canal:
            if self.terminada:
                try:
                    self.canal.enviar("REVANCHA", "NO")  
                except OSError:
                    pass
            self.canal.cerrar()
