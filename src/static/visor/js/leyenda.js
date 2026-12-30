// Leyenda del mapa: símbolo de cada capa visible, cantidades, sumas de indicadores (ej. Forestación: área
// plantada y plantines), proyectos por tipo y, si se pide, una tabla de **sumas por municipio** agrupable (por
// provincia, por región o en grupos propios con nombre editable) con subtotales. Se reparte en 1 a 4 **columnas**
// para que una leyenda larga (ej. 32 municipios) quepa en la imagen sin barra de desplazamiento.
// Qué muestra se elige en «Configurar» y se recuerda en este navegador. El mismo modelo se dibuja en el panel y en
// la imagen exportada (exportar.js).

import { emitir, estado, on, parametrosMapa } from "./estado.js";
import { get } from "./api.js";
import { infoCapas, proyectosEnPantalla } from "./capas.js";
import { getMapa } from "./mapa.js";
import { rellenosActivos } from "./relleno-filtro.js";
import { svgPunto } from "./simbolos.js";
import { aviso, esc, nodo, panel } from "./ui.js";

const CLAVE = "visor.leyenda";
const PROYECTOS = "__proyectos"; // medida «cantidad de proyectos» en la tabla por municipio
const FABRICA = { visible: true, titulo: "Leyenda", cantidades: true, formas: true, indicadores: true, tipos: false,
                  limites: true, filtros: true, soloPantalla: false, ocultas: [], columnas: 1,
                  contarFormas: true, marcarMetas: true,
                  sumasOcultas: [], porMunicipio: false, medidasOcultas: [], agrupar: "ninguno", subtotales: true, orden: "nombre",
                  grupos: [], letras: {} };
// Tamaño de letra (px) por zona de la leyenda: en pantalla y en la imagen exportada.
export const LETRAS = [
  ["titulo", "Título de la leyenda", 15], ["capas", "Nombres de capas", 13], ["textos", "Símbolos y sumas", 12],
  ["tabla", "Tabla por municipio", 11], ["notas", "Notas", 11],
];
const letrasDe = (o) => Object.fromEntries(LETRAS.map(([k, , px]) => [k, Number(o.letras?.[k]) || px]));
let opciones = leer();
let resumen = null; // respuesta de /visor/api/resumen/ por unidad
let control = null;
let pedido = 0;

function leer() {
  try {
    const guardadas = JSON.parse(localStorage.getItem(CLAVE)) || {};
    return { ...FABRICA, ...guardadas, grupos: guardadas.grupos || [], letras: { ...(guardadas.letras || {}) } };
  } catch {
    return { ...FABRICA, grupos: [] };
  }
}
function guardar() {
  try {
    localStorage.setItem(CLAVE, JSON.stringify(opciones));
  } catch {
    // almacenamiento bloqueado: vale para esta sesión
  }
}

export const num = (v) => Number(v).toLocaleString("es-BO", { maximumFractionDigits: 2 });
const plural = (n, uno, varios) => `${num(n)} ${n === 1 ? uno : varios}`;
const sinTildes = (t) => String(t).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const porNombre = (a, b) => a.localeCompare(b, "es");

// ---------------------------------------------------------------- datos

export async function recargarResumen() {
  const parametros = parametrosMapa();
  if (opciones.soloPantalla) parametros.ids = [...proyectosEnPantalla()].join(",") || "0";
  if (opciones.porMunicipio) parametros.detalle = 1;
  const este = ++pedido;
  try {
    const datos = await get("resumen/", parametros);
    if (este !== pedido) return; // llegó una respuesta más nueva
    resumen = Object.fromEntries(datos.unidades.map((u) => [u.id, u]));
    dibujar();
  } catch (error) {
    aviso(`No se pudo calcular la leyenda: ${error.message}`, "error");
  }
}

