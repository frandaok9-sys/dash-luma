#!/usr/bin/env python3
"""Dash Luma: un tablero para manejar varias impresoras 3D desde el navegador.

Habla con:
  - Impresoras con Klipper + Moonraker (Creality Hi, Ender con Klipper, Voron, K1 rooteadas, etc.).
  - Impresoras Creality con su firmware de fábrica que exponen el websocket del puerto 9999
    (probado con la Ender-3 V3 KE; las K1 usan el mismo sistema, pero no están probadas).

Hace: estado en vivo, imprimir, pausar, seguir, cancelar, temperaturas, subir, bajar, borrar,
renombrar, copiar y mover archivos entre impresoras del mismo modelo, una bandeja de entrada para
los archivos que manda el laminador (Orca, PrusaSlicer, SuperSlicer, Cura con el plugin de OctoPrint),
laminar un proyecto .3mf con Orca o PrusaSlicer, ver cámaras y llevar un tablero de pedidos.

Solo usa la biblioteca estándar de Python 3.9 o más nueva. Uso:
    python dash_luma.py                  solo esta compu, sin clave (http://127.0.0.1:8765)
    python dash_luma.py --red            toda la red de la casa, con usuario y clave
    python dash_luma.py --usuario NOMBRE crea un usuario (o le cambia la clave) para --red
    python dash_luma.py --sin-abrir      no abre el navegador al arrancar
    python dash_luma.py --buscar [RED]   busca impresoras en la red y las suma a config.json
La configuración está en config.json (copiá config.example.json). Los datos propios (pedidos,
bandeja, usuarios) van en la carpeta datos/, que no se sube a git.
"""
import base64
import getpass
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from email.parser import BytesParser
from email.policy import HTTP as POLITICA_HTTP

VERSION = "1.0.0"
AQUI = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(AQUI, "web")
DATOS = os.environ.get("DASH_LUMA_DATOS") or os.path.join(AQUI, "datos")
CONFIG = os.environ.get("DASH_LUMA_CONFIG") or os.path.join(AQUI, "config.json")
BANDEJA = os.path.join(DATOS, "bandeja")
PEDIDOS = os.path.join(DATOS, "pedidos.json")
USUARIOS = os.path.join(DATOS, "usuarios.json")
SECRETO = os.path.join(DATOS, "secreto.bin")

TOPE_ARCHIVO = 512 * 1024 * 1024     # 512 MB por archivo
TOPE_PEDIDOS = 8 * 1024 * 1024
TIEMPO_TRANSFER = 300                # una impresora por wifi puede tardar
CADA = 3                             # segundos entre lecturas de cada impresora
EXTENSIONES = (".gcode", ".gco", ".g", ".bgcode")
NOMBRE_MALO = re.compile(r'[\\/:*?"<>|;\x00-\x1f]')
COOKIE = "dash_luma"
SESION_SEG = 400 * 86400
ITERACIONES = 400_000


class Falla(Exception):
    """Un error para mostrar tal cual en el tablero, con su código HTTP."""
    def __init__(self, texto, codigo=409):
        super().__init__(texto)
        self.codigo = codigo


# ======================================================================================
# Configuración
# ======================================================================================

