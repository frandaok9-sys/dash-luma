# Dash Luma

Un tablero web para manejar todas tus impresoras 3D desde una sola pantalla: la compu, el celular o la tablet.

- **Impresoras:** estado en vivo, avance, tiempo que falta, capa, temperaturas. Pausar, seguir y cancelar.
- **Archivos:** ver, imprimir, subir, bajar, renombrar y borrar. Copiar o mover entre impresoras del mismo modelo.
- **Bandeja:** recibe lo que manda tu laminador (Orca, PrusaSlicer, SuperSlicer o Cura). Desde ahí elegís a qué impresora mandarlo.
- **Laminar:** soltás un proyecto `.3mf` y Dash Luma lo lamina con el Orca o el PrusaSlicer de tu compu.
- **Cámaras:** foto o video de cada cámara, y la foto de cada impresora en su tarjeta.
- **Pedidos:** tablero por columnas (Nuevo, En cola, Imprimiendo, Listo, Entregado). Tiene cliente, producto, cantidad, color, fecha de entrega, precio, notas e impresora.

Es un solo programa en Python, sin nada que instalar aparte de Python. Corre en Windows, Mac y Linux.

## Empezá acá

1. Instalá [Python](https://www.python.org/downloads/). En Windows, tildá **"Add python.exe to PATH"**.
2. Bajá Dash Luma: botón verde **Code → Download ZIP**, y descomprimilo.
3. Prendé las impresoras, conectadas al mismo wifi o router que la compu.
4. Abrí `iniciar_windows.bat` (en Mac o Linux, `./iniciar_mac_linux.sh`). La primera vez busca tus impresoras en la red, te pregunta si las guarda y abre el tablero en el navegador.

Después:

- **[Conectar tus impresoras](docs/CONECTAR.md):** cuáles sirven, búsqueda automática, carga a mano y qué hacer si no aparecen.
- **[Usar el tablero](docs/USAR.md):** imprimir, archivos, bandeja, cámaras y pedidos.
- **[Conectar Orca, PrusaSlicer o Cura](#conectar-el-laminador)** para mandar los gcode directo.

> **¿Usás un asistente de IA** (Claude, ChatGPT, Cursor)? Pasale el link de este repositorio y pedile *"ayudame a instalarlo y conectar mis impresoras"*. Las instrucciones para el asistente están en [AGENTS.md](AGENTS.md).

## Qué impresoras funcionan

| Tipo en `config.json` | Impresoras | Estado |
|---|---|---|
| `moonraker` | Las que tienen Klipper con Moonraker: Creality Hi, Ender con Klipper, Voron, Sovol SV06/SV07 con Klipper, K1 rooteadas, Raspberry con MainsailOS o FluiddPI | Lectura de estado y archivos verificada con Creality Hi y Ender-3 V3 SE con Klipper |
| `creality` | Creality con el firmware de fábrica que se maneja desde Creality Print por wifi (websocket en el puerto 9999) | Lectura de estado y archivos verificada con Ender-3 V3 KE; las órdenes vienen de código ya usado con esa impresora. Las K1, K1C y K1 Max usan el mismo sistema, pero no están probadas |

Las impresoras con Marlin conectadas por USB, sin Klipper, no se pueden manejar desde acá.

## Instalar

### 1. Python

- **Windows:** bajalo de [python.org](https://www.python.org/downloads/) e instalalo. En la primera pantalla tildá **"Add python.exe to PATH"**.
- **Mac:** bajalo de [python.org](https://www.python.org/downloads/). También sirve el que trae `brew install python`.
- **Linux:** casi siempre ya viene. Si no: `sudo apt install python3`.

Hace falta Python 3.9 o más nuevo.

### 2. Dash Luma

Con git:

```
git clone https://github.com/frandaok9-sys/dash-luma.git
cd dash-luma
```

Sin git: en GitHub tocá **Code → Download ZIP** y descomprimilo donde quieras.

### 3. Tus impresoras

Lo más fácil es que Dash Luma las busque:

```
python dash_luma.py --buscar
```

Recorre la red de tu casa, muestra las impresoras que encuentra y las guarda en `config.json`. Si hay problemas, mirá [docs/CONECTAR.md](docs/CONECTAR.md).

A mano: copiá `config.example.json` con el nombre `config.json` y editalo con el Bloc de notas o cualquier editor de texto. Por cada impresora:

| Campo | Qué poner |
|---|---|
| `id` | Un nombre corto sin espacios, distinto para cada una: `ke1`, `hi`, `ender2` |
| `nombre` | Cómo querés que aparezca en el tablero |
| `tipo` | `moonraker` o `creality` (ver la tabla de arriba) |
| `direccion` | La IP de la impresora. Con Moonraker en otro puerto, agregalo: `192.168.0.51:7126` |
| `modelo` | El modelo. Solo se copian archivos entre impresoras con el mismo modelo, para no mandarle a una un gcode de otra |
| `cfs` | `true` si tiene la caja de filamentos de Creality (CFS). Al imprimir te deja elegir la ranura |
| `camara` | Opcional: el `id` de la cámara que la mira, para ver su foto en la tarjeta |

La IP sale de la pantalla de la impresora (Configuración → Red o Wifi) o del router. Conviene dejarla fija en el router, para que no cambie.

Si una impresora con Moonraker pide clave API, sumá `"clave_api": "la clave"` a esa impresora.

### 4. Abrir

- **Windows:** doble clic en `iniciar_windows.bat`.
- **Mac y Linux:** `./iniciar_mac_linux.sh`, o `python3 dash_luma.py` desde la carpeta.

Se abre solo el navegador en `http://127.0.0.1:8765`. Mientras la ventana negra esté abierta, Dash Luma anda. Para cerrarlo, cerrá esa ventana o apretá Ctrl+C.

Para que arranque solo al prender la compu en Windows: apretá Win+R, escribí `shell:startup` y poné ahí un acceso directo a `iniciar_windows.bat`.

## Usarlo desde el celular u otra compu

Así como viene, solo se abre desde la misma compu. Para abrirlo desde otros equipos de tu red:

1. Creá un usuario: `python dash_luma.py --usuario TuNombre`. Te pide la clave dos veces, de 8 caracteres o más. Se guarda solo su huella, nunca la clave.
2. Abrilo con `python dash_luma.py --red`, o `iniciar_windows.bat --red`.
3. En la ventana aparece la dirección para los otros equipos, por ejemplo `http://192.168.0.20:8765`.

Con `--red`, todo pide usuario y clave. Windows puede preguntar si deja pasar a Python por el firewall: aceptá solo para **redes privadas**.

No lo abras a internet: para entrar de afuera de tu casa usá una VPN, como Tailscale o WireGuard.

## Conectar el laminador

Dash Luma se hace pasar por un OctoPrint, que todos los laminadores conocen. Tenés dos formas.

### A. Mandar desde el laminador (Orca, PrusaSlicer, SuperSlicer, Cura)

En **Orca Slicer**:

1. Al lado de la impresora tocá el ícono de wifi (**Conexión / Physical printer**).
2. En **Host type** elegí **OctoPrint**.
3. En **Hostname, IP or URL** poné una de las direcciones que muestra la pestaña Bandeja de Dash Luma (abajo, en "Conectar el laminador"):
   - `http://127.0.0.1:8765/octoprint/bandeja/`: el archivo queda en la Bandeja y desde ahí elegís la impresora.
   - `http://127.0.0.1:8765/octoprint/ke1/`: va directo a esa impresora (cambiá `ke1` por el `id` de la tuya). Con **"Upload and print"** empieza a imprimir.
4. **API Key:** dejala vacía, o poné la `clave_api` si la configuraste.
5. Tocá **Test**: tiene que decir que conectó.

Repetilo por cada impresora de Orca. En **PrusaSlicer** y **SuperSlicer** es igual: **Physical printer → OctoPrint**. En **Cura** instalá el plugin "OctoPrint Connection" y poné la misma dirección.

Si Dash Luma corre en otra compu, cambiá `127.0.0.1` por la IP de esa compu. En ese caso abrilo con `--red` y poné una `clave_api` en `config.json`: con `--red` el laminador solo entra con esa clave.

### B. Laminar desde Dash Luma

En la pestaña **Bandeja**, soltá un proyecto `.3mf` guardado desde Orca. Dash Luma lo lamina con el Orca de tu compu y deja el gcode en la Bandeja.

- El `.3mf` ya lleva la impresora, el filamento y el proceso que elegiste en Orca. Es la forma más segura.
- Encuentra solo Orca y PrusaSlicer si están en el lugar de siempre. Si no, poné la ruta en `config.json`:
  ```json
  "laminador": { "programa": "C:\\Program Files\\OrcaSlicer\\orca-slicer.exe" }
  ```
- Para laminar un `.stl` suelto con Orca, exportá tus perfiles de Orca a `.json` y poné sus rutas:
  ```json
  "laminador": { "ajustes": { "impresora": "maquina.json", "proceso": "proceso.json", "filamento": "filamento.json" } }
  ```
  Con PrusaSlicer, usá `"ajustes": { "ini": "mi_config.ini" }` (File → Export → Export Config).
- Con otro laminador, armá vos el comando con `{entrada}` y `{salida}`:
  ```json
  "laminador": { "programa": "/ruta/al/laminador", "argumentos": ["--export-gcode", "--output", "{salida}", "{entrada}"] }
  ```

## Cámaras

Sumá cada cámara en `camaras` dentro de `config.json`, con la dirección de su video MJPEG (`video`), de su foto (`foto`) o de las dos. Sirven las de Crowsnest y mjpg-streamer (las de Klipper y la Creality Hi), las apps de cámara IP del celular y muchas cámaras wifi que dan MJPEG. Las que solo dan RTSP no se ven en el navegador.

- **Creality Hi o Klipper con Crowsnest:** `http://IP/webcam/?action=stream` y `http://IP/webcam/?action=snapshot`.
- **Celular con la app "IP Webcam" (Android):** `http://IP:8080/video` y `http://IP:8080/shot.jpg`.

Las cámaras pasan por Dash Luma, así que con `--red` también quedan detrás de la clave.

## Pedidos

El tablero se guarda en `datos/pedidos.json`, en tu compu. Las columnas se cambian con `columnas_pedidos` en `config.json`. Para mover un pedido de columna, arrastralo. Si dos pantallas cambian el tablero a la vez, la segunda recarga y te pide repetir el cambio, así no se pisa nada.

`datos/` no se sube a git: ahí quedan tus pedidos, la bandeja y los usuarios.

## Cuidados

- Antes de **Imprimir**, Dash Luma pregunta. Revisá que la cama esté libre: no tiene forma de verla.
- No deja borrar ni pisar el archivo que una impresora está imprimiendo, ni cambiar temperaturas mientras imprime.
- Con varias impresoras por wifi, copiar un archivo grande puede tardar uno o dos minutos.

## Probar sin impresoras

```
python pruebas/moonraker_falso.py 7301 7302
```

Eso abre dos impresoras de mentira en `127.0.0.1:7301` y `127.0.0.1:7302`. Ponelas en `config.json` con `"tipo": "moonraker"` y probá todo sin riesgo.

## Problemas comunes

| Pasa | Qué hacer |
|---|---|
| La tarjeta dice "Sin conexión" | Revisá la IP. Abrí `http://IP:7125/server/info` en el navegador (Moonraker) o la web de la impresora (Creality) |
| "El puerto 8765 ya está en uso" | Ya hay un Dash Luma abierto. Usá ese o cambiá `puerto` en `config.json` |
| Orca dice "Mismatched type of print host" | La dirección tiene que terminar en `/octoprint/<id>/` |
| No lamina | Mirá el mensaje en la Bandeja. Casi siempre falta la ruta del programa o los perfiles para un `.stl` |

## Licencia

MIT. Usalo, cambialo y compartilo.