// Texto de los filtros activos (ej. «Gestión: 2026 · Municipio: Pojo»), para saber qué muestra el mapa.
export function describirFiltros() {
  const c = estado.config;
  const nombres = (lista, valor) => String(valor).split(",").map((id) => lista.find((x) => String(x.id) === id)?.nombre)
    .filter(Boolean).join(", ");
  const partes = [
    ["Unidad", c.unidades, estado.filtros.unidad], ["Programa", c.programas, estado.filtros.programa],
    ["Estado", c.estados, estado.filtros.estado], ["Región", c.regiones, estado.filtros.region],
    ["Provincia", c.provincias, estado.filtros.provincia], ["Municipio", c.municipios, estado.filtros.municipio],
    ["Gestión", c.gestiones, estado.filtros.gestion],
  ].filter(([, , v]) => v).map(([t, lista, v]) => `${t}: ${nombres(lista, v) || v}`);
  if (estado.filtros.q) partes.push(`Texto: «${estado.filtros.q}»`);
  return partes.join(" · ");
}

// ---------------------------------------------------------------- sumas por municipio

const municipio = (id) => estado.config.municipios.find((m) => m.id === id);

// Grupo de un municipio según «Agrupar»: { clave, titulo, orden }.
function grupoDe(id) {
  const m = municipio(id);
  if (opciones.agrupar === "provincia" || opciones.agrupar === "region") {
    const lista = opciones.agrupar === "provincia" ? estado.config.provincias : estado.config.regiones;
    const g = m && lista.find((x) => x.id === m[opciones.agrupar]);
    return g ? { clave: `${opciones.agrupar}:${g.id}`, titulo: g.nombre, orden: g.nombre } : { clave: "otros", titulo: "Sin dato", orden: "￿" };
  }
  if (opciones.agrupar === "propios") {
    const i = opciones.grupos.findIndex((g) => g.municipios.includes(id));
    if (i >= 0) return { clave: `g:${i}`, titulo: opciones.grupos[i].nombre || `Grupo ${i + 1}`, orden: i };
    return { clave: "otros", titulo: "Otros municipios", orden: Infinity };
  }
  return { clave: "todos", titulo: null, orden: 0 };
}

// Nombres más cortos para la leyenda (el del catálogo de indicadores no cambia).
const NOMBRES_CORTOS = { "area plantada": "Área" };
const nombreCorto = (nombre) => NOMBRES_CORTOS[sinTildes(nombre)] || nombre;

// «Área (ha)», «Plantines» (sin repetir la unidad si el nombre ya la dice).
function encabezado(nombre, unidadMedida) {
  nombre = nombreCorto(nombre);
  const conUnidad = unidadMedida && !sinTildes(nombre).includes(sinTildes(unidadMedida));
  return conUnidad ? `${nombre} (${unidadMedida})` : nombre;
}

// Tabla de una capa: { columnas: [{ titulo, meta }], bloques: [{ titulo, subtotal, filas: [{ nombre, valores }] }], meta, repetidos }
function tablaPorMunicipio(r) {
  if (!r?.detalle?.length) return null;
  const ocultas = new Set(opciones.medidasOcultas);
  const medidas = [];
  if (!ocultas.has(PROYECTOS)) medidas.push({ clave: PROYECTOS, titulo: "Proyectos", meta: false });
  r.indicadores.filter((i) => !ocultas.has(i.nombre))
    .forEach((i) => medidas.push({ clave: i.nombre, titulo: encabezado(i.nombre, i.unidad), meta: false }));
  if (!medidas.length) return null;

  const valoresDe = (proyectos) => medidas.map((m) => (m.clave === PROYECTOS ? proyectos.length
    : proyectos.reduce((suma, d) => suma + (d.valores[m.clave]?.[0] || 0), 0)));
  const porMunicipio = new Map(); // id -> proyectos
  r.detalle.forEach((d) => {
    medidas.forEach((m) => { if (d.valores[m.clave]?.[1]) m.meta = true; });
    (d.municipios.length ? d.municipios : [0]).forEach((id) => {
      if (!porMunicipio.has(id)) porMunicipio.set(id, []);
      porMunicipio.get(id).push(d);
    });
  });
  const bloques = new Map();
  porMunicipio.forEach((proyectos, id) => {
    const g = id ? grupoDe(id) : { clave: "otros", titulo: opciones.agrupar === "ninguno" ? null : "Sin municipio", orden: Infinity };
    if (!bloques.has(g.clave)) bloques.set(g.clave, { ...g, filas: [], proyectos: new Set() });
    const b = bloques.get(g.clave);
    b.filas.push({ nombre: id ? municipio(id)?.nombre || `Municipio ${id}` : "Sin municipio", valores: valoresDe(proyectos) });
    proyectos.forEach((d) => b.proyectos.add(d));
  });
  const lista = [...bloques.values()].sort((a, b) => (typeof a.orden === "string" && typeof b.orden === "string"
    ? porNombre(a.orden, b.orden) : a.orden - b.orden));
  lista.forEach((b) => {
    b.filas.sort(opciones.orden === "valor" ? (x, y) => y.valores[0] - x.valores[0] || porNombre(x.nombre, y.nombre)
      : (x, y) => porNombre(x.nombre, y.nombre));
    // Subtotal sin repetir proyectos de varios municipios del mismo grupo.
    b.subtotal = b.titulo && opciones.subtotales ? valoresDe([...b.proyectos]) : null;
  });
  return {
    columnas: medidas.map((m) => ({ titulo: m.titulo + (m.meta && opciones.marcarMetas ? "*" : ""), meta: m.meta })),
    bloques: lista.map(({ titulo, subtotal, filas }) => ({ titulo, subtotal, filas })),
    meta: medidas.some((m) => m.meta),
    repetidos: r.detalle.some((d) => d.municipios.length > 1),
  };
}

