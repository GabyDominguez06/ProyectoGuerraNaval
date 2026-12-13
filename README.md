Proyecto integrador Guerra Naval

Integrantes: Danae Sánchez, Johanna Parra, Gabriela Domínguez

Descripción:
Juego de estrategia por turnos para dos personas, desarrollado en Python con Tkinter. Cada participante debe hundir los cinco barcos del rival sin revelar su propia flota. Cuando aparece el Kraken, el jugador debe decidir si continúa explorando el tablero o dedica su turno a detenerlo.

El juego permite compartir una computadora o competir desde dos equipos conectados a una red de área local (LAN).

## Inicio rápido

Se recomienda Python 3.10 o posterior con Tkinter, un entorno gráfico y una resolución mínima de 1024 × 768 píxeles. La aplicación necesita permisos de escritura para guardar los perfiles y generar los archivos temporales de audio.

1. Descargue y descomprima el proyecto 
2. Abra una terminal en la carpeta que contiene `juego.py`.
3. Compruebe que Tkinter esté disponible. El primer comando abre una ventana de prueba. Ciérrela antes de iniciar el juego con el segundo comando.

```sh
python -m tkinter
python juego.py
```

En Windows también puede utilizar `py` en lugar de `python`. El menú inicia el servidor o el cliente según la opción elegida.

**Audio opcional.** En Windows, el juego puede reproducir música y efectos mediante `winsound`. Para utilizar el mezclador de Pygame, recomendado para la música en otros sistemas, ejecute `python -m pip install pygame`.

## Modos de juego

### Dos jugadores en una computadora

Seleccione **Dos jugadores** e introduzca dos alias distintos. Active la pantalla de relevo si desea ocultar la flota al pasar la computadora al otro participante.

### Partida en red local

Ambos equipos deben utilizar la misma versión del proyecto y tener conectividad IPv4 entre sí.

1. **Servidor.** Seleccione **Crear partida** y comparta la dirección IP y el puerto que aparecen en la pantalla de espera. Mantenga abierta la sala.
2. **Cliente.** Seleccione **Unirse a partida** e introduzca la dirección de la sala. Por ejemplo, `192.168.1.10:5000`. Sustituya esos valores por los que indique el servidor.
3. **Ambos jugadores.** Distribuyan sus flotas y pulsen **Listo**. El servidor sortea el primer turno cuando las dos flotas están preparadas.

El puerto TCP predeterminado es `5000`. Si está ocupado, el juego intenta utilizar `5001`. Para conectar dos máquinas virtuales, utilice la dirección de la máquina que creó la sala. La dirección `127.0.0.1` solo permite conectar dos instancias dentro del mismo sistema.

## Reglas y controles

Cada jugador dispone de un tablero de **10 × 10** y una flota que ocupa **17 casillas**.
Barcos: 
- Portaaviones ( 5 )
- Acorazado ( 4 )
- Crucero ( 3 )
- Submarino ( 3 )
- Destructor ( 2 )

- **Preparación.** Coloque cada barco con un clic. Utilice **Rotar (H/V)** o el botón derecho para cambiar la orientación. Los barcos pueden tocarse, pero no superponerse ni salir del tablero. **Aleatorio** distribuye la flota y **Reiniciar** permite comenzar de nuevo.
- **Turnos.** La flota propia aparece a la izquierda. Cuando le corresponda, seleccione una casilla del tablero derecho. Por ejemplo, B7 corresponde a la fila B y la columna 7.
- **Resultados.** Las ondas indican agua, las brasas señalan un impacto y las cruces identifican un barco hundido. El casco rival solo se muestra completo al hundirse, incluso si hay barcos contiguos.
- **Victoria.** Gana quien hunde los cinco barcos del rival. Al finalizar aparece un trofeo animado. Para iniciar una revancha en red, ambos participantes deben aceptar.

## Eventos e interacción

- **Kraken.** Ocupa una zona móvil de 2 × 2 casillas y tiene cinco puntos de vida. Los intentos en esa zona afectan al Kraken. Cada dos turnos activos puede lanzar tinta a distancia contra una de las flotas. Su ataque nunca elimina la última casilla de un jugador.
- **Tormentas.** La lluvia, los relámpagos y los efectos de sonido modifican el ambiente sin alterar la precisión de las jugadas.
- **Comunicación.** En el modo LAN, el menú **Frases** ofrece 13 reacciones con animación y sonido. Por la red se envía el identificador de la frase elegida.
- **Música y efectos.** La música continúa durante la preparación y baja de volumen al comenzar la partida. **Música** permite desactivar el fondo y **Sonido** controla todo el audio.
- **Perfiles.** La opción **Perfil y estadísticas** permite consultar las victorias, las derrotas, el rango y las medallas asociadas a un alias.

## Arquitectura del sistema

En el modo local, una instancia gestiona ambos tableros. En el modo LAN, el anfitrión participa en la partida y su aplicación actúa como servidor. El cliente solicita una jugada mediante un socket TCP. El servidor valida el turno y la coordenada, resuelve el resultado y actualiza la vista de cada participante sin mostrar los barcos intactos del rival.

Un hilo recibe los mensajes de red y los coloca en una cola. La interfaz procesa esos eventos para mantener la ventana activa mientras espera la siguiente acción.

 Archivo y su Responsabilidad 

-juego.py  Inicia la aplicación. 
-interfaz.py  Gestiona las pantallas, los controles, los tableros y los eventos. 
-escenas.py  Dibuja el paisaje, las reacciones, los avisos del Kraken y la premiación. 
-game_logic.py  Define los tableros, las reglas, el modo local y el formato de los mensajes. 
-server.py Recibe al cliente, valida las acciones y sincroniza la partida. 
-client.py  Envía solicitudes y procesa las respuestas del servidor. 
-perfil.py  Guarda los resultados y administra los perfiles locales. 
-sonidos.py  Genera y reproduce la música y los efectos de sonido. 

## Resultados y limitaciones

El equipo comprobó el funcionamiento del modo local y la comunicación entre dos máquinas virtuales conectadas a una LAN. También se verificaron la independencia de los barcos contiguos, la coincidencia del ganador en ambos extremos y la revancha. Queda por documentar el tiempo de respuesta entre las máquinas virtuales.

- Si se pierde la conexión, la aplicación muestra un aviso. Para continuar, se debe crear una sala nueva. No se pueden reanudar partidas interrumpidas.
- El servidor conoce las dos flotas. Los mensajes viajan sin cifrado ni autenticación. Se recomienda utilizar alias y una red de confianza.
- Los perfiles se guardan en `datos/perfiles.json` y se excluyen del repositorio. La interfaz actual registra victorias y derrotas, pero no actualiza el contador acumulado de barcos hundidos.

## Autoría y créditos

**Proyecto integrador de Danae Sánchez, Jhoanna Parra y Gabriela Domínguez.**

El equipo definió los requisitos, elaboró los diagramas y revisó y probó el juego. Claude asistió en la generación de la versión inicial a partir de los requisitos y diagramas del equipo. OpenAI Codex apoyó las mejoras de la interfaz.

## Licencia

El proyecto se distribuye bajo la [licencia MIT](LICENSE). Se permite utilizar, modificar y redistribuir el software siempre que se conserven el aviso de autoría y el texto de la licencia en las copias o partes sustanciales del proyecto.
