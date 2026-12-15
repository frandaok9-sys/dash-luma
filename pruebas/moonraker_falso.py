#!/usr/bin/env python3
"""Un Moonraker de mentira para probar Dash Luma sin tocar impresoras reales.

    python pruebas/moonraker_falso.py 7301 7302

Abre una impresora falsa en cada puerto. Guarda los archivos en memoria, "imprime" avanzando el
progreso y acepta pausar, seguir, cancelar, borrar, mover y órdenes de G-code. Imita también la
caja de filamentos (BOX_MODIFY_TN).
"""
import http.server
import json
import re
import sys
import threading
import time
import urllib.parse
from email.parser import BytesParser
from email.policy import HTTP


def crear(puerto):
    st = {"archivos": {"cubo_prueba.gcode": b"; nozzle_diameter = 0.4\nG28\n" * 50}, "estado": "standby",
          "archivo": "", "inicio": 0, "pico": [25.0, 0.0], "cama": [24.0, 0.0], "mapa": {"T1A": "T1A"}}

    class M(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def json(self, d, codigo=200):
            b = json.dumps(d).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            if u.path == "/printer/objects/query":
                prog = 0.0
                if st["estado"] == "printing":
                    prog = min(1.0, (time.time() - st["inicio"]) / 600)
                    if prog >= 1:
                        st["estado"] = "complete"
                return self.json({"result": {"status": {
                    "webhooks": {"state": "ready", "state_message": "Printer is ready"},
                    "print_stats": {"state": st["estado"], "filename": st["archivo"], "print_duration": prog * 600,
                                    "message": "", "info": {"current_layer": int(prog * 100), "total_layer": 100}},
                    "virtual_sdcard": {"progress": prog}, "display_status": {"progress": prog},
                    "extruder": {"temperature": st["pico"][0], "target": st["pico"][1]},
                    "heater_bed": {"temperature": st["cama"][0], "target": st["cama"][1]},
                    "box": {"map": st["mapa"]}}}})
            if u.path == "/server/files/list":
                return self.json({"result": [{"path": n, "size": len(d), "modified": time.time()} for n, d in st["archivos"].items()]})
            if u.path == "/server/files/metadata":
                return self.json({"result": {"estimated_time": 600}})
            if u.path.startswith("/server/files/gcodes/"):
                n = urllib.parse.unquote(u.path[len("/server/files/gcodes/"):])
                if n not in st["archivos"]:
                    return self.json({"error": {"message": "no existe"}}, 404)
                d = st["archivos"][n]
                self.send_response(200)
                self.send_header("Content-Length", str(len(d)))
                self.end_headers()
                return self.wfile.write(d)
            self.json({"error": {"message": "no existe"}}, 404)

        def do_DELETE(self):
            n = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path[len("/server/files/gcodes/"):])
            st["archivos"].pop(n, None)
            self.json({"result": {"item": {"path": n}}})

        def do_POST(self):
            u = urllib.parse.urlsplit(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            largo = int(self.headers.get("Content-Length") or 0)
            cuerpo = self.rfile.read(largo)
            if u.path == "/server/files/upload":
                msg = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + cuerpo)
                for p in msg.iter_parts():
                    if p.get_param("name", header="content-disposition") == "file":
                        st["archivos"][p.get_filename()] = p.get_payload(decode=True)
                return self.json({"result": {"item": {"path": "x"}}}, 201)
            if u.path == "/printer/print/start":
                if q.get("filename") not in st["archivos"]:
                    return self.json({"error": {"message": "File not found"}}, 400)
                st.update(estado="printing", archivo=q["filename"], inicio=time.time(), pico=[200.0, 200.0], cama=[60.0, 60.0])
                return self.json({"result": "ok"})
            if u.path in ("/printer/print/pause", "/printer/print/resume", "/printer/print/cancel"):
                st["estado"] = {"pause": "paused", "resume": "printing", "cancel": "cancelled"}[u.path.rsplit("/", 1)[1]]
                return self.json({"result": "ok"})
            if u.path == "/server/files/move":
                a, b = q["source"][7:], q["dest"][7:]
                st["archivos"][b] = st["archivos"].pop(a)
                return self.json({"result": {}})
            if u.path == "/printer/gcode/script":
                script = urllib.parse.parse_qs(cuerpo.decode()).get("script", [""])[0]
                m = re.match(r"M104 S(\d+)", script)
                if m:
                    st["pico"] = [float(m.group(1)), float(m.group(1))]
                m = re.match(r"M140 S(\d+)", script)
                if m:
                    st["cama"] = [float(m.group(1)), float(m.group(1))]
                m = re.match(r"BOX_MODIFY_TN T1A=(T1[A-D])", script)
                if m:
                    st["mapa"]["T1A"] = m.group(1)
                return self.json({"result": "ok"})
            self.json({"error": {"message": "no existe"}}, 404)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", puerto), M)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Moonraker falso en http://127.0.0.1:{puerto}")


if __name__ == "__main__":
    for p in sys.argv[1:] or ["7301"]:
        crear(int(p))
    while True:
        time.sleep(3600)