// ---------------------------------------------------------------- modelo

// Modelo: { titulo, columnas, nota, grupos: [{ titulo, simbolo, subtitulo, simbolos: [{ simbolo, texto }], datos: [texto], tabla }] }
export function modeloLeyenda() {
  const { proyectos, limites, licencias } = infoCapas();
  const ocultas = new Set(opciones.ocultas);
  const grupos = [];
  const notas = [];
  let meta = false;
  let repetidos = false;
  proyectos.filter((p) => p.visible && !ocultas.has(`p:${p.id}`)).forEach((p) => {
    const r = resumen?.[p.id];
    if (!r && !p.cantidad) return; // capa sin nada con estos filtros
    const g = r?.geometrias || {};
    const simbolos = [];
    const punto = { tipo: "punto", color: p.color, unidad: p.nombre };
    if (opciones.formas && r) {
      const cuenta = (n) => (opciones.contarFormas ? ` (${num(n)})` : "");
      if (g.Point) simbolos.push({ simbolo: punto, texto: `Puntos${cuenta(g.Point)}` });
      if (g.Polygon) simbolos.push({ simbolo: { tipo: "area", color: p.color, relleno: p.relleno }, texto: `Áreas${cuenta(g.Polygon)}` });
      if (g.LineString) simbolos.push({ simbolo: { tipo: "linea", color: p.color, grosor: 3 }, texto: `Líneas${cuenta(g.LineString)}` });
    }
    const datos = [];
    if (opciones.indicadores && r) {
      const sumasOcultas = new Set(opciones.sumasOcultas);
      r.indicadores.filter((i) => !sumasOcultas.has(i.nombre)).forEach((i) => datos.push(`${encabezado(i.nombre, i.unidad)}: ${num(i.valor)}${i.incluye_metas && opciones.marcarMetas ? " (meta)" : ""}`));
    }
    // Por tipo: solo si la unidad usa tipos (si todos son «Sin tipo» no aporta nada).
    if (opciones.tipos && r && r.tipos.some((t) => t.nombre !== "Sin tipo")) r.tipos.forEach((t) => datos.push(`${t.nombre}: ${num(t.cantidad)}`));
    let subtitulo = "";
    if (opciones.cantidades && r) {
      subtitulo = plural(r.proyectos, "proyecto", "proyectos");
      // «sin ubicación» es un aviso de datos por completar, como «(meta)»: va con la misma casilla.
      if (r.incompletos && opciones.marcarMetas) subtitulo += ` (${num(r.incompletos)} sin ubicación o sin datos)`;
      else if (r.sin_ubicacion && opciones.marcarMetas) subtitulo += ` (${num(r.sin_ubicacion)} sin ubicación)`;
    }
    const tabla = opciones.porMunicipio ? tablaPorMunicipio(r) : null;
    meta ||= Boolean(tabla?.meta);
    repetidos ||= Boolean(tabla?.repetidos);
    grupos.push({ titulo: p.nombre, simbolo: punto, subtitulo, simbolos, datos, tabla });
  });
  // Licencias (D46): un símbolo por tipo de licencia, con el ícono de Fiscalización.
  if (licencias?.visible && licencias.cantidad && !ocultas.has("licencias")) {
    grupos.push({ titulo: licencias.nombre, simbolo: { tipo: "punto", color: licencias.tipos[0]?.color || "#888", unidad: "Fiscalización" },
                  subtitulo: opciones.cantidades ? plural(licencias.cantidad, "AOP con licencia", "AOP con licencia") : "",
                  datos: [], tabla: null,
                  simbolos: licencias.tipos.map((t) => ({ simbolo: { tipo: "punto", color: t.color, unidad: "Fiscalización" },
                                                          texto: opciones.contarFormas ? `${t.nombre} (${num(t.cantidad)})` : t.nombre })) });
  }
  if (opciones.limites) {
    const visibles = limites.filter((l) => l.visible && !ocultas.has(`l:${l.id}`));
    const simbolos = [
      ...visibles.map((l) => ({
        simbolo: { tipo: l.relleno ? "area" : "linea", color: l.color, relleno: l.relleno, grosor: Math.min(l.grosor, 4), guiones: l.guiones },
        texto: l.nombre })),
      // Rellenos transparentes de municipios (con proyecto / con lo filtrado), si están encendidos.
      ...rellenosActivos().map((r) => ({ simbolo: { tipo: "area", color: r.color, relleno: true }, texto: r.nombre })),
    ];
    if (simbolos.length) grupos.push({ titulo: "Límites", subtitulo: "", datos: [], simbolos });
  }
  if (meta && opciones.marcarMetas) notas.push("* Incluye metas de proyectos sin seguimiento.");
  if (repetidos) notas.push("Un proyecto de varios municipios suma en cada uno; los subtotales no lo repiten.");
  if (opciones.filtros && describirFiltros()) notas.push(describirFiltros());
  if (opciones.soloPantalla) notas.push("Cantidades de lo que se ve en pantalla.");
  return { titulo: opciones.titulo, columnas: Number(opciones.columnas) || 1, grupos, nota: notas.join(" — "),
           letras: letrasDe(opciones) };
}