def leer_config():
    if not os.path.exists(CONFIG):
        print(f"No encuentro {CONFIG}.\nBuscá tus impresoras con: python dash_luma.py --buscar\n"
              "o copiá config.example.json como config.json y poné tus impresoras a mano.")
        sys.exit(1)
    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    impresoras, vistos = [], set()
    for p in cfg.get("impresoras", []):
        pid = str(p.get("id", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", pid) or pid in vistos or pid == "bandeja":
            raise SystemExit(f"config.json: cada impresora necesita un id distinto (letras, números, - o _): {pid!r}")
        vistos.add(pid)
        tipo = p.get("tipo", "moonraker")
        if tipo not in ("moonraker", "creality"):
            raise SystemExit(f"config.json: la impresora {pid} tiene tipo {tipo!r}; usá \"moonraker\" o \"creality\"")
        dire = str(p.get("direccion", "")).strip().rstrip("/")
        if not dire:
            raise SystemExit(f"config.json: a la impresora {pid} le falta \"direccion\"")
        if tipo == "moonraker":
            if not dire.startswith(("http://", "https://")):
                dire = "http://" + dire
            if not re.search(r":\d+$", urllib.parse.urlsplit(dire).netloc):
                dire += ":7125"
        else:
            dire = re.sub(r"^https?://", "", dire).split(":")[0]
        impresoras.append({
            "id": pid, "nombre": p.get("nombre") or pid, "tipo": tipo, "direccion": dire,
            "modelo": str(p.get("modelo") or "").strip(), "clave_api": p.get("clave_api") or "",
            "cfs": bool(p.get("cfs")), "carpeta": p.get("carpeta") or "/usr/data/printer_data/gcodes",
            "camara": p.get("camara") or "",
        })
    camaras = []
    for c in cfg.get("camaras", []):
        cid = str(c.get("id", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", cid):
            raise SystemExit(f"config.json: cada cámara necesita un id (letras, números, - o _): {cid!r}")
        camaras.append({"id": cid, "nombre": c.get("nombre") or cid, "video": c.get("video") or "",
                        "foto": c.get("foto") or "", "impresora": c.get("impresora") or ""})
    return {
        "puerto": int(cfg.get("puerto", 8765)),
        "impresoras": impresoras,
        "camaras": camaras,
        "laminador": cfg.get("laminador") or {},
        "clave_api": str(cfg.get("clave_api") or ""),
        "columnas_pedidos": cfg.get("columnas_pedidos") or ["Nuevo", "En cola", "Imprimiendo", "Listo", "Entregado"],
    }


CFG = None
POR_ID = {}


def impresora(pid):
    p = POR_ID.get(pid)
    if not p:
        raise Falla("no hay una impresora con ese id", 404)
    return p


def nombre_archivo_valido(texto, extensiones=EXTENSIONES):
    n = (texto or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not n or len(n) > 160 or NOMBRE_MALO.search(n) or n.startswith("."):
        raise Falla("nombre de archivo inválido", 400)
    if extensiones and not n.lower().endswith(extensiones):
        raise Falla("ese tipo de archivo no se puede mandar a una impresora", 400)
    return n


def ruta_valida(texto):
    """Ruta dentro de la carpeta gcodes de Moonraker (puede tener subcarpetas)."""
    r = (texto or "").strip()
    if not r or len(r) > 300 or r.startswith("/") or "\\" in r or "\0" in r or ".." in r.split("/"):
        raise Falla("archivo inválido", 400)
    return r


# ======================================================================================
# Moonraker
# ======================================================================================

def moonraker(p, camino, metodo="GET", datos=None, tipo=None, timeout=10, crudo=False):
    req = urllib.request.Request(p["direccion"] + camino, data=datos, method=metodo)
    if tipo:
        req.add_header("Content-Type", tipo)
    if p["clave_api"]:
        req.add_header("X-Api-Key", p["clave_api"])
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            cuerpo = r.read(TOPE_ARCHIVO + 1)
    except urllib.error.HTTPError as e:
        try:
            texto = str(json.load(e)["error"]["message"])[:200]
        except Exception:
            texto = f"la impresora contestó {e.code}"
        raise Falla(texto, 502)
    except Exception:
        raise Falla(f"{p['nombre']} no contesta", 502)
    if crudo:
        return cuerpo
    return json.loads(cuerpo or b"{}").get("result")


def gcode_moonraker(p, script, timeout=30):
    moonraker(p, "/printer/gcode/script", "POST",
              urllib.parse.urlencode({"script": script}).encode(), "application/x-www-form-urlencoded", timeout)


_estimados = {}


def estado_moonraker(p):
    q = ("/printer/objects/query?webhooks&print_stats&virtual_sdcard&display_status"
         "&extruder=temperature,target&heater_bed=temperature,target")
    s = moonraker(p, q, timeout=5)["status"]
    ps, wh = s.get("print_stats", {}), s.get("webhooks", {})
    archivo = ps.get("filename") or ""
    st = ps.get("state") or ""
    if wh.get("state") != "ready":
        estado, mensaje = "error", wh.get("state_message") or wh.get("state") or ""
    else:
        estado = {"printing": "imprimiendo", "paused": "pausada", "complete": "terminada",
                  "cancelled": "cancelada", "error": "error"}.get(st, "lista")
        mensaje = ps.get("message") or ""
    progreso = (s.get("display_status") or {}).get("progress") or (s.get("virtual_sdcard") or {}).get("progress") or 0
    va = ps.get("print_duration") or 0
    falta = None
    if estado in ("imprimiendo", "pausada") and archivo:
        clave = (p["id"], archivo)
        if clave not in _estimados:
            try:
                meta = moonraker(p, "/server/files/metadata?filename=" + urllib.parse.quote(archivo), timeout=5)
                _estimados[clave] = meta.get("estimated_time") or 0
            except Falla:
                _estimados[clave] = 0
        est = _estimados[clave]
        if est and est > va:
            falta = est - va
        elif progreso > 0.02:
            falta = va / progreso - va
    info = ps.get("info") or {}
    ex, cama = s.get("extruder") or {}, s.get("heater_bed") or {}
    return {"estado": estado, "mensaje": mensaje, "archivo": archivo, "progreso": round(progreso * 100, 1),
            "transcurrido": round(va), "falta": None if falta is None else round(falta),
            "capa": info.get("current_layer"), "capas": info.get("total_layer"),
            "pico": ex.get("temperature"), "pico_obj": ex.get("target"),
            "cama": cama.get("temperature"), "cama_obj": cama.get("target")}


def lista_moonraker(p):
    r = moonraker(p, "/server/files/list?root=gcodes")
    return [{"ruta": f["path"], "nombre": f["path"].rsplit("/", 1)[-1], "tamano": f.get("size", 0),
             "fecha": f.get("modified", 0)} for f in r or []]


# ======================================================================================
# Creality con firmware de fábrica (websocket 9999, /upload/, /downloads/gcode/)
# ======================================================================================

def creality_ws(ip, mensajes, esperar="retGcodeFileInfo", segundos=6):
    """Habla con el websocket de la impresora (puerto 9999), como su web. Manda los mensajes y junta lo
    que contesta hasta que llega la clave esperar (o pasan los segundos). Devuelve todo junto en un dict."""
    try:
        s = socket.create_connection((ip, 9999), timeout=5)
    except OSError:
        raise Falla("la impresora no contesta", 502)
    s.settimeout(2)
    junto, buf = {}, b""
    try:
        clave = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET / HTTP/1.1\r\nHost: {ip}:9999\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {clave}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        while b"\r\n\r\n" not in buf:
            d = s.recv(4096)
            if not d:
                raise Falla("la impresora cortó la conexión", 502)
            buf += d
        if b" 101 " not in buf.split(b"\r\n", 1)[0]:
            raise Falla("la impresora no aceptó la conexión", 502)
        buf = buf.split(b"\r\n\r\n", 1)[1]
        for m in mensajes:
            carga = json.dumps(m).encode()
            mascara = os.urandom(4)
            if len(carga) < 126:
                cab = bytes([0x81, 0x80 | len(carga)])
            else:
                cab = bytes([0x81, 0xFE]) + struct.pack(">H", len(carga))
            s.sendall(cab + mascara + bytes(b ^ mascara[i % 4] for i, b in enumerate(carga)))

        def leer(n):
            nonlocal buf
            while len(buf) < n:
                d = s.recv(65536)
                if not d:
                    raise ConnectionError
                buf += d
            r, buf = buf[:n], buf[n:]
            return r
        fin, partes = time.time() + segundos, b""
        while time.time() < fin:
            try:
                b0, b1 = leer(2)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", leer(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", leer(8))[0]
                carga = leer(n)
            except (socket.timeout, ConnectionError, OSError):
                if not esperar:
                    break
                continue
            if b0 & 0x0F == 0x8:
                break
            if b0 & 0x0F not in (0x0, 0x1):
                continue
            partes += carga
            if b0 & 0x80:
                try:
                    d = json.loads(partes)
                    if isinstance(d, dict):
                        junto.update(d)
                except ValueError:
                    pass
                partes = b""
                if esperar and esperar in junto:
                    break
    finally:
        s.close()
    return junto


def _num(v, defecto=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return defecto


def estado_creality(p):
    d = creality_ws(p["direccion"], [], esperar="nozzleTemp", segundos=5)
    if "nozzleTemp" not in d:
        raise Falla("la impresora no mandó su estado", 502)
    st = int(_num(d.get("state"), 0))
    estado = {1: "imprimiendo", 5: "pausada"}.get(st, "lista")
    err = d.get("err") or {}
    mensaje = ""
    if isinstance(err, dict) and err.get("errcode"):
        mensaje = f"error {err.get('errcode')} (código {err.get('key')})"
    archivo = str(d.get("printFileName") or "").rsplit("/", 1)[-1] if st in (1, 5) else ""
    falta = _num(d.get("printLeftTime"))
    return {"estado": estado, "mensaje": mensaje, "archivo": archivo,
            "progreso": _num(d.get("printProgress"), 0), "transcurrido": _num(d.get("printJobTime"), 0),
            "falta": falta if st in (1, 5) else None,
            "capa": _num(d.get("layer")), "capas": _num(d.get("TotalLayer")),
            "pico": _num(d.get("nozzleTemp")), "pico_obj": _num(d.get("targetNozzleTemp")),
            "cama": _num(d.get("bedTemp0")), "cama_obj": _num(d.get("targetBedTemp0"))}


def lista_creality_cruda(p):
    """({nombre: (carpeta, tamaño)}, todo lo que mandó la impresora de paso)."""
    junto = creality_ws(p["direccion"], [{"method": "get", "params": {"reqGcodeFile": 1}}])
    if "retGcodeFileInfo" not in junto:
        raise Falla("la impresora no mandó su lista de archivos", 502)
    archivos = {}
    for e in str(junto["retGcodeFileInfo"].get("fileInfo", "")).split(";"):
        e = e.split(":")
        if len(e) >= 7:
            try:
                archivos[":".join(e[1:len(e) - 5])] = (e[0], int(e[-5]))
            except ValueError:
                pass
    return archivos, junto


def lista_creality(p):
    archivos, _ = lista_creality_cruda(p)
    carpeta = p["carpeta"].rstrip("/")
    return [{"ruta": n, "nombre": n, "tamano": t, "fecha": 0}
            for n, (c, t) in archivos.items() if c.rstrip("/") == carpeta]


def multipart(campos, nombre, datos):
    """Un formulario con el archivo. Las Creality dejan pegada al final la marca de cierre de los archivos
    chicos (igual que cuando se sube desde su web); sin la marca, un archivo grande hizo reiniciar su web."""
    borde = "----dashluma" + secrets.token_hex(12)
    partes = [f'--{borde}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
              for k, v in campos.items()]
    seguro = nombre.replace('"', "_").replace("\r", "").replace("\n", "")
    partes.append(f'--{borde}\r\nContent-Disposition: form-data; name="file"; filename="{seguro}"\r\n'
                  f'Content-Type: application/octet-stream\r\n\r\n'.encode("utf-8"))
    partes += [datos, f"\r\n--{borde}--\r\n".encode()]
    return b"".join(partes), "multipart/form-data; boundary=" + borde, len(borde) + 8


COLA_FORMULARIO = re.compile(rb"\r?\n--[!-~]{1,72}--\r?\n?\Z")


def sin_cola_formulario(datos):
    """Saca las marcas de cierre de formulario que una Creality dejó pegadas al final del archivo."""
    for _ in range(5):
        cola = datos[-200:]
        m = COLA_FORMULARIO.search(cola)
        if not m:
            break
        datos = datos[:len(datos) - len(cola) + m.start()]
    return datos


# ======================================================================================
# Operaciones comunes a los dos tipos
# ======================================================================================

ESTADOS = {}
_cerrojos = {}


def cerrojo(pid):
    return _cerrojos.setdefault(pid, threading.Lock())


def leer_estado(p):
    try:
        e = estado_moonraker(p) if p["tipo"] == "moonraker" else estado_creality(p)
        e["conectada"] = True
    except Falla as f:
        e = {"conectada": False, "estado": "desconectada", "mensaje": str(f)}
    except Exception as f:
        e = {"conectada": False, "estado": "desconectada", "mensaje": f"error leyendo: {f}"}
    e["ts"] = time.time()
    ESTADOS[p["id"]] = e
    return e


def vigilar(p):
    while True:
        inicio = time.time()
        leer_estado(p)
        time.sleep(max(0.5, CADA - (time.time() - inicio)) if ESTADOS[p["id"]]["conectada"] else 10)


def ocupada(p):
    e = leer_estado(p)
    if not e["conectada"]:
        raise Falla(f"{p['nombre']} no contesta", 502)
    return e["estado"] in ("imprimiendo", "pausada"), e


def listar(p):
    return lista_moonraker(p) if p["tipo"] == "moonraker" else lista_creality(p)


def tamanos(p):
    return {f["ruta"]: f["tamano"] for f in listar(p)}


def bajar(p, ruta, esperado=None):
    """Los bytes del archivo. Con esperado (el tamaño que muestra la lista), falla si llegó incompleto."""
    if p["tipo"] == "moonraker":
        datos = moonraker(p, "/server/files/gcodes/" + urllib.parse.quote(ruta), timeout=TIEMPO_TRANSFER, crudo=True)
    else:
        try:
            with urllib.request.urlopen(f"http://{p['direccion']}/downloads/gcode/" + urllib.parse.quote(ruta),
                                        timeout=TIEMPO_TRANSFER) as r:
                datos = r.read(TOPE_ARCHIVO + 1)
        except Exception:
            raise Falla(f"no se pudo bajar el archivo de {p['nombre']}", 502)
    if len(datos) > TOPE_ARCHIVO:
        raise Falla("el archivo es demasiado grande", 413)
    if esperado is not None and len(datos) != esperado:
        raise Falla(f"el archivo llegó incompleto de {p['nombre']} ({len(datos)} de {esperado} bytes): no se tocó nada", 502)
    return sin_cola_formulario(datos) if p["tipo"] == "creality" else datos


def subir(p, nombre, datos):
    """Sube y revisa que llegó entero. Devuelve el texto para mostrar."""
    if p["tipo"] == "moonraker":
        cuerpo, ct, _ = multipart({"root": "gcodes"}, nombre, datos)
        moonraker(p, "/server/files/upload", "POST", cuerpo, ct, timeout=TIEMPO_TRANSFER)
        validos = {len(datos)}
    else:
        cuerpo, ct, cola = multipart({}, nombre, datos)
        req = urllib.request.Request(f"http://{p['direccion']}/upload/" + urllib.parse.quote(nombre),
                                     data=cuerpo, method="POST")
        req.add_header("Content-Type", ct)
        try:
            with urllib.request.urlopen(req, timeout=TIEMPO_TRANSFER) as r:
                ok = json.loads(r.read(4096) or b"{}").get("code") == 200
        except Exception:
            ok = False
        if not ok:
            raise Falla(f"{p['nombre']} no aceptó el archivo", 502)
        validos = {len(datos), len(datos) + cola}
    visto = None
    for espera in (0, 1, 2, 4):
        time.sleep(espera)
        visto = tamanos(p).get(nombre)
        if visto in validos:
            return
    raise Falla(f"{p['nombre']} no muestra el archivo entero ({visto} de {len(datos)} bytes): revisalo", 502)


def borrar(p, ruta):
    if p["tipo"] == "moonraker":
        moonraker(p, "/server/files/gcodes/" + urllib.parse.quote(ruta), "DELETE")
        return
    creality_ws(p["direccion"], [{"method": "set", "params": {
        "opGcodeFile": f"deleteprt:{p['carpeta'].rstrip('/')}/{ruta}"}}], esperar=None, segundos=1.5)
    for espera in (1, 2, 3):
        time.sleep(espera)
        if ruta not in tamanos(p):
            return
    raise Falla(f"{p['nombre']} no lo borró", 502)


def imprimiendo_este(p, ruta):
    ocup, e = ocupada(p)
    return ocup and e.get("archivo", "").rsplit("/", 1)[-1] == ruta.rsplit("/", 1)[-1]


def imprimir(p, ruta, ranura=""):
    ocup, e = ocupada(p)
    if ocup:
        raise Falla(f"{p['nombre']} ya está imprimiendo")
    if p["tipo"] == "moonraker":
        if e["estado"] == "error":
            raise Falla(f"{p['nombre']} no está lista: {e.get('mensaje')}")
        if ruta not in tamanos(p):
            raise Falla("el archivo ya no está en la impresora", 404)
        if p["cfs"] and ranura:
            # Caja de filamentos de Creality (CFS): las dos órdenes que manda la pantalla de la impresora
            # antes de imprimir. El primer color del archivo (T1A) se apunta a la ranura elegida.
            if ranura not in ("A", "B", "C", "D"):
                raise Falla("ranura inválida", 400)
            gcode_moonraker(p, "BOX_ENABLE_CFS_PRINT ENABLE=1")
            gcode_moonraker(p, f"BOX_MODIFY_TN T1A=T1{ranura}")
            mapa = (moonraker(p, "/printer/objects/query?box=map") or {}).get("status", {}).get("box", {}).get("map") or {}
            if mapa.get("T1A") != "T1" + ranura:
                raise Falla(f"la impresora no quedó apuntando a la ranura {ranura}: no se imprimió", 502)
        moonraker(p, "/printer/print/start?filename=" + urllib.parse.quote(ruta), "POST", b"", timeout=30)
    else:
        if ruta not in tamanos(p):
            raise Falla("el archivo ya no está en la impresora", 404)
        creality_ws(p["direccion"], [{"method": "set", "params": {
            "opGcodeFile": f"printprt:{p['carpeta'].rstrip('/')}/{ruta}"}}], esperar=None, segundos=1.5)
    return f"{p['nombre']} empezó a imprimir {ruta.rsplit('/', 1)[-1]}."


def control(p, orden):
    if orden not in ("pausar", "seguir", "cancelar"):
        raise Falla("orden inválida", 400)
    _, e = ocupada(p)
    if orden == "pausar" and e["estado"] != "imprimiendo":
        raise Falla(f"{p['nombre']} no está imprimiendo")
    if orden == "seguir" and e["estado"] != "pausada":
        raise Falla(f"{p['nombre']} no está en pausa")
    if orden == "cancelar" and e["estado"] not in ("imprimiendo", "pausada"):
        raise Falla(f"{p['nombre']} no está imprimiendo")
    if p["tipo"] == "moonraker":
        camino = {"pausar": "/printer/print/pause", "seguir": "/printer/print/resume",
                  "cancelar": "/printer/print/cancel"}[orden]
        moonraker(p, camino, "POST", b"", timeout=60)
    else:
        params = {"stop": 1} if orden == "cancelar" else {"pause": 1 if orden == "pausar" else 0}
        creality_ws(p["direccion"], [{"method": "set", "params": params}], esperar=None, segundos=1.5)
    return {"pausar": "Pausando", "seguir": "Siguiendo", "cancelar": "Cancelando"}[orden] + f" {p['nombre']}."


TOPES_TEMP = {"pico": 300, "cama": 120}


def temperatura(p, cual, grados):
    if cual not in TOPES_TEMP:
        raise Falla("pedido inválido", 400)
    g = int(_num(grados, -1))
    if not 0 <= g <= TOPES_TEMP[cual]:
        raise Falla(f"la temperatura tiene que estar entre 0 y {TOPES_TEMP[cual]}", 400)
    ocup, _ = ocupada(p)
    if ocup:
        raise Falla("mientras imprime, las temperaturas se cambian desde la impresora")
    orden = ("M104 S" if cual == "pico" else "M140 S") + str(g)
    if p["tipo"] == "moonraker":
        gcode_moonraker(p, orden)
    else:
        creality_ws(p["direccion"], [{"method": "set", "params": {"gcodeCmd": orden}}], esperar=None, segundos=1.5)
    return f"{'Pico' if cual == 'pico' else 'Cama'} de {p['nombre']}: {g} °C." if g else f"{p['nombre']}: apagado."


def nombre_nuevo(texto, viejo):
    n = (texto or "").strip()
    ext = os.path.splitext(viejo)[1] or ".gcode"
    if n.lower().endswith(ext.lower()):
        n = n[:-len(ext)].strip()
    n = n.strip(".").strip()
    if not n or len(n) > 150 or NOMBRE_MALO.search(n):
        raise Falla('el nombre no puede estar vacío ni tener / \\ : * ? " < > | ;', 400)
    return n + ext


def renombrar(p, ruta, nuevo):
    nuevo = nombre_nuevo(nuevo, ruta)
    hay = tamanos(p)
    if ruta not in hay:
        raise Falla("el archivo ya no está en la impresora", 404)
    if imprimiendo_este(p, ruta):
        raise Falla(f"{p['nombre']} lo está imprimiendo")
    carpeta = ruta.rsplit("/", 1)[0] + "/" if "/" in ruta else ""
    destino = carpeta + nuevo
    if destino.lower() in (x.lower() for x in hay):
        raise Falla(f"ya hay un {nuevo} en {p['nombre']}")
    if p["tipo"] == "moonraker":
        q = urllib.parse.urlencode({"source": "gcodes/" + ruta, "dest": "gcodes/" + destino})
        moonraker(p, "/server/files/move?" + q, "POST", b"", timeout=30)
        return f"Renombrado a {nuevo}."
    # Las Creality no tienen una orden de renombrar: se sube con el nombre nuevo y se borra el viejo.
    datos = bajar(p, ruta, hay[ruta])
    subir(p, nuevo, datos)
    borrar(p, ruta)
    return f"Renombrado a {nuevo}."


def copiar(de, a, ruta, mover=False, reemplazar=False):
    if de["id"] == a["id"]:
        raise Falla("elegí otra impresora", 400)
    if not de["modelo"] or de["modelo"].lower() != a["modelo"].lower():
        raise Falla("solo se copia entre impresoras del mismo modelo (campo \"modelo\" de config.json)", 400)
    nombre = ruta.rsplit("/", 1)[-1]
    hay = tamanos(de)
    if ruta not in hay:
        raise Falla(f"el archivo ya no está en {de['nombre']}", 404)
    if mover and imprimiendo_este(de, ruta):
        raise Falla(f"{de['nombre']} lo está imprimiendo: copialo en vez de moverlo")
    if imprimiendo_este(a, nombre):
        raise Falla(f"{a['nombre']} está imprimiendo uno con ese nombre")
    if nombre in tamanos(a) and not reemplazar:
        raise Falla(f"ya hay un {nombre} en {a['nombre']}", 409)
    datos = bajar(de, ruta, hay[ruta])
    subir(a, nombre, datos)
    texto = f"{'Movido' if mover else 'Copiado'} a {a['nombre']}: {nombre}."
    if mover:
        try:
            borrar(de, ruta)
        except Falla as e:
            texto = texto[:-1] + f", pero no se borró de {de['nombre']}: {e}."
    return texto


# ======================================================================================
# Bandeja de entrada (lo que manda el laminador o se sube desde el navegador)
# ======================================================================================

def ruta_bandeja(nombre):
    return os.path.join(BANDEJA, nombre_archivo_valido(nombre))


def lista_bandeja():
    os.makedirs(BANDEJA, exist_ok=True)
    r = []
    for n in os.listdir(BANDEJA):
        c = os.path.join(BANDEJA, n)
        if os.path.isfile(c) and n.lower().endswith(EXTENSIONES):
            st = os.stat(c)
            r.append({"nombre": n, "tamano": st.st_size, "fecha": st.st_mtime})
    return sorted(r, key=lambda x: -x["fecha"])


def guardar_bandeja(nombre, datos):
    os.makedirs(BANDEJA, exist_ok=True)
    destino = ruta_bandeja(nombre)
    tmp = destino + ".parcial"
    with open(tmp, "wb") as f:
        f.write(datos)
    os.replace(tmp, destino)
    return os.path.basename(destino)


def enviar_desde_bandeja(nombre, p, y_imprimir=False, ranura=""):
    with open(ruta_bandeja(nombre), "rb") as f:
        datos = f.read()
    if imprimiendo_este(p, nombre):
        raise Falla(f"{p['nombre']} está imprimiendo uno con ese nombre")
    with cerrojo(p["id"]):
        subir(p, nombre, datos)
    texto = f"Enviado a {p['nombre']}: {nombre}."
    if y_imprimir:
        texto += " " + imprimir(p, nombre, ranura)
    return texto


# ======================================================================================
# Laminador (Orca, Bambu Studio, PrusaSlicer o SuperSlicer por línea de comandos)
# ======================================================================================

CANDIDATOS = [
    r"C:\Program Files\OrcaSlicer\orca-slicer.exe",
    r"C:\Program Files\Prusa3D\PrusaSlicer\prusa-slicer-console.exe",
    r"C:\Program Files\SuperSlicer\superslicer_console.exe",
    "/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer",
    "/Applications/Original Prusa Drivers/PrusaSlicer.app/Contents/MacOS/PrusaSlicer",
    "/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer",
]


def programa_laminador():
    prog = (CFG["laminador"].get("programa") or "").strip()
    if prog:
        return prog if os.path.exists(prog) or shutil.which(prog) else ""
    for c in CANDIDATOS:
        if os.path.exists(c):
            return c
    for n in ("orca-slicer", "OrcaSlicer", "prusa-slicer", "PrusaSlicer", "superslicer"):
        w = shutil.which(n)
        if w:
            return w
    return ""


def familia(prog):
    n = os.path.basename(prog).lower()
    return "orca" if ("orca" in n or "bambu" in n) else "prusa"


def argumentos_laminar(prog, entrada, salida):
    lam = CFG["laminador"]
    plantilla = lam.get("argumentos")
    if plantilla:
        return [prog] + [str(a).replace("{entrada}", entrada).replace("{salida}", salida) for a in plantilla]
    ajustes = lam.get("ajustes") or {}
    if familia(prog) == "orca":
        args = [prog]
        if entrada.lower().endswith(".stl"):
            maq, proc, fil = ajustes.get("impresora"), ajustes.get("proceso"), ajustes.get("filamento")
            if not (maq and proc and fil):
                raise Falla("para laminar un STL con Orca configurá laminador.ajustes en config.json; "
                            "si no, mandá un proyecto .3mf guardado desde Orca", 400)
            args += ["--load-settings", f"{maq};{proc}", "--load-filaments", fil]
        return args + ["--slice", "0", "--outputdir", salida, entrada]
    args = [prog, "--export-gcode", "--output", os.path.join(salida, "{input_filename_base}.gcode")]
    if ajustes.get("ini"):
        args += ["--load", ajustes["ini"]]
    return args + [entrada]


LAMINADOS = {}       # id del trabajo -> estado


def laminar(trabajo, nombre, datos):
    LAMINADOS[trabajo] = {"estado": "laminando", "nombre": nombre, "inicio": time.time()}
    carpeta = tempfile.mkdtemp(prefix="dashluma_")
    try:
        prog = programa_laminador()
        if not prog:
            raise Falla("no encontré Orca ni PrusaSlicer: poné la ruta en laminador.programa de config.json", 400)
        entrada = os.path.join(carpeta, nombre)
        salida = os.path.join(carpeta, "salida")
        os.makedirs(salida)
        with open(entrada, "wb") as f:
            f.write(datos)
        r = subprocess.run(argumentos_laminar(prog, entrada, salida), capture_output=True, text=True,
                           timeout=int(CFG["laminador"].get("tiempo_max", 1800)))
        hechos = sorted(x for x in os.listdir(salida) if x.lower().endswith(EXTENSIONES))
        if not hechos:
            cola = (r.stdout + r.stderr).strip().splitlines()[-6:]
            raise Falla("el laminador no generó ningún gcode. " + " | ".join(cola)[-600:], 502)
        base = os.path.splitext(nombre)[0]
        guardados = []
        for i, h in enumerate(hechos):
            ext = os.path.splitext(h)[1]
            final = base + (f"_placa{i + 1}" if len(hechos) > 1 else "") + ext
            with open(os.path.join(salida, h), "rb") as f:
                guardados.append(guardar_bandeja(final, f.read()))
        LAMINADOS[trabajo].update(estado="listo", archivos=guardados, fin=time.time())
    except Falla as e:
        LAMINADOS[trabajo].update(estado="error", mensaje=str(e), fin=time.time())
    except subprocess.TimeoutExpired:
        LAMINADOS[trabajo].update(estado="error", mensaje="el laminador tardó demasiado", fin=time.time())
    except Exception as e:
        LAMINADOS[trabajo].update(estado="error", mensaje=f"falló el laminador: {e}", fin=time.time())
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


# ======================================================================================
# Pedidos (tablero por columnas, se guarda en datos/pedidos.json)
# ======================================================================================

_cerrojo_pedidos = threading.Lock()


def leer_pedidos():
    try:
        with open(PEDIDOS, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("tarjetas"), list):
            d.setdefault("rev", 0)
            d.setdefault("columnas", CFG["columnas_pedidos"])
            return d
    except (OSError, ValueError):
        pass
    return {"rev": 0, "columnas": CFG["columnas_pedidos"], "tarjetas": []}


def guardar_pedidos(nuevo):
    if not isinstance(nuevo, dict) or not isinstance(nuevo.get("tarjetas"), list) \
            or not isinstance(nuevo.get("columnas"), list):
        raise Falla("tablero inválido", 400)
    with _cerrojo_pedidos:
        actual = leer_pedidos()
        if nuevo.get("rev") != actual["rev"]:
            raise Falla("el tablero cambió en otra pantalla: se recargó, volvé a hacer el cambio", 409)
        guardar = {"rev": actual["rev"] + 1, "columnas": [str(c)[:40] for c in nuevo["columnas"]][:12],
                   "tarjetas": nuevo["tarjetas"]}
        texto = json.dumps(guardar, ensure_ascii=False)
        if len(texto.encode()) > TOPE_PEDIDOS:
            raise Falla("el tablero llegó al límite de datos", 413)
        os.makedirs(DATOS, exist_ok=True)
        tmp = PEDIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(texto)
        os.replace(tmp, PEDIDOS)
        return guardar


# ======================================================================================
# Usuarios y sesiones (solo con --red)
# ======================================================================================

def hash_clave(clave, sal=None):
    sal = sal or secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", clave.encode(), sal, ITERACIONES)
    return f"pbkdf2${ITERACIONES}${sal.hex()}${h.hex()}"


def clave_ok(clave, guardado):
    try:
        _, it, sal, h = guardado.split("$")
        prueba = hashlib.pbkdf2_hmac("sha256", clave.encode(), bytes.fromhex(sal), int(it))
        return hmac.compare_digest(prueba.hex(), h)
    except Exception:
        return False


def leer_usuarios():
    try:
        with open(USUARIOS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def secreto():
    os.makedirs(DATOS, exist_ok=True)
    if not os.path.exists(SECRETO):
        with open(SECRETO, "wb") as f:
            f.write(secrets.token_bytes(32))
    with open(SECRETO, "rb") as f:
        return f.read()


def firmar(nombre, guardado, vence):
    msg = f"{nombre}|{vence}|{guardado[-16:]}".encode()
    return hmac.new(secreto(), msg, hashlib.sha256).hexdigest()


def cookie_para(nombre, guardado):
    vence = int(time.time()) + SESION_SEG
    valor = base64.urlsafe_b64encode(f"{nombre}|{vence}|{firmar(nombre, guardado, vence)}".encode()).decode()
    return f"{COOKIE}={valor}; Max-Age={SESION_SEG}; Path=/; HttpOnly; SameSite=Lax"


def usuario_de_cookie(cabecera):
    for parte in (cabecera or "").split(";"):
        k, _, v = parte.strip().partition("=")
        if k != COOKIE:
            continue
        try:
            nombre, vence, firma = base64.urlsafe_b64decode(v.encode()).decode().split("|")
        except Exception:
            return None
        guardado = leer_usuarios().get(nombre)
        if guardado and int(vence) > time.time() and hmac.compare_digest(firma, firmar(nombre, guardado, vence)):
            return nombre
    return None


def crear_usuario(nombre):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", nombre or ""):
        raise SystemExit("El nombre de usuario lleva letras, números, - o _ (hasta 32).")
    clave = getpass.getpass(f"Clave nueva para {nombre}: ")
    if len(clave) < 8:
        raise SystemExit("La clave tiene que tener al menos 8 caracteres.")
    if getpass.getpass("Repetila: ") != clave:
        raise SystemExit("No coinciden. No se guardó nada.")
    us = leer_usuarios()
    us[nombre] = hash_clave(clave)
    os.makedirs(DATOS, exist_ok=True)
    with open(USUARIOS, "w", encoding="utf-8") as f:
        json.dump(us, f, indent=1)
    print(f"Listo: {nombre} puede entrar. Cambiar la clave cierra sus sesiones abiertas.")


_intentos = {}


def bloqueada(ip):
    t = [x for x in _intentos.get(ip, []) if time.time() - x < 600]
    _intentos[ip] = t
    return len(t) >= 8


# ======================================================================================
# Servidor web
# ======================================================================================

EN_RED = "--red" in sys.argv
TIPOS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".ico": "image/x-icon", ".json": "application/json; charset=utf-8", ".woff2": "font/woff2"}
OCTOPRINT = re.compile(r"^/octoprint/([A-Za-z0-9_-]{1,32})/api/(.+)$")


class Manejador(http.server.BaseHTTPRequestHandler):
    server_version = "DashLuma/" + VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, formato, *args):
        if "--detalle" in sys.argv:
            super().log_message(formato, *args)

    # ---------- respuestas ----------
    def responder(self, codigo, cuerpo, tipo="application/json; charset=utf-8", extra=None):
        if isinstance(cuerpo, (dict, list)):
            cuerpo = json.dumps(cuerpo, ensure_ascii=False).encode()
        elif isinstance(cuerpo, str):
            cuerpo = cuerpo.encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def error(self, codigo, texto):
        self.responder(codigo, {"error": texto})

    def cuerpo(self, tope=TOPE_ARCHIVO):
        largo = int(self.headers.get("Content-Length") or 0)
        if largo > tope:
            raise Falla("el archivo es demasiado grande", 413)
        datos, falta = [], largo
        while falta > 0:
            d = self.rfile.read(min(falta, 1 << 20))
            if not d:
                break
            datos.append(d)
            falta -= len(d)
        return b"".join(datos)

    def query(self):
        return {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}

    # ---------- permisos ----------
    def con_sesion(self):
        return not EN_RED or usuario_de_cookie(self.headers.get("Cookie")) is not None

    def misma_pagina(self):
        """Las órdenes que cambian algo solo valen si vienen de la propia página (no de otra web)."""
        origen = self.headers.get("Origin")
        if not origen:
            return True
        return urllib.parse.urlsplit(origen).netloc == self.headers.get("Host", "")

    def host_ok(self):
        """Sin --red solo se atiende a esta compu por su nombre: corta a otras webs que intenten usar
        Dash Luma a través del navegador (DNS rebinding)."""
        if EN_RED:
            return True
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def clave_api_ok(self):
        clave = CFG["clave_api"]
        if not clave:
            return not EN_RED
        return hmac.compare_digest(self.headers.get("X-Api-Key", ""), clave)

    # ---------- GET ----------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        ruta = urllib.parse.urlsplit(self.path).path
        try:
            if not self.host_ok():
                return self.error(403, "abrí Dash Luma en http://127.0.0.1")
            m = OCTOPRINT.match(ruta)
            if m:
                return self.octoprint_get(m.group(1), m.group(2))
            if ruta == "/entrar":
                return self.archivo_web("entrar.html")
            if ruta in ("/estilo.css", "/icono.svg"):      # los usa la página de entrar
                return self.archivo_web(ruta[1:])
            if not self.con_sesion():
                if ruta.startswith("/api/"):
                    return self.error(401, "sin sesión")
                self.send_response(303)
                self.send_header("Location", "/entrar")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if ruta.startswith("/api/"):
                return self.api_get(ruta[5:])
            return self.archivo_web(ruta.lstrip("/") or "index.html")
        except Falla as e:
            self.error(e.codigo, str(e))
        except FileNotFoundError:
            self.error(404, "ese archivo ya no está")
        except (BrokenPipeError, ConnectionResetError):
            pass

    def archivo_web(self, nombre):
        camino = os.path.normpath(os.path.join(WEB, nombre))
        if not camino.startswith(os.path.normpath(WEB) + os.sep) or not os.path.isfile(camino):
            return self.error(404, "no existe")
        with open(camino, "rb") as f:
            self.responder(200, f.read(), TIPOS.get(os.path.splitext(camino)[1], "application/octet-stream"))

    def api_get(self, cual):
        q = self.query()
        if cual == "config":
            return self.responder(200, {
                "version": VERSION, "red": EN_RED,
                "impresoras": [{k: p[k] for k in ("id", "nombre", "tipo", "modelo", "cfs", "camara")}
                               for p in CFG["impresoras"]],
                "camaras": [{"id": c["id"], "nombre": c["nombre"], "video": bool(c["video"]), "foto": bool(c["foto"]),
                             "impresora": c["impresora"]} for c in CFG["camaras"]],
                "laminador": os.path.basename(programa_laminador()) or None,
                "usuario": usuario_de_cookie(self.headers.get("Cookie")) if EN_RED else None})
        if cual == "estado":
            return self.responder(200, {pid: ESTADOS.get(pid, {"estado": "buscando"}) for pid in POR_ID})
        if cual == "archivos":
            return self.responder(200, sorted(listar(impresora(q.get("impresora"))), key=lambda f: -f["fecha"]))
        if cual == "bandeja":
            return self.responder(200, lista_bandeja())
        if cual == "bajar":
            if q.get("impresora") == "bandeja":
                with open(ruta_bandeja(q.get("archivo")), "rb") as f:
                    datos = f.read()
            else:
                p = impresora(q.get("impresora"))
                datos = bajar(p, ruta_valida(q.get("archivo")))
            nombre = urllib.parse.quote(q.get("archivo", "archivo").rsplit("/", 1)[-1])
            return self.responder(200, datos, "application/octet-stream",
                                  {"Content-Disposition": f"attachment; filename*=UTF-8''{nombre}"})
        if cual == "laminar":
            return self.responder(200, LAMINADOS.get(q.get("trabajo"), {"estado": "desconocido"}))
        if cual == "pedidos":
            return self.responder(200, leer_pedidos())
        if cual.startswith("camara/"):
            return self.camara(cual[7:])
        self.error(404, "no existe")

    def camara(self, resto):
        cid, _, que = resto.partition("/")
        cam = next((c for c in CFG["camaras"] if c["id"] == cid), None)
        if not cam or que not in ("foto", "video") or not cam[que]:
            return self.error(404, "no hay esa cámara")
        try:
            r = urllib.request.urlopen(cam[que], timeout=8)
        except Exception:
            return self.error(502, "la cámara no contesta")
        with r:
            if que == "foto":
                return self.responder(200, r.read(20 * 1024 * 1024), r.headers.get("Content-Type", "image/jpeg"))
            # Video MJPEG: se pasa tal cual mientras el navegador lo mire.
            self.send_response(200)
            self.send_header("Content-Type", r.headers.get("Content-Type", "multipart/x-mixed-replace"))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                while True:
                    d = r.read1(65536) if hasattr(r, "read1") else r.read(65536)
                    if not d:
                        break
                    self.wfile.write(d)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

    # ---------- POST ----------
    def do_POST(self):
        ruta = urllib.parse.urlsplit(self.path).path
        try:
            if not self.host_ok():
                return self.error(403, "abrí Dash Luma en http://127.0.0.1")
            m = OCTOPRINT.match(ruta)
            if m:
                # Los laminadores no mandan Origin; un navegador sí. Así ninguna web puede mandar a imprimir.
                if self.headers.get("Origin"):
                    return self.error(403, "pedido de una página web")
                return self.octoprint_post(m.group(1), m.group(2))
            if ruta == "/entrar":
                return self.entrar()
            if ruta == "/salir":
                return self.responder(303, "", "text/plain", {"Location": "/entrar",
                                      "Set-Cookie": f"{COOKIE}=; Max-Age=0; Path=/"})
            if not self.con_sesion():
                self.cuerpo(1 << 20)
                return self.error(401, "sin sesión")
            if not self.misma_pagina():
                return self.error(403, "pedido de otra página")
            if ruta.startswith("/api/"):
                return self.api_post(ruta[5:])
            self.error(404, "no existe")
        except Falla as e:
            self.error(e.codigo, str(e))
        except FileNotFoundError:
            self.error(404, "ese archivo ya no está")
        except (BrokenPipeError, ConnectionResetError):
            pass

    def api_post(self, cual):
        q = self.query()
        ok = lambda texto, **extra: self.responder(200, {"ok": True, "texto": texto, **extra})
        if cual == "imprimir":
            p = impresora(q.get("impresora"))
            with cerrojo(p["id"]):
                return ok(imprimir(p, ruta_valida(q.get("archivo")), q.get("ranura", "")))
        if cual == "control":
            return ok(control(impresora(q.get("impresora")), q.get("orden")))
        if cual == "temperatura":
            return ok(temperatura(impresora(q.get("impresora")), q.get("cual"), q.get("grados")))
        if cual == "subir":
            datos = self.cuerpo()
            nombre = nombre_archivo_valido(q.get("nombre"))
            if q.get("impresora") == "bandeja":
                return ok(f"Guardado en la bandeja: {guardar_bandeja(nombre, datos)}.")
            p = impresora(q.get("impresora"))
            if imprimiendo_este(p, nombre):
                raise Falla(f"{p['nombre']} está imprimiendo uno con ese nombre")
            with cerrojo(p["id"]):
                subir(p, nombre, datos)
            return ok(f"Subido a {p['nombre']}: {nombre}.")
        if cual == "borrar":
            if q.get("impresora") == "bandeja":
                os.remove(ruta_bandeja(q.get("archivo")))
                return ok("Borrado de la bandeja.")
            p = impresora(q.get("impresora"))
            ruta = ruta_valida(q.get("archivo"))
            if imprimiendo_este(p, ruta):
                raise Falla(f"{p['nombre']} lo está imprimiendo")
            with cerrojo(p["id"]):
                borrar(p, ruta)
            return ok(f"Borrado de {p['nombre']}.")
        if cual == "renombrar":
            p = impresora(q.get("impresora"))
            with cerrojo(p["id"]):
                return ok(renombrar(p, ruta_valida(q.get("archivo")), q.get("nuevo")))
        if cual in ("copiar", "mover"):
            de, a = impresora(q.get("de")), impresora(q.get("a"))
            with cerrojo(a["id"]):
                return ok(copiar(de, a, ruta_valida(q.get("archivo")), cual == "mover", q.get("reemplazar") == "1"))
        if cual == "enviar":
            p = impresora(q.get("impresora"))
            return ok(enviar_desde_bandeja(q.get("archivo"), p, q.get("imprimir") == "1", q.get("ranura", "")))
        if cual == "laminar":
            nombre = nombre_archivo_valido(q.get("nombre"), (".3mf", ".stl", ".obj", ".step", ".stp", ".amf"))
            datos = self.cuerpo()
            trabajo = secrets.token_hex(8)
            threading.Thread(target=laminar, args=(trabajo, nombre, datos), daemon=True).start()
            return ok(f"Laminando {nombre}…", trabajo=trabajo)
        if cual == "pedidos":
            try:
                nuevo = json.loads(self.cuerpo(TOPE_PEDIDOS) or b"{}")
            except ValueError:
                raise Falla("tablero inválido", 400)
            return self.responder(200, guardar_pedidos(nuevo))
        self.error(404, "no existe")

    def entrar(self):
        datos = urllib.parse.parse_qs(self.cuerpo(4096).decode("utf-8", "replace"))
        ip = self.client_address[0]
        if bloqueada(ip):
            return self.responder(303, "", "text/plain", {"Location": "/entrar?espera=1"})
        nombre, clave = datos.get("usuario", [""])[0], datos.get("clave", [""])[0]
        guardado = leer_usuarios().get(nombre)
        if guardado and clave_ok(clave, guardado):
            return self.responder(303, "", "text/plain", {"Location": "/", "Set-Cookie": cookie_para(nombre, guardado)})
        _intentos.setdefault(ip, []).append(time.time())
        return self.responder(303, "", "text/plain", {"Location": "/entrar?mal=1"})

    # ---------- OctoPrint para el laminador ----------
    # El laminador ve cada impresora (o la bandeja) como si fuera un OctoPrint:
    #   http://<esta-compu>:8765/octoprint/<id de la impresora>/   o   .../octoprint/bandeja/
    def octoprint_get(self, destino, cual):
        if not self.clave_api_ok():
            return self.error(403, "clave API incorrecta")
        if destino != "bandeja":
            impresora(destino)
        if cual == "version":
            return self.responder(200, {"server": "1.5.0", "api": "0.1", "text": f"OctoPrint (Dash Luma {VERSION})"})
        if cual == "server":
            return self.responder(200, {"server": "1.5.0", "safemode": None})
        if cual == "settings":
            return self.responder(200, {"plugins": {}, "feature": {"sdSupport": False}, "webcam": {}})
        if cual in ("currentuser", "login"):
            return self.responder(200, {"name": "_api", "active": True, "user": True, "admin": True,
                                        "permissions": [], "groups": ["admins", "users"]})
        if cual == "files" or cual == "files/local":
            return self.responder(200, {"files": [], "free": 0})
        self.error(404, "no existe")

    def octoprint_post(self, destino, cual):
        if cual == "login":
            self.cuerpo(1 << 16)
            return self.octoprint_get(destino, cual)
        if cual != "files/local":
            self.cuerpo(1 << 16)
            return self.error(404, "no existe")
        if not self.clave_api_ok():
            self.cuerpo()
            return self.error(403, "clave API incorrecta")
        ct = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in ct:
            return self.error(400, "se esperaba un formulario con el archivo")
        msg = BytesParser(policy=POLITICA_HTTP).parsebytes(
            b"Content-Type: " + ct.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + self.cuerpo())
        campos, nombre, datos = {}, None, None
        for parte in msg.iter_parts():
            campo = parte.get_param("name", header="content-disposition")
            if campo == "file":
                nombre, datos = parte.get_filename(), parte.get_payload(decode=True)
            elif campo:
                campos[campo] = (parte.get_payload(decode=True) or b"").decode("utf-8", "replace").strip()
        if not nombre or datos is None:
            return self.error(400, "no llegó el archivo")
        nombre = nombre_archivo_valido(nombre)
        imprimir_ya = campos.get("print", "false").lower() == "true"
        if destino == "bandeja":
            guardar_bandeja(nombre, datos)
            print(f"Laminador -> bandeja: {nombre}", flush=True)
        else:
            p = impresora(destino)
            if imprimiendo_este(p, nombre):
                return self.error(409, f"{p['nombre']} está imprimiendo uno con ese nombre")
            with cerrojo(p["id"]):
                subir(p, nombre, datos)
                print(f"Laminador -> {p['nombre']}: {nombre}", flush=True)
                if imprimir_ya:
                    imprimir(p, nombre)
                    print(f"{p['nombre']} empezó a imprimir {nombre}", flush=True)
        return self.responder(201, {"done": True, "files": {"local": {"name": nombre, "origin": "local"}}},
                              extra={"Location": f"/api/files/local/{urllib.parse.quote(nombre)}"})


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


# ---------------- buscar impresoras en la red ----------------
PUERTOS_MOONRAKER = (7125, 7126, 7127, 7128)


def puerto_abierto(ip, puerto, espera=0.6):
    try:
        with socket.create_connection((ip, puerto), timeout=espera):
            return True
    except OSError:
        return False


def leer_json(url, espera=3):
    with urllib.request.urlopen(url, timeout=espera) as r:
        return json.loads(r.read(1_000_000) or b"{}")


def probar_equipo(ip):
    """Lo que se encuentra en una IP: una lista de impresoras (puede haber varias Moonraker en una compu)."""
    halladas = []
    for puerto in PUERTOS_MOONRAKER:
        if not puerto_abierto(ip, puerto):
            continue
        base = f"http://{ip}:{puerto}"
        try:
            info = (leer_json(base + "/server/info") or {}).get("result") or {}
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                halladas.append({"tipo": "moonraker", "direccion": f"{ip}:{puerto}", "nombre": f"Klipper {ip}:{puerto}",
                                 "modelo": "", "aviso": "Moonraker pide permiso: sumá la IP de esta compu en "
                                 "[authorization] trusted_clients de moonraker.conf, o poné su clave_api"})
            continue
        except Exception:
            continue
        if "klippy_state" not in info and "moonraker_version" not in info:
            continue
        nombre, modelo, cfs = "", "", False
        try:
            pi = (leer_json(base + "/printer/info") or {}).get("result") or {}
            nombre = str(pi.get("hostname") or "")
        except Exception:
            pass
        try:
            objetos = (leer_json(base + "/printer/objects/list") or {}).get("result", {}).get("objects", [])
            cfs = "box" in objetos
        except Exception:
            pass
        try:
            maq = (leer_json(base + "/machine/system_info") or {}).get("result", {}).get("system_info", {})
            modelo = str((maq.get("product_info") or {}).get("machine_type") or "")
        except Exception:
            pass
        if not nombre or nombre.lower() in ("localhost", "raspberrypi", "mainsailos", "fluiddpi"):
            nombre = f"Klipper {ip}"
        halladas.append({"tipo": "moonraker", "direccion": f"{ip}:{puerto}", "nombre": nombre,
                         "modelo": modelo, "cfs": cfs})
    if len(halladas) > 1:          # varias impresoras en la misma compu: se distinguen por el puerto
        for h in halladas:
            h["nombre"] += " " + h["direccion"].rsplit(":", 1)[1]
    if not halladas and puerto_abierto(ip, 9999):
        try:
            d = creality_ws(ip, [], esperar="model", segundos=4)
        except Exception:
            d = {}
        if d:
            halladas.append({"tipo": "creality", "direccion": ip,
                             "nombre": str(d.get("hostname") or f"Creality {ip}"), "modelo": str(d.get("model") or "")})
    return halladas


def buscar_impresoras(red=None):
    """Recorre las 254 direcciones de la red de la casa y devuelve las impresoras que contestan."""
    if not red:
        red = ip_local().rsplit(".", 1)[0]
    red = red.rstrip(".")
    if not re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", red):
        raise SystemExit(f"No entiendo la red {red!r}: escribí las tres primeras partes, por ejemplo 192.168.0")
    print(f"Buscando impresoras en {red}.1 a {red}.254 (tarda unos 20 segundos)…")
    halladas, cerrojo_lista = [], threading.Lock()

    def uno(ip):
        r = probar_equipo(ip)
        if r:
            with cerrojo_lista:
                halladas.extend(r)

    hilos = []
    for n in range(1, 255):
        h = threading.Thread(target=uno, args=(f"{red}.{n}",), daemon=True)
        h.start()
        hilos.append(h)
        if len(hilos) >= 64:
            for x in hilos:
                x.join()
            hilos = []
    for x in hilos:
        x.join()
    clave = lambda p: tuple(int(x) for x in re.split(r"[.:]", p["direccion"]))
    return sorted(halladas, key=clave)


def id_para(nombre, usados):
    base = re.sub(r"[^a-z0-9]+", "-", nombre.lower()).strip("-")[:24] or "impresora"
    pid, n = base, 2
    while pid in usados or pid == "bandeja":
        pid, n = f"{base}-{n}", n + 1
    usados.add(pid)
    return pid


def comando_buscar():
    """python dash_luma.py --buscar [192.168.0] [--si]: busca y suma a config.json las impresoras nuevas."""
    i = sys.argv.index("--buscar")
    red = sys.argv[i + 1] if i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith("--") else None
    halladas = buscar_impresoras(red)
    if os.path.exists(CONFIG):
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
    else:
        with open(os.path.join(AQUI, "config.example.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["impresoras"], cfg["camaras"] = [], []
    def normal(d):
        d = re.sub(r"^https?://", "", str(d)).rstrip("/")
        return d if ":" in d else d + ":?"
    ya = {normal(p.get("direccion", "")) for p in cfg.get("impresoras", [])}
    ya |= {d.replace(":7125", ":?") for d in ya}
    nuevas = [p for p in halladas if normal(p["direccion"]) not in ya and normal(p["direccion"]).replace(":7125", ":?") not in ya]
    if not halladas:
        print("No encontré impresoras. Revisá que estén prendidas y en la misma red (el mismo wifi o router) que esta compu.\n"
              "Si tu red es otra, decímela: python dash_luma.py --buscar 192.168.1")
        return
    print(f"\nEncontré {len(halladas)}:")
    for p in halladas:
        marca = "  (ya está en config.json)" if p not in nuevas else ""
        extra = ", con caja de filamentos" if p.get("cfs") else ""
        print(f"  {p['direccion']:<22} {p['tipo']:<10} {p['nombre']}  {p.get('modelo') or ''}{extra}{marca}")
        if p.get("aviso"):
            print(f"      ⚠ {p['aviso']}")
    if not nuevas:
        print("\nNo hay nada nuevo para sumar.")
        return
    if "--si" not in sys.argv:
        try:
            r = input(f"\n¿Sumo las {len(nuevas)} nuevas a config.json? [S/n] ").strip().lower()
        except EOFError:
            r = "n"
        if r not in ("", "s", "si", "sí", "y", "yes"):
            print("No cambié nada.")
            return
    usados = {str(p.get("id")) for p in cfg.get("impresoras", [])}
    for p in nuevas:
        nueva = {"id": id_para(p["nombre"], usados), "nombre": p["nombre"], "tipo": p["tipo"],
                 "direccion": p["direccion"], "modelo": p.get("modelo") or ""}
        if p.get("cfs"):
            nueva["cfs"] = True
        cfg.setdefault("impresoras", []).append(nueva)
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print(f"\nListo: {len(nuevas)} sumadas a {CONFIG}.\n"
          "Cambiá los nombres si querés, y poné el mismo \"modelo\" a las impresoras iguales para poder copiar archivos entre ellas.\n"
          "Después abrí Dash Luma: python dash_luma.py (o iniciar_windows.bat).")


def ip_local():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main():
    global CFG, POR_ID
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    if "--usuario" in sys.argv:
        i = sys.argv.index("--usuario")
        crear_usuario(sys.argv[i + 1] if i + 1 < len(sys.argv) else "")
        return
    if "--buscar" in sys.argv:
        return comando_buscar()
    if not os.path.exists(CONFIG) and sys.stdin and sys.stdin.isatty():
        print("Todavía no hay config.json: busco tus impresoras en la red.\n")
        sys.argv.append("--buscar")
        comando_buscar()
        if not os.path.exists(CONFIG):
            return
        print()
    CFG = leer_config()
    POR_ID = {p["id"]: p for p in CFG["impresoras"]}
    if EN_RED and not leer_usuarios():
        raise SystemExit("Con --red hace falta al menos un usuario: python dash_luma.py --usuario TU_NOMBRE")
    os.makedirs(BANDEJA, exist_ok=True)
    direccion = "0.0.0.0" if EN_RED else "127.0.0.1"
    try:
        srv = Servidor((direccion, CFG["puerto"]), Manejador)
    except OSError:
        print(f"El puerto {CFG['puerto']} ya está en uso: ¿Dash Luma ya está abierto?")
        if "--sin-abrir" not in sys.argv:
            webbrowser.open(f"http://127.0.0.1:{CFG['puerto']}/")
        return
    for p in CFG["impresoras"]:
        threading.Thread(target=vigilar, args=(p,), daemon=True).start()
    local = f"http://127.0.0.1:{CFG['puerto']}/"
    print(f"Dash Luma {VERSION} andando en {local}")
    if EN_RED:
        print(f"Desde otros equipos de la casa: http://{ip_local()}:{CFG['puerto']}/")
    print(f"{len(CFG['impresoras'])} impresoras, {len(CFG['camaras'])} cámaras. "
          f"Laminador: {programa_laminador() or 'no encontrado'}. Ctrl+C para cerrar.")
    if "--sin-abrir" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(local)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrado.")


if __name__ == "__main__":
    main()
