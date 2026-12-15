"use strict";
// Dash Luma: la página. Todo pasa por el servidor (dash_luma.py); acá no hay direcciones de impresoras.

const $ = (sel, raiz = document) => raiz.querySelector(sel);
function h(tag, attrs = {}, ...hijos) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of hijos.flat()) if (c !== null && c !== undefined && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}

let CONFIG = { impresoras: [], camaras: [] };
let ESTADO = {};
const tarjetas = {};       // id -> {raiz, archivos abiertos, lista}

// ---------------- utilidades ----------------
function avisar(texto, mal = false) {
  const a = h("div", { class: "aviso" + (mal ? " mal" : "") }, texto);
  $("#avisos").append(a);
  setTimeout(() => a.remove(), mal ? 7000 : 4000);
}
async function api(camino, opciones = {}) {
  const r = await fetch("/api/" + camino, { cache: "no-store", ...opciones });
  if (r.status === 401) { location.href = "/entrar"; throw new Error("sin sesión"); }
  let j = null;
  try { j = await r.json(); } catch { /* sin cuerpo */ }
  if (!r.ok) throw new Error((j && j.error) || `error ${r.status}`);
  return j;
}
const qs = o => new URLSearchParams(o).toString();
async function orden(camino, params, cuerpo) {
  try {
    const j = await api(camino + "?" + qs(params), { method: "POST", body: cuerpo });
    if (j && j.texto) avisar(j.texto);
    return j;
  } catch (e) { avisar(e.message, true); return null; }
}
function tamano(b) {
  if (!b && b !== 0) return "";
  if (b < 1024) return b + " B";
  if (b < 1048576) return (b / 1024).toFixed(0) + " KB";
  return (b / 1048576).toFixed(1) + " MB";
}
function duracion(s) {
  if (s === null || s === undefined || isNaN(s)) return "";
  s = Math.round(s);
  const hs = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return hs ? `${hs} h ${m} min` : `${m} min`;
}
function fecha(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString("es", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}
const grados = v => (v === null || v === undefined) ? "—" : Math.round(v);
const ETIQUETAS = { imprimiendo: "Imprimiendo", pausada: "En pausa", lista: "Lista", terminada: "Terminó",
  cancelada: "Cancelada", error: "Error", desconectada: "Sin conexión", buscando: "Buscando…" };

function confirmar(texto, extra = null, si = "Sí") {
  const d = $("#dialogo-confirmar");
  $("#texto-confirmar").textContent = texto;
  $("#extra-confirmar").replaceChildren(...(extra ? [extra] : []));
  $("#si-confirmar").textContent = si;
  d.returnValue = "";
  d.showModal();
  return new Promise(res => d.addEventListener("close", () => res(d.returnValue === "si"), { once: true }));
}
function elegirRanura() {
  const sel = h("select", { name: "ranura" }, h("option", { value: "" }, "La que dice el archivo"),
    ...["A", "B", "C", "D"].map(r => h("option", { value: r }, "Ranura " + r)));
  return { nodo: h("label", {}, "Caja de filamentos:", sel), valor: () => sel.value };
}

// ---------------- pestañas ----------------
function mostrar(vista) {
  document.querySelectorAll(".pestanas button").forEach(b => b.setAttribute("aria-selected", b.dataset.vista === vista));
  document.querySelectorAll(".vista").forEach(v => v.hidden = v.id !== "vista-" + vista);
  history.replaceState(null, "", "#" + vista);
  if (vista === "bandeja") cargarBandeja();
  if (vista === "camaras") pintarCamaras(true);
  else pintarCamaras(false);
  if (vista === "pedidos") cargarPedidos();
}
document.querySelectorAll(".pestanas button").forEach(b => b.addEventListener("click", () => mostrar(b.dataset.vista)));

// ---------------- impresoras ----------------
function crearTarjeta(p) {
  const t = { id: p.id, abiertos: false, lista: [], filtro: "" };
  const temp = cual => h("button", { class: "temp", type: "button", onclick: () => cambiarTemp(p, cual) },
    h("div", { class: "que" }, cual === "pico" ? "Pico" : "Cama"), h("div", { class: "valor" }));
  t.pico = temp("pico"); t.cama = temp("cama");
  t.pastilla = h("span", { class: "pastilla" });
  t.mensaje = h("div", { class: "mensaje" });
  t.archivo = h("div", { class: "archivo" });
  t.barra = h("div");
  t.datos = h("div", { class: "datos" });
  t.trabajo = h("div", { class: "trabajo" }, t.archivo, h("div", { class: "progreso" }, t.barra), t.datos);
  t.pausar = h("button", { class: "boton", onclick: () => controlar(p, ESTADO[p.id]?.estado === "pausada" ? "seguir" : "pausar") }, "Pausar");
  t.cancelar = h("button", { class: "boton peligro", onclick: () => controlar(p, "cancelar") }, "Cancelar");
  t.verArchivos = h("button", { class: "boton", onclick: () => alternarArchivos(t, p) }, "Archivos");
  const subirInput = h("input", { type: "file", hidden: true, multiple: true, accept: ".gcode,.gco,.g,.bgcode",
    onchange: e => { subirArchivos(p, e.target.files); e.target.value = ""; } });
  t.subir = h("button", { class: "boton", onclick: () => subirInput.click() }, "Subir");
  t.foto = p.camara ? h("img", { class: "foto-camara", alt: "Cámara de " + p.nombre, loading: "lazy" }) : null;
  t.buscar = h("input", { type: "search", placeholder: "Buscar archivo", oninput: e => { t.filtro = e.target.value.toLowerCase(); pintarArchivos(t, p); } });
  t.listaNodo = h("div", { class: "lista" });
  t.panel = h("div", { class: "archivos", hidden: true }, t.buscar, t.listaNodo);
  t.raiz = h("article", { class: "tarjeta" },
    h("div", { class: "cabeza" }, h("div", {}, h("h3", {}, p.nombre), h("div", { class: "modelo" }, p.modelo || (p.tipo === "creality" ? "Creality" : "Klipper"))), t.pastilla),
    t.foto, t.mensaje, t.trabajo, h("div", { class: "temps" }, t.pico, t.cama),
    h("div", { class: "botones" }, t.pausar, t.cancelar, t.verArchivos, t.subir, subirInput), t.panel);
  t.raiz.addEventListener("dragover", e => { e.preventDefault(); });
  t.raiz.addEventListener("drop", e => { e.preventDefault(); if (e.dataTransfer.files.length) subirArchivos(p, e.dataTransfer.files); });
  tarjetas[p.id] = t;
  return t.raiz;
}

function pintarImpresora(p) {
  const t = tarjetas[p.id], e = ESTADO[p.id] || { estado: "buscando" };
  const activa = e.estado === "imprimiendo" || e.estado === "pausada";
  t.pastilla.className = "pastilla " + e.estado;
  t.pastilla.textContent = ETIQUETAS[e.estado] || e.estado;
  t.mensaje.textContent = e.mensaje || "";
  t.mensaje.hidden = !e.mensaje;
  t.trabajo.hidden = !activa;
  t.trabajo.classList.toggle("pausada", e.estado === "pausada");
  if (activa) {
    t.archivo.textContent = e.archivo || "";
    t.barra.style.width = Math.max(0, Math.min(100, e.progreso || 0)) + "%";
    const d = [`${Math.round(e.progreso || 0)} %`];
    if (e.transcurrido) d.push("lleva " + duracion(e.transcurrido));
    if (e.falta) d.push("faltan " + duracion(e.falta));
    if (e.capa && e.capas) d.push(`capa ${e.capa} de ${e.capas}`);
    t.datos.replaceChildren(...d.map(x => h("span", {}, x)));
  }
  for (const [nodo, v, o] of [[t.pico, e.pico, e.pico_obj], [t.cama, e.cama, e.cama_obj]]) {
    $(".valor", nodo).replaceChildren(grados(v) + " °", h("small", {}, o ? ` / ${Math.round(o)} °` : " · apagado"));
    nodo.disabled = activa || !e.conectada;
    nodo.title = activa ? "Mientras imprime, las temperaturas se cambian desde la impresora" : "Cambiar temperatura";
  }
  t.pausar.hidden = t.cancelar.hidden = !activa;
  t.pausar.textContent = e.estado === "pausada" ? "Seguir" : "Pausar";
  t.subir.disabled = t.verArchivos.disabled = !e.conectada;
}

async function cargarEstado() {
  try {
    ESTADO = await api("estado");
    CONFIG.impresoras.forEach(pintarImpresora);
  } catch { /* se reintenta */ }
  setTimeout(cargarEstado, 2500);
}

async function controlar(p, ord) {
  const textos = { pausar: `¿Pausar ${p.nombre}?`, seguir: `¿Seguir imprimiendo en ${p.nombre}?`,
    cancelar: `¿Cancelar la impresión de ${p.nombre}? No se puede retomar.` };
  if (!await confirmar(textos[ord], null, ord === "cancelar" ? "Cancelar impresión" : "Sí")) return;
  await orden("control", { impresora: p.id, orden: ord });
}

async function cambiarTemp(p, cual) {
  const input = h("input", { type: "number", min: 0, max: cual === "pico" ? 300 : 120, value: cual === "pico" ? 200 : 60, style: "width:110px" });
  const nodo = h("label", {}, "Grados (0 apaga): ", input);
  if (!await confirmar(`Temperatura ${cual === "pico" ? "del pico" : "de la cama"} de ${p.nombre}`, nodo, "Poner")) return;
  await orden("temperatura", { impresora: p.id, cual, grados: input.value });
}

async function alternarArchivos(t, p) {
  t.abiertos = !t.abiertos;
  t.panel.hidden = !t.abiertos;
  t.verArchivos.textContent = t.abiertos ? "Cerrar archivos" : "Archivos";
  if (t.abiertos) await cargarArchivos(t, p);
}

async function cargarArchivos(t, p) {
  t.listaNodo.replaceChildren(h("p", { class: "chico" }, "Buscando archivos…"));
  try {
    t.lista = await api("archivos?" + qs({ impresora: p.id }));
    pintarArchivos(t, p);
  } catch (e) {
    t.listaNodo.replaceChildren(h("p", { class: "mensaje" }, e.message));
  }
}

function pintarArchivos(t, p) {
  const filas = t.lista.filter(f => !t.filtro || f.ruta.toLowerCase().includes(t.filtro));
  if (!filas.length) return t.listaNodo.replaceChildren(h("p", { class: "chico" }, t.lista.length ? "Ningún archivo con ese nombre." : "No hay archivos."));
  const hermanas = CONFIG.impresoras.filter(o => o.id !== p.id && p.modelo && (o.modelo || "").toLowerCase() === p.modelo.toLowerCase());
  t.listaNodo.replaceChildren(...filas.slice(0, 300).map(f => {
    const acciones = h("div", { class: "acciones" },
      h("button", { class: "boton mini principal", onclick: () => imprimirArchivo(p, f.ruta) }, "Imprimir"),
      h("a", { class: "boton mini", href: "/api/bajar?" + qs({ impresora: p.id, archivo: f.ruta }), download: f.nombre }, "Bajar"),
      h("button", { class: "boton mini", onclick: () => renombrarArchivo(t, p, f) }, "Renombrar"),
      hermanas.length ? h("button", { class: "boton mini", onclick: () => copiarArchivo(t, p, f, hermanas) }, "Copiar o mover") : null,
      h("button", { class: "boton mini peligro", onclick: () => borrarArchivo(t, p, f) }, "Borrar"));
    return h("div", { class: "fila" }, h("div", { class: "nombre" }, f.ruta, h("small", {}, [tamano(f.tamano), fecha(f.fecha)].filter(Boolean).join(" · "))), acciones);
  }));
}

async function imprimirArchivo(p, ruta) {
  const r = p.cfs ? elegirRanura() : null;
  if (!await confirmar(`¿Imprimir ${ruta.split("/").pop()} en ${p.nombre}? Revisá que la cama esté libre.`, r && r.nodo, "Imprimir")) return;
  await orden("imprimir", { impresora: p.id, archivo: ruta, ranura: r ? r.valor() : "" });
}

async function renombrarArchivo(t, p, f) {
  const input = h("input", { value: f.nombre.replace(/\.[^.]+$/, ""), style: "width:100%" });
  if (!await confirmar("Nombre nuevo", input, "Renombrar")) return;
  if (await orden("renombrar", { impresora: p.id, archivo: f.ruta, nuevo: input.value })) cargarArchivos(t, p);
}

async function borrarArchivo(t, p, f) {
  if (!await confirmar(`¿Borrar ${f.nombre} de ${p.nombre}? No se puede deshacer.`, null, "Borrar")) return;
  if (await orden("borrar", { impresora: p.id, archivo: f.ruta })) cargarArchivos(t, p);
}

async function copiarArchivo(t, p, f, hermanas) {
  const sel = h("select", {}, ...hermanas.map(o => h("option", { value: o.id }, o.nombre)));
  const mover = h("input", { type: "checkbox" });
  const nodo = h("div", {}, h("label", {}, "A: ", sel), h("label", {}, mover, "Moverlo (lo borra de " + p.nombre + ")"));
  if (!await confirmar(`Copiar ${f.nombre}`, nodo, "Copiar")) return;
  const accion = mover.checked ? "mover" : "copiar";
  avisar(`${mover.checked ? "Moviendo" : "Copiando"} ${f.nombre}…`);
  try {
    const j = await api(accion + "?" + qs({ de: p.id, a: sel.value, archivo: f.ruta }), { method: "POST" });
    avisar(j.texto);
  } catch (e) {
    if (/ya hay un/.test(e.message) && await confirmar(e.message + ". ¿Reemplazarlo?", null, "Reemplazar")) {
      await orden(accion, { de: p.id, a: sel.value, archivo: f.ruta, reemplazar: 1 });
    } else avisar(e.message, true);
  }
  if (mover.checked) cargarArchivos(t, p);
}

async function subirArchivos(p, archivos) {
  for (const a of archivos) {
    avisar(`Subiendo ${a.name} a ${p.nombre}…`);
    await orden("subir", { impresora: p.id, nombre: a.name }, a);
  }
  const t = tarjetas[p.id];
  if (t.abiertos) cargarArchivos(t, p);
}

// ---------------- bandeja ----------------
const ES_GCODE = /\.(gcode|gco|g|bgcode)$/i, ES_MODELO = /\.(3mf|stl|obj|step|stp|amf)$/i;

async function cargarBandeja() {
  let lista = [];
  try { lista = await api("bandeja"); } catch (e) { return avisar(e.message, true); }
  const cuenta = $("#cuenta-bandeja");
  cuenta.hidden = !lista.length; cuenta.textContent = lista.length;
  $("#bandeja-vacia").hidden = !!lista.length;
  $("#lista-bandeja").replaceChildren(...lista.map(f => {
    const sel = h("select", {}, ...CONFIG.impresoras.map(p => h("option", { value: p.id }, p.nombre)));
    const imp = h("input", { type: "checkbox" });
    return h("div", { class: "fila" },
      h("div", { class: "nombre" }, f.nombre, h("small", {}, [tamano(f.tamano), fecha(f.fecha)].join(" · "))),
      h("div", { class: "acciones" }, sel, h("label", { class: "chico" }, imp, " imprimir"),
        h("button", { class: "boton mini principal", onclick: () => enviar(f, sel.value, imp.checked) }, "Enviar"),
        h("a", { class: "boton mini", href: "/api/bajar?" + qs({ impresora: "bandeja", archivo: f.nombre }), download: f.nombre }, "Bajar"),
        h("button", { class: "boton mini peligro", onclick: async () => {
          if (await confirmar(`¿Borrar ${f.nombre} de la bandeja?`, null, "Borrar") && await orden("borrar", { impresora: "bandeja", archivo: f.nombre })) cargarBandeja();
        } }, "Borrar")));
  }));
}

async function enviar(f, pid, yImprimir) {
  const p = CONFIG.impresoras.find(x => x.id === pid);
  let ranura = "";
  if (yImprimir) {
    const r = p.cfs ? elegirRanura() : null;
    if (!await confirmar(`¿Mandar ${f.nombre} a ${p.nombre} y empezar a imprimir? Revisá que la cama esté libre.`, r && r.nodo, "Imprimir")) return;
    ranura = r ? r.valor() : "";
  }
  avisar(`Enviando ${f.nombre} a ${p.nombre}…`);
  await orden("enviar", { impresora: pid, archivo: f.nombre, imprimir: yImprimir ? 1 : 0, ranura });
}

async function recibirArchivos(archivos) {
  for (const a of archivos) {
    if (ES_GCODE.test(a.name)) {
      await orden("subir", { impresora: "bandeja", nombre: a.name }, a);
    } else if (ES_MODELO.test(a.name)) {
      const j = await orden("laminar", { nombre: a.name }, a);
      if (j && j.trabajo) seguirLaminado(j.trabajo, a.name);
    } else avisar(`${a.name}: no es un gcode ni un modelo`, true);
  }
  cargarBandeja();
}

function seguirLaminado(trabajo, nombre) {
  const caja = h("div", { class: "laminado" }, `Laminando ${nombre}…`);
  $("#laminados").prepend(caja);
  const mirar = async () => {
    let e;
    try { e = await api("laminar?" + qs({ trabajo })); } catch { return setTimeout(mirar, 3000); }
    if (e.estado === "laminando") return setTimeout(mirar, 2000);
    caja.className = "laminado " + e.estado;
    caja.textContent = e.estado === "listo" ? `Listo: ${nombre} → ${e.archivos.join(", ")}` : `No se pudo laminar ${nombre}: ${e.mensaje || e.estado}`;
    cargarBandeja();
  };
  mirar();
}

const soltar = $("#soltar");
$("#boton-elegir").addEventListener("click", () => $("#elegir-bandeja").click());
$("#elegir-bandeja").addEventListener("change", e => { recibirArchivos(e.target.files); e.target.value = ""; });
soltar.addEventListener("dragover", e => { e.preventDefault(); soltar.classList.add("encima"); });
soltar.addEventListener("dragleave", () => soltar.classList.remove("encima"));
soltar.addEventListener("drop", e => { e.preventDefault(); soltar.classList.remove("encima"); recibirArchivos(e.dataTransfer.files); });

// ---------------- cámaras ----------------
let relojCamaras = null;
function pintarCamaras(activa) {
  clearInterval(relojCamaras);
  const grilla = $("#grilla-camaras");
  if (!activa) { grilla.querySelectorAll("img").forEach(i => i.removeAttribute("src")); return; }
  $("#sin-camaras").hidden = !!CONFIG.camaras.length;
  grilla.replaceChildren(...CONFIG.camaras.map(c => {
    const img = h("img", { alt: c.nombre });
    const imp = CONFIG.impresoras.find(p => p.id === c.impresora);
    const enVivo = h("button", { class: "boton mini", hidden: !c.video, onclick: () => {
      const vivo = img.dataset.vivo !== "1";
      img.dataset.vivo = vivo ? "1" : "";
      enVivo.textContent = vivo ? "Ver foto" : "En vivo";
      img.src = vivo ? `/api/camara/${c.id}/video` : `/api/camara/${c.id}/foto?t=${Date.now()}`;
    } }, "En vivo");
    img.dataset.id = c.id;
    if (!c.foto && c.video) { img.dataset.vivo = "1"; img.src = `/api/camara/${c.id}/video`; enVivo.hidden = true; }
    return h("article", { class: "tarjeta camara" },
      h("div", { class: "cabeza" }, h("div", {}, h("h3", {}, c.nombre), h("div", { class: "modelo" }, imp ? "Mira a " + imp.nombre : "Sin impresora asignada")), enVivo),
      img);
  }));
  const refrescar = () => grilla.querySelectorAll("img").forEach(i => {
    const c = CONFIG.camaras.find(x => x.id === i.dataset.id);
    if (c && c.foto && i.dataset.vivo !== "1") i.src = `/api/camara/${c.id}/foto?t=${Date.now()}`;
  });
  refrescar();
  relojCamaras = setInterval(refrescar, 3000);
}
function fotosEnTarjetas() {
  for (const p of CONFIG.impresoras) {
    const t = tarjetas[p.id], c = CONFIG.camaras.find(x => x.id === p.camara);
    if (t.foto && c && c.foto && !$("#vista-impresoras").hidden) t.foto.src = `/api/camara/${c.id}/foto?t=${Date.now()}`;
  }
}

// ---------------- pedidos ----------------
let TABLERO = { rev: 0, columnas: [], tarjetas: [] };
let editando = null;

async function cargarPedidos() {
  try { TABLERO = await api("pedidos"); } catch (e) { return avisar(e.message, true); }
  pintarTablero();
}
async function guardarTablero() {
  try {
    TABLERO = await api("pedidos", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(TABLERO) });
  } catch (e) { avisar(e.message, true); await cargarPedidos(); }
  pintarTablero();
}
function claseEntrega(f) {
  if (!f) return "";
  const dias = (new Date(f + "T23:59") - new Date()) / 86400000;
  return dias < 0 ? "tarde" : dias < 2 ? "pronto" : "";
}
function pintarTablero() {
  const filtro = $("#buscar-pedido").value.toLowerCase();
  const pasa = t => !filtro || [t.cliente, t.producto, t.notas, t.color, t.contacto].join(" ").toLowerCase().includes(filtro);
  $("#tablero").replaceChildren(...TABLERO.columnas.map(col => {
    const mias = TABLERO.tarjetas.filter(t => t.columna === col && pasa(t));
    const caja = h("div", { class: "columna" }, h("h3", {}, col, h("span", {}, mias.length)),
      ...mias.map(t => {
        const imp = CONFIG.impresoras.find(p => p.id === t.impresora);
        return h("div", { class: "pedido", draggable: "true", ondragstart: e => e.dataTransfer.setData("text/plain", t.id), onclick: () => abrirPedido(t) },
          h("div", { class: "producto" }, (t.cantidad > 1 ? t.cantidad + " × " : "") + (t.producto || "Sin producto")),
          t.cliente ? h("div", { class: "detalle" }, t.cliente) : null,
          t.color ? h("div", { class: "detalle" }, t.color) : null,
          imp ? h("div", { class: "detalle" }, "En " + imp.nombre) : null,
          t.entrega ? h("span", { class: "entrega " + claseEntrega(t.entrega) }, "Entrega " + new Date(t.entrega + "T12:00").toLocaleDateString("es", { day: "numeric", month: "short" })) : null);
      }));
    caja.addEventListener("dragover", e => { e.preventDefault(); caja.classList.add("encima"); });
    caja.addEventListener("dragleave", () => caja.classList.remove("encima"));
    caja.addEventListener("drop", e => {
      e.preventDefault(); caja.classList.remove("encima");
      const t = TABLERO.tarjetas.find(x => x.id === e.dataTransfer.getData("text/plain"));
      if (t && t.columna !== col) { t.columna = col; guardarTablero(); }
    });
    return caja;
  }));
}
function abrirPedido(t) {
  editando = t;
  const f = $("#form-pedido");
  $("#titulo-pedido").textContent = t ? "Editar pedido" : "Nuevo pedido";
  f.columna.replaceChildren(...TABLERO.columnas.map(c => h("option", { value: c }, c)));
  f.impresora.replaceChildren(h("option", { value: "" }, "Ninguna"), ...CONFIG.impresoras.map(p => h("option", { value: p.id }, p.nombre)));
  const d = t || { cantidad: 1, columna: TABLERO.columnas[0] };
  for (const k of ["producto", "cantidad", "cliente", "contacto", "color", "entrega", "precio", "columna", "impresora", "notas"]) f[k].value = d[k] ?? "";
  $("#borrar-pedido").hidden = !t;
  $("#dialogo-pedido").showModal();
}
$("#nuevo-pedido").addEventListener("click", () => abrirPedido(null));
$("#buscar-pedido").addEventListener("input", pintarTablero);
$("#dialogo-pedido").addEventListener("close", () => {
  if ($("#dialogo-pedido").returnValue !== "guardar") return;
  const f = $("#form-pedido"), datos = {};
  for (const k of ["producto", "cliente", "contacto", "color", "entrega", "precio", "columna", "impresora", "notas"]) datos[k] = f[k].value.trim();
  datos.cantidad = Math.max(1, parseInt(f.cantidad.value) || 1);
  if (editando) Object.assign(editando, datos);
  else TABLERO.tarjetas.push({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), creado: new Date().toISOString(), ...datos });
  guardarTablero();
});
$("#borrar-pedido").addEventListener("click", async () => {
  $("#dialogo-pedido").close();
  if (!await confirmar(`¿Borrar el pedido "${editando.producto}"?`, null, "Borrar")) return;
  TABLERO.tarjetas = TABLERO.tarjetas.filter(t => t !== editando);
  guardarTablero();
});