// ---------------------------------------------------------------- panel en el mapa

export function htmlSimbolo(s) {
  if (s.tipo === "punto") return `<span class="ley-simbolo">${svgPunto(s.color, s.unidad, { tamano: 18 })}</span>`;
  if (s.tipo === "area") {
    return `<span class="ley-simbolo ley-area" style="border-color:${s.color};background:${s.relleno === false ? "transparent" : `${s.color}55`}"></span>`;
  }
  return `<span class="ley-simbolo ley-linea"><span style="border-top:${s.grosor || 2}px ${s.guiones ? "dashed" : "solid"} ${s.color}"></span></span>`;
}

function htmlTabla(t) {
  const fila = (clase, nombre, valores) => `<div class="ley-tfila ${clase}"><span>${esc(nombre)}</span>${valores.map((v) => `<span>${esc(v)}</span>`).join("")}</div>`;
  return `<div class="ley-tabla" style="--medidas:${t.columnas.length}">
    ${fila("ley-tcab", "Municipio", t.columnas.map((c) => c.titulo))}
    ${t.bloques.map((b) => `${b.titulo ? fila("ley-tgrupo", b.titulo, b.subtotal ? b.subtotal.map(num) : t.columnas.map(() => "")) : ""}
      ${b.filas.map((f) => fila("", f.nombre, f.valores.map(num))).join("")}`).join("")}
  </div>`;
}

