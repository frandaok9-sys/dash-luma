# Conectar tus impresoras a Dash Luma

Dash Luma habla con las impresoras por la red de tu casa. No usa la nube ni cables. Cada impresora tiene que estar prendida y conectada al **mismo router** que la compu donde corre Dash Luma, por wifi o por cable.

## 1. ¿Mi impresora sirve?

| Si tu impresora… | Tipo | ¿Sirve? |
|---|---|---|
| Se maneja desde **Mainsail** o **Fluidd** en el navegador (Klipper) | `moonraker` | Sí |
| Es una **Creality Hi** | `moonraker` | Sí, con la caja de filamentos (CFS) |
| Es una Creality **K1, K1C o K1 Max rooteada** (con Fluidd o Mainsail) | `moonraker` | Sí |
| Es una Creality **Ender-3 V3 KE** o **K1** de fábrica, de las que se manejan por wifi desde **Creality Print** | `creality` | Sí (la KE probada; la K1 de fábrica sin probar) |
| Es una **Sovol, Elegoo Neptune 4, Voron, Qidi** u otra con Klipper | `moonraker` | Sí |
| Tiene Marlin y solo se conecta por **USB** o tarjeta SD (Ender 3 común, Prusa MK3 sin Pi) | — | No directo. Sí si le ponés Klipper en una Raspberry o en una compu vieja |
| Es **Bambu Lab** o **Prusa** con Prusa Connect | — | Todavía no |

## 2. Forma rápida: que Dash Luma las busque

Con las impresoras prendidas, abrí una terminal en la carpeta de Dash Luma:

```
python dash_luma.py --buscar
```

En Mac o Linux, usá `python3`. La primera vez alcanza con abrir `iniciar_windows.bat`: si no hay `config.json`, busca solo.

En unos 20 segundos recorre tu red y muestra lo que encontró:

```
Encontré 3:
  192.168.0.50:7125      moonraker  Creality Hi-43B7, con caja de filamentos
  192.168.0.52           creality   Ender3V3KE-4ECA  F005
  192.168.0.60:7125      moonraker  voron
¿Sumo las 3 nuevas a config.json? [S/n]
```

Apretá Enter y quedan guardadas en `config.json`. Después podés:

- **Cambiarles el nombre:** el campo `nombre` es el que aparece en el tablero.
- **Poner el mismo `modelo` a las impresoras iguales.** Dash Luma solo copia archivos entre impresoras del mismo modelo, para no mandarle a una Ender un gcode de la Hi. La búsqueda llena el modelo cuando la impresora lo informa; si queda vacío, completalo vos.

Para repetir la búsqueda, por ejemplo cuando sumes una impresora, volvé a correr `--buscar`: solo agrega las nuevas.

Si tu compu está en una red y las impresoras en otra, decile cuál revisar:

```
python dash_luma.py --buscar 192.168.1
```

## 3. Forma manual

Si la búsqueda no la encuentra, o preferís hacerlo a mano:

1. **Buscá la IP de la impresora.**
   - Klipper: en Mainsail o Fluidd, o en la pantalla, en Configuración → Red.
   - Creality: en la pantalla, en Configuración → Red o Wifi.
   - También está en la lista de equipos conectados del router.
2. **Probá que contesta** desde el navegador de la compu:
   - Klipper: `http://IP:7125/server/info` tiene que mostrar un texto que empieza con `{"result"`.
   - Creality de fábrica: `http://IP` tiene que abrir su página.
3. **Agregala en `config.json`**, dentro de `"impresoras"`:

```json
{ "id": "ke1", "nombre": "KE del medio", "tipo": "creality", "direccion": "192.168.0.52", "modelo": "Ender-3 V3 KE" }
```

Fijate en la coma entre una impresora y la siguiente. Si Dash Luma dice que `config.json` tiene un error, pegalo en https://jsonlint.com para ver en qué línea está.

## 4. Que la IP no cambie

El router puede darle otra IP a la impresora al reiniciarse, y Dash Luma la pierde. Para evitarlo, entrá al router y buscá **"DHCP estático"**, **"Reserva de IP"** o **"Address Reservation"**. Reservale a cada impresora la IP que tiene ahora.

## 5. Problemas al conectar

| Lo que ves | Qué hacer |
|---|---|
| La búsqueda no encuentra nada | Revisá que la compu y la impresora estén en el mismo wifi. Las redes "de invitados" aíslan los equipos, así que no sirven. Probá `--buscar` con la red de la impresora |
| "Moonraker pide permiso" | En `moonraker.conf`, sección `[authorization]`, sumá tu red a `trusted_clients` (por ejemplo `192.168.0.0/24`) y reiniciá Moonraker. O creá una clave API en Mainsail o Fluidd y ponela como `"clave_api"` de esa impresora |
| La tarjeta dice "Sin conexión" | La impresora está apagada, cambió de IP o se cayó el wifi. Abrí `http://IP:7125/server/info` (Klipper) o `http://IP` (Creality) para ver si responde |
| Klipper en una compu con varias impresoras | Cada impresora usa su propio puerto (7125, 7126…). La búsqueda los revisa; a mano poné `"direccion": "IP:7126"` |
| Una Creality de fábrica no aparece | Tiene que estar en modo LAN, con wifi activo. Si Creality Print la ve por wifi, Dash Luma también |

## 6. Cámaras

Mirá la sección **Cámaras** del [README](../README.md#cámaras).
