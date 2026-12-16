# Usar Dash Luma

Abrí Dash Luma con `iniciar_windows.bat` o `python dash_luma.py`. Se abre el navegador en `http://127.0.0.1:8765`. Arriba hay cuatro pestañas.

## Impresoras

Cada impresora es una tarjeta con:

- **Estado:** Lista, Imprimiendo, En pausa, Terminó, Error o Sin conexión.
- **Mientras imprime:** archivo, barra de avance, tiempo que lleva, tiempo que falta y capa.
- **Pico y Cama:** temperatura actual y la pedida. Si no está imprimiendo, tocá el número para calentar o apagar (0 apaga). Mientras imprime no se puede, para no arruinar la pieza.
- **Pausar / Seguir / Cancelar:** siempre te pregunta antes. Cancelar no tiene vuelta atrás.
- **Foto de la cámara,** si le asignaste una.

### Archivos de una impresora

Tocá **Archivos** en la tarjeta. Por cada gcode:

| Botón | Hace |
|---|---|
| **Imprimir** | Pregunta y arranca. Con caja de filamentos (CFS) te deja elegir la ranura A, B, C o D. **Antes, fijate que la cama esté vacía** |
| **Bajar** | Lo guarda en tu compu |
| **Renombrar** | Le cambia el nombre |
| **Copiar o mover** | Lo pasa a otra impresora del mismo `modelo`. Mover lo borra de la original, recién después de comprobar que llegó entero |
| **Borrar** | Pregunta y lo borra. No deja borrar el que se está imprimiendo |

Arriba de la lista hay un buscador por nombre.

### Subir un archivo

Tocá **Subir** en la tarjeta o arrastrá el gcode sobre ella. Queda en la impresora sin imprimirse; después lo mandás desde **Archivos**.

## Bandeja

Es la "entrada" de Dash Luma: lo que llega del laminador o lo que soltás acá.

- **Soltar un gcode:** queda guardado. Elegís la impresora, tildás **imprimir** si querés que arranque y tocás **Enviar**.
- **Soltar un `.3mf` o `.stl`:** Dash Luma lo lamina con el Orca o el PrusaSlicer de tu compu y deja el gcode en la bandeja. Con Orca, lo más seguro es un `.3mf` guardado con la impresora, el filamento y el proceso ya elegidos.
- **Mandar desde Orca, PrusaSlicer o Cura:** abajo, en **Conectar el laminador**, están las direcciones para copiar. Las direcciones de cada impresora mandan directo a esa impresora; la de la bandeja deja el archivo acá. El paso a paso está en el [README](../README.md#conectar-el-laminador).

## Cámaras

Muestra todas las cámaras de `config.json`. Las fotos se refrescan cada 3 segundos. **En vivo** cambia a video y **Ver foto** vuelve a la foto.

## Pedidos

Un tablero para seguir los trabajos de tus clientes.

- **Nuevo pedido:** producto, cantidad, cliente, contacto, color, fecha de entrega, precio, columna, impresora y notas. Todo es opcional.
- **Mover de columna:** arrastrá la tarjeta. Las columnas de fábrica son Nuevo, En cola, Imprimiendo, Listo y Entregado; se cambian con `columnas_pedidos` en `config.json`.
- **Editar o borrar:** tocá la tarjeta.
- **Fecha de entrega:** se pone naranja cuando faltan menos de 2 días y roja cuando ya pasó.
- **Buscar:** por cliente, producto, color o nota.

Los pedidos se guardan solo en tu compu, en `datos/pedidos.json`, y nunca se suben a internet. Hacé copia de esa carpeta de vez en cuando.

## Desde el celular

Mirá [Usarlo desde el celular u otra compu](../README.md#usarlo-desde-el-celular-u-otra-compu) en el README. Corrés `--usuario` una vez, abrís con `--red` y entrás con usuario y clave.

## Atajos de la terminal

| Comando | Hace |
|---|---|
| `python dash_luma.py` | Abre Dash Luma solo para esta compu |
| `python dash_luma.py --buscar` | Busca impresoras en la red y las suma a `config.json` |
| `python dash_luma.py --usuario NOMBRE` | Crea un usuario, o le cambia la clave |
| `python dash_luma.py --red` | Abre Dash Luma para toda la red de la casa, con clave |
| `python dash_luma.py --sin-abrir` | No abre el navegador solo |