function dibujar() {
  const caja = control?.getContainer();
  if (!caja) return;
  caja.hidden = !opciones.visible;
  if (!opciones.visible) return;
  const m = modeloLeyenda();
  caja.style.setProperty("--columnas", m.columnas);
  Object.entries(m.letras).forEach(([k, px]) => caja.style.setProperty(`--ley-${k}`, `${px}px`));
  // Letras más grandes: la leyenda puede ser más ancha.
  caja.style.setProperty("--ley-ancho", Math.max(1, m.letras.textos / 12, m.letras.tabla / 11).toFixed(2));
  caja.classList.toggle("con-tablas", m.grupos.some((g) => g.tabla));
  caja.innerHTML = `
    <header><strong>${esc(m.titulo)}</strong>
      <span><button type="button" class="boton-icono" data-configurar title="Elegir qué muestra la leyenda"><i class="bi bi-gear"></i></button>
      <button type="button" class="boton-icono" data-plegar title="${opciones.plegada ? "Desplegar" : "Plegar"}"><i class="bi bi-chevron-${opciones.plegada ? "up" : "down"}"></i></button></span>
    </header>
    <div class="ley-cuerpo" ${opciones.plegada ? "hidden" : ""}>
      <div class="ley-columnas">
      ${m.grupos.map((g) => `<section>
        <div class="ley-grupo">${g.simbolo && !g.simbolos.length ? htmlSimbolo(g.simbolo) : ""}<strong>${esc(g.titulo)}</strong>
          ${g.subtitulo ? `<span class="tenue">${esc(g.subtitulo)}</span>` : ""}</div>
        ${g.simbolos.map((s) => `<div class="ley-fila">${htmlSimbolo(s.simbolo)}<span>${esc(s.texto)}</span></div>`).join("")}
        ${g.datos.map((d) => `<div class="ley-dato">${esc(d)}</div>`).join("")}
        ${g.tabla ? htmlTabla(g.tabla) : ""}
      </section>`).join("") || '<p class="tenue">No hay capas visibles.</p>'}
      </div>
      ${m.nota ? `<p class="ley-nota">${esc(m.nota)}</p>` : ""}
    </div>`;
  caja.querySelector("[data-configurar]").addEventListener("click", configurar);
  caja.querySelector("[data-plegar]").addEventListener("click", () => {
    opciones.plegada = !opciones.plegada;
    guardar();
    dibujar();
  });
}

export const leyendaVisible = () => opciones.visible;
export function alternarLeyenda() {
  opciones.visible = !opciones.visible;
  guardar();
  dibujar();
  emitir("vista");
}

// ---------------------------------------------------------------- configurar