// ---------------- arranque ----------------
(async function () {
  try { CONFIG = await api("config"); } catch (e) { return avisar("No pude leer la configuración: " + e.message, true); }
  if (CONFIG.usuario) { $("#usuario").hidden = false; $("#nombre-usuario").textContent = CONFIG.usuario; }
  $("#sin-impresoras").hidden = !!CONFIG.impresoras.length;
  $("#grilla-impresoras").replaceChildren(...CONFIG.impresoras.map(crearTarjeta));
  CONFIG.impresoras.forEach(pintarImpresora);
  $("#laminador-info").textContent = CONFIG.laminador
    ? `Laminador encontrado: ${CONFIG.laminador}. Para Orca, lo más seguro es un proyecto .3mf guardado con la impresora, el filamento y el proceso elegidos.`
    : "No encontré Orca ni PrusaSlicer en esta compu: poné la ruta en laminador.programa de config.json para laminar desde acá.";
  const base = location.origin;
  $("#direcciones-octoprint").replaceChildren(
    h("li", {}, h("strong", {}, "Bandeja: "), h("code", {}, `${base}/octoprint/bandeja/`)),
    ...CONFIG.impresoras.map(p => h("li", {}, h("strong", {}, p.nombre + ": "), h("code", {}, `${base}/octoprint/${p.id}/`))));
  $("#nota-clave-api").textContent = CONFIG.red
    ? "Con --red el laminador tiene que mandar la clave API que pusiste en clave_api de config.json."
    : "En el campo de clave API del laminador podés poner cualquier cosa, salvo que hayas puesto clave_api en config.json.";
  cargarEstado();
  cargarBandeja();
  setInterval(fotosEnTarjetas, 5000);
  fotosEnTarjetas();
  const inicial = location.hash.slice(1);
  mostrar(["impresoras", "bandeja", "camaras", "pedidos"].includes(inicial) ? inicial : "impresoras");
})();
