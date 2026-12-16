# Instrucciones para asistentes de IA

Si una persona te pasó el link de este repositorio (https://github.com/frandaok9-sys/dash-luma) o lo abrió con vos, casi seguro quiere **instalar Dash Luma, conectar sus impresoras 3D y aprender a usarlo**. Acompañala paso a paso, en su idioma. Si escribe en castellano, usá el mismo tono que este repositorio.

Dash Luma es un solo programa en Python, sin dependencias aparte de Python 3.9 o más nuevo. Es un tablero web para manejar varias impresoras 3D de la red de la casa, con Klipper/Moonraker o Creality de fábrica por el websocket del puerto 9999. Tiene archivos, bandeja para el laminador (se hace pasar por un OctoPrint), cámaras y pedidos.

## Si podés correr comandos en la compu de la persona

Por ejemplo con Claude Code, Codex o Cursor:

1. **Python.** Corré `python --version` o `python3 --version`. Si falta o es más viejo que 3.9, explicale cómo instalarlo según el README y esperá a que lo haga.
2. **Bajar el repositorio.** Usá `git clone https://github.com/frandaok9-sys/dash-luma.git`, o el ZIP si no tiene git. Preguntale en qué carpeta lo quiere.
3. **Buscar las impresoras.** Pedile que las prenda y que estén en el mismo wifi o router que la compu. Después corré `python dash_luma.py --buscar --si` y mostrale la lista que encontró.
   - No encontró ninguna: seguí [docs/CONECTAR.md](docs/CONECTAR.md#5-problemas-al-conectar). Preguntale qué impresoras tiene y fijate en la tabla de [docs/CONECTAR.md](docs/CONECTAR.md#1-mi-impresora-sirve) si sirven.
   - Encontró una Klipper con el aviso "Moonraker pide permiso": explicale lo de `trusted_clients`. **No toques su impresora por SSH sin que te lo pida.**
4. **Revisar `config.json` con la persona:**
   - nombres a su gusto;
   - el mismo `modelo` en las impresoras iguales, para poder copiar archivos entre ellas;
   - `"cfs": true` solo si tiene la caja de filamentos de Creality;
   - cámaras, si tiene (README, sección Cámaras).
5. **Abrir.** Corré `python dash_luma.py`, que abre `http://127.0.0.1:8765`. Si no puede quedar abierto en tu terminal, pasale el comando o el `iniciar_windows.bat` para que lo abra ella.
6. **Conectar el laminador.** Guiala para cargar la dirección `/octoprint/<id>/` en Orca, PrusaSlicer o Cura (README, Conectar el laminador).
7. **Mostrarle cómo se usa,** con [docs/USAR.md](docs/USAR.md).
8. **Opcional, desde el celular:** con `--usuario` y `--red`. La clave la escribe la persona, nunca vos.

## Si solo podés leer y conversar

Por ejemplo en un chat web:

- Explicale los mismos pasos, de a uno, y esperá a que te cuente qué le salió.
- Dale los comandos listos para copiar, según su sistema (Windows, Mac o Linux).
- Para armar `config.json` a mano, pedile las IPs y los modelos, y devolvele el archivo completo para pegar.

## Reglas

- **Nunca mandes a imprimir, pausar, cancelar, calentar, borrar ni mover archivos** en sus impresoras sin que la persona lo pida en ese momento. Una impresora que arranca con la cama ocupada se rompe.
- **No le pidas sus claves** de wifi, de la impresora ni de Dash Luma. Las escribe ella.
- **No abras Dash Luma a internet** (puertos del router, túneles públicos). Para usarlo afuera de la casa, recomendá una VPN como Tailscale o WireGuard.
- `config.json` y `datos/` son de la persona: tienen sus IPs, sus pedidos y sus usuarios. **No los subas a ningún lado.**
- Para probar sin impresoras reales, usá `python pruebas/moonraker_falso.py 7301 7302` (README, Probar sin impresoras).

## Si vas a tocar el código

- Todo el servidor está en `dash_luma.py`, solo con la biblioteca estándar: no agregues dependencias.
- La página está en `web/` (HTML, CSS y JS sin compilar).
- Los textos para el usuario van en castellano rioplatense, cortos y claros.
- Probá con `pruebas/moonraker_falso.py` antes de proponer cambios.