// Grupos propios: nombre editable y los municipios de cada uno (un municipio está en un solo grupo).
function editorGrupos(contenedor, alCambiar) {
  const municipios = [...estado.config.municipios].sort((a, b) => porNombre(a.nombre, b.nombre));
  const conDatos = new Set(Object.values(resumen || {}).flatMap((u) => (u.detalle || []).flatMap((d) => d.municipios)));
  const abiertos = new Set();
  const dibujarGrupos = () => {
    contenedor.innerHTML = `${opciones.grupos.map((g, i) => `<div class="grupo-propio" data-i="${i}">
        <div class="grupo-cabecera">
          <input value="${esc(g.nombre)}" placeholder="Nombre del grupo" data-nombre aria-label="Nombre del grupo">
          <button type="button" class="boton secundario" data-abrir>${g.municipios.length} municipio${g.municipios.length === 1 ? "" : "s"}</button>
          <button type="button" class="boton-icono" data-subir title="Subir"><i class="bi bi-arrow-up"></i></button>
          <button type="button" class="boton-icono" data-quitar title="Quitar el grupo"><i class="bi bi-x-lg"></i></button>
        </div>
        ${abiertos.has(i) ? `<div class="grupo-municipios">
          <input type="search" placeholder="Buscar municipio…" data-buscar>
          <div class="grupo-lista">${municipios.map((m) => {
            const otro = opciones.grupos.findIndex((x, j) => j !== i && x.municipios.includes(m.id));
            return `<label class="casilla ${conDatos.has(m.id) ? "" : "tenue"}" data-nombre-municipio="${esc(sinTildes(m.nombre))}">
              <input type="checkbox" value="${m.id}" ${g.municipios.includes(m.id) ? "checked" : ""}> ${esc(m.nombre)}
              ${otro >= 0 ? `<small class="tenue">(en ${esc(opciones.grupos[otro].nombre || `Grupo ${otro + 1}`)})</small>` : ""}</label>`;
          }).join("")}</div>
        </div>` : ""}
      </div>`).join("")}
      <button type="button" class="boton secundario" data-agregar><i class="bi bi-plus-lg"></i> Agregar grupo</button>
      <p class="tenue">Los municipios sin grupo van al final, en «Otros municipios». En gris, los que no tienen datos con los filtros actuales.</p>`;
  };
  contenedor.addEventListener("click", (e) => {
    const i = Number(e.target.closest("[data-i]")?.dataset.i);
    if (e.target.closest("[data-agregar]")) {
      opciones.grupos.push({ nombre: `Grupo ${opciones.grupos.length + 1}`, municipios: [] });
      abiertos.add(opciones.grupos.length - 1);
    } else if (e.target.closest("[data-abrir]")) abiertos.has(i) ? abiertos.delete(i) : abiertos.add(i);
    else if (e.target.closest("[data-quitar]")) {
      opciones.grupos.splice(i, 1);
      abiertos.clear();
    } else if (e.target.closest("[data-subir]") && i > 0) {
      [opciones.grupos[i - 1], opciones.grupos[i]] = [opciones.grupos[i], opciones.grupos[i - 1]];
      abiertos.clear();
    } else return;
    dibujarGrupos();
    alCambiar();
  });
  contenedor.addEventListener("input", (e) => {
    e.stopPropagation(); // no es parte del formulario general
    const i = Number(e.target.closest("[data-i]")?.dataset.i);
    if (e.target.matches("[data-nombre]")) opciones.grupos[i].nombre = e.target.value;
    else if (e.target.matches("[data-buscar]")) {
      const texto = sinTildes(e.target.value.trim());
      e.target.nextElementSibling.querySelectorAll("label").forEach((l) => { l.hidden = !l.dataset.nombreMunicipio.includes(texto); });
      return;
    } else return;
    alCambiar();
  });
  contenedor.addEventListener("change", (e) => {
    e.stopPropagation();
    if (!e.target.matches(".grupo-lista input")) return;
    const i = Number(e.target.closest("[data-i]").dataset.i);
    const id = Number(e.target.value);
    opciones.grupos.forEach((g) => { g.municipios = g.municipios.filter((x) => x !== id); });
    if (e.target.checked) opciones.grupos[i].municipios.push(id);
    const busqueda = contenedor.querySelector(`[data-i="${i}"] [data-buscar]`)?.value || "";
    dibujarGrupos();
    const campo = contenedor.querySelector(`[data-i="${i}"] [data-buscar]`);
    if (campo && busqueda) {
      campo.value = busqueda;
      campo.dispatchEvent(new Event("input", { bubbles: true }));
    }
    alCambiar();
  });
  dibujarGrupos();
}

function configurar() {
  const { proyectos, limites, licencias } = infoCapas();
  const ocultas = new Set(opciones.ocultas);
  const medidasOcultas = new Set(opciones.medidasOcultas);
  const sumasOcultas = new Set(opciones.sumasOcultas);
  const letras = letrasDe(opciones);
  const unidadDe = Object.fromEntries(Object.values(resumen || {}).flatMap((u) => u.indicadores.map((i) => [i.nombre, i.unidad])));
  const indicadores = [...new Set(Object.values(resumen || {}).flatMap((u) => u.indicadores.map((i) => i.nombre)))].sort(porNombre);
  const casilla = (nombre, texto, ayuda = "") => `<label class="casilla" ${ayuda ? `title="${esc(ayuda)}"` : ""}>
    <input type="checkbox" name="${nombre}" ${opciones[nombre] ? "checked" : ""}> ${texto}</label>`;
  const capa = (clave, nombre) => `<label class="casilla"><input type="checkbox" data-capa="${clave}" ${ocultas.has(clave) ? "" : "checked"}> ${esc(nombre)}</label>`;
  const medida = (clave, nombre) => `<label class="casilla"><input type="checkbox" data-medida="${esc(clave)}" ${medidasOcultas.has(clave) ? "" : "checked"}> ${esc(nombre)}</label>`;
  const suma = (nombre) => `<label class="casilla"><input type="checkbox" data-suma="${esc(nombre)}" ${sumasOcultas.has(nombre) ? "" : "checked"}> ${esc(encabezado(nombre, unidadDe[nombre]))}</label>`;
  const elegir = (nombre, lista) => `<select name="${nombre}">${lista.map(([v, t]) => `<option value="${v}" ${String(opciones[nombre]) === String(v) ? "selected" : ""}>${t}</option>`).join("")}</select>`;
  const formulario = nodo(`<form class="formulario configurar-leyenda">
    <label>Título<input name="titulo" maxlength="80" value="${esc(opciones.titulo)}"></label>
    <label>Columnas ${elegir("columnas", [[1, "1 columna"], [2, "2 columnas"], [3, "3 columnas"], [4, "4 columnas"]])}</label>
    <p class="tenue">Con varias columnas una leyenda larga queda baja y ancha: se ve entera en la imagen exportada.</p>
    <fieldset><legend>Qué muestra</legend>
      ${casilla("cantidades", "Cantidad de proyectos")}
      ${casilla("formas", "Símbolos de puntos, áreas y líneas")}
      ${casilla("contarFormas", "… con su cantidad", "«Puntos (244)»; sin esto, solo «Puntos»")}
      ${casilla("indicadores", "Sumas de indicadores (área, plantines, familias…)", "Último seguimiento de cada proyecto o, si no tiene, su meta (como en la ficha técnica)")}
      <div class="sub-casillas" data-sumas ${opciones.indicadores ? "" : "hidden"}>${indicadores.map(suma).join("") || '<span class="tenue">Sin indicadores en lo filtrado</span>'}</div>
      ${casilla("marcarMetas", "Avisos de datos por completar: «(meta)» y «(N sin ubicación…)»", "«(meta)»: la suma incluye metas de proyectos sin seguimiento (en la tabla por municipio, el * y su nota). «(N sin ubicación o sin datos)»: proyectos que no se dibujan ni se suman (solo están en la tabla)")}
      ${casilla("tipos", "Proyectos por tipo")}
      ${casilla("limites", "Límites visibles (departamento, municipios…)")}
      ${casilla("filtros", "Filtros aplicados")}
      ${casilla("soloPantalla", "Contar solo lo que se ve en pantalla", "Si no, cuenta todo lo filtrado aunque quede fuera de la vista")}
    </fieldset>
    <fieldset><legend>Sumas por municipio</legend>
      ${casilla("porMunicipio", "Mostrar una tabla por municipio en cada capa")}
      <div data-por-municipio ${opciones.porMunicipio ? "" : "hidden"}>
        <div class="tenue">Qué sumar</div>
        ${medida(PROYECTOS, "Cantidad de proyectos")}
        ${indicadores.map((n) => medida(n, n)).join("")}
        <label>Agrupar municipios ${elegir("agrupar", [["ninguno", "Sin agrupar"], ["provincia", "Por provincia"], ["region", "Por región"], ["propios", "En grupos propios (editables)"]])}</label>
        ${casilla("subtotales", "Subtotal de cada grupo")}
        <label>Ordenar ${elegir("orden", [["nombre", "Por nombre"], ["valor", "De mayor a menor (primera suma)"]])}</label>
        <div data-grupos ${opciones.agrupar === "propios" ? "" : "hidden"}></div>
      </div>
    </fieldset>
    <fieldset><legend>Tamaño de letra</legend>
      ${LETRAS.map(([k, texto]) => `<label class="letra-zona">${texto}
        <input type="range" data-letra="${k}" min="8" max="28" step="1" value="${letras[k]}"><span>${letras[k]} px</span></label>`).join("")}
      <button type="button" class="boton secundario" data-letras-fabrica>Tamaños iniciales</button>
    </fieldset>
    <fieldset><legend>Capas en la leyenda <span class="tenue">(si están visibles en el mapa)</span></legend>
      ${proyectos.map((p) => capa(`p:${p.id}`, p.nombre)).join("")}
      ${licencias ? capa("licencias", licencias.nombre) : ""}
      ${limites.map((l) => capa(`l:${l.id}`, l.nombre)).join("")}
    </fieldset>
    <div class="acciones"><button type="button" class="boton secundario" data-fabrica>Valores iniciales</button></div>
  </form>`);
  const aplicar = () => {
    const antes = { soloPantalla: opciones.soloPantalla, porMunicipio: opciones.porMunicipio };
    opciones.titulo = formulario.titulo.value.trim() || "Leyenda";
    Object.keys(FABRICA).filter((k) => typeof FABRICA[k] === "boolean" && k !== "visible")
      .forEach((k) => { opciones[k] = formulario[k].checked; });
    ["columnas", "agrupar", "orden"].forEach((k) => { opciones[k] = formulario[k].value; });
    opciones.columnas = Number(opciones.columnas);
    opciones.ocultas = [...formulario.querySelectorAll("[data-capa]")].filter((c) => !c.checked).map((c) => c.dataset.capa);
    opciones.letras = Object.fromEntries([...formulario.querySelectorAll("[data-letra]")].map((r) => {
      r.nextElementSibling.textContent = `${r.value} px`;
      return [r.dataset.letra, Number(r.value)];
    }));
    opciones.sumasOcultas = [...formulario.querySelectorAll("[data-suma]")].filter((c) => !c.checked).map((c) => c.dataset.suma);
    formulario.querySelector("[data-sumas]").hidden = !opciones.indicadores;
    opciones.medidasOcultas = [...formulario.querySelectorAll("[data-medida]")].filter((c) => !c.checked).map((c) => c.dataset.medida);
    formulario.querySelector("[data-por-municipio]").hidden = !opciones.porMunicipio;
    formulario.querySelector("[data-grupos]").hidden = opciones.agrupar !== "propios";
    guardar();
    // El detalle por proyecto se pide solo con «sumas por municipio».
    if (antes.soloPantalla !== opciones.soloPantalla || (opciones.porMunicipio && !antes.porMunicipio)) recargarResumen();
    else dibujar();
  };
  editorGrupos(formulario.querySelector("[data-grupos]"), () => { guardar(); dibujar(); });
  formulario.querySelector("[data-letras-fabrica]").addEventListener("click", () => {
    formulario.querySelectorAll("[data-letra]").forEach((r) => { r.value = LETRAS.find(([k]) => k === r.dataset.letra)[2]; });
    aplicar();
  });
  formulario.addEventListener("input", aplicar);
  formulario.addEventListener("change", aplicar);
  formulario.addEventListener("submit", (e) => e.preventDefault());
  formulario.querySelector("[data-fabrica]").addEventListener("click", () => {
    if (opciones.grupos.length && !confirm("¿Volver a los valores iniciales? Se borran también los grupos propios.")) return;
    opciones = { ...FABRICA, grupos: [], visible: true };
    guardar();
    panel.cerrar();
    recargarResumen();
  });
  panel.abrir("Leyenda", formulario);
}

// ---------------------------------------------------------------- inicio

export function iniciarLeyenda() {
  const mapa = getMapa();
  const Control = L.Control.extend({
    options: { position: "bottomright" },
    onAdd() {
      const caja = L.DomUtil.create("div", "leyenda-mapa");
      L.DomEvent.disableClickPropagation(caja);
      L.DomEvent.disableScrollPropagation(caja);
      return caja;
    },
  });
  control = new Control().addTo(mapa);
  let espera = null;
  const enPantalla = () => {
    if (!opciones.soloPantalla) return;
    clearTimeout(espera);
    espera = setTimeout(recargarResumen, 400);
  };
  on("proyectos-cargados", recargarResumen); // también después de cambiar filtros
  on("capas", () => (opciones.soloPantalla ? enPantalla() : dibujar()));
  mapa.on("moveend", enPantalla);
  dibujar();
}
