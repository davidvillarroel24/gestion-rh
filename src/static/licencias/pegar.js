// Fila «Pegar desde Excel» sobre la tabla de licencias (etapa 11.4).
// Se elige qué se ingresa (Trámite IRAP o Consulta de categoría), se pega la fila copiada de la
// planilla del CD (Ctrl+V en cualquier celda: llena desde ahí y agrega filas si se pegan varias),
// «Revisar» marca en rojo lo que impide guardar y en amarillo lo que no coincide con la configuración
// (con sugerencias para corregir con un clic) y «Guardar» registra todo como una carga reversible.
(function () {
  "use strict";

  const datos = JSON.parse(document.getElementById("datos-pegar")?.textContent || "null");
  const tabla = document.getElementById("grilla-pegar");
  if (!datos || !tabla) return;

  const thead = tabla.querySelector("thead");
  const tbody = tabla.querySelector("tbody");
  const mensajes = document.getElementById("mensajes-pegar");
  const estado = document.getElementById("estado-pegar");
  const seccion = document.getElementById("ingreso");
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]")?.value || "";
  const PERSONAS = new Set(["representante", "consultor"]);

  let destino = datos.destino;
  let filas = [{}];       // [{campo: texto}]
  let aops = {};          // índice de fila -> id de AOP parecida elegida (0 = nueva)
  let resultado = null;   // última revisión del servidor

  const columnas = () => datos.columnas[destino];
  const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  // ---------------------------------------------------------------- dibujar

  function dibujar() {
    thead.innerHTML = `<tr><th class="num-fila">#</th>${columnas().map((c) =>
      `<th class="${c.campo === "id_planilla" ? "ignorada" : ""}" data-campo="${c.campo}">${esc(c.titulo)}</th>`).join("")}<th></th></tr>`;
    tbody.innerHTML = filas.map((fila, i) => {
      const r = resultado?.[i];
      const celdas = columnas().map((c) => {
        const clase = [c.campo === "id_planilla" ? "ignorada" : "", r?.errores?.[c.campo] ? "error" : r?.avisos?.[c.campo] ? "aviso" : ""].join(" ");
        const titulo = r?.errores?.[c.campo] || r?.avisos?.[c.campo] || (c.campo === "numero" ? "Vacío = el siguiente número" : "");
        const marca = c.campo === "numero" ? ` data-sugerido="${datos.siguiente[destino] + i}"` : "";
        return `<td contenteditable="plaintext-only" spellcheck="false" class="${clase}" data-fila="${i}" data-campo="${c.campo}"${marca} title="${esc(titulo)}">${esc(fila[c.campo] || "")}</td>`;
      }).join("");
      const aop = r?.aop ? `<span class="etiqueta-aop" title="Ya existe: se registra como otro trámite de esa AOP">AOP existente</span>` : "";
      return `<tr><td class="num-fila">${i + 1}</td>${celdas}<td class="acciones-fila">${aop}<button type="button" class="quitar" data-quitar="${i}" title="Quitar fila">×</button></td></tr>`;
    }).join("");
    dibujarMensajes();
  }

  function dibujarMensajes() {
    const lista = [];
    (resultado || []).forEach((r, i) => {
      const titulo = (campo) => columnas().find((c) => c.campo === campo)?.titulo || campo;
      for (const [campo, texto] of Object.entries(r.errores || {})) lista.push(`<li class="error">Fila ${i + 1} · ${esc(titulo(campo))}: ${esc(texto)}</li>`);
      if (r.parecidas?.length && !r.aop) {
        const elegida = aops[i];
        const opciones = r.parecidas.map((a) => `<button type="button" class="enlace${elegida === a.id ? " elegida" : ""}" data-fila="${i}" data-aop="${a.id}">${esc(a.nombre)}</button>`).join("");
        lista.push(`<li class="aviso">Fila ${i + 1} · AOP parecida a otra(s). ¿Es la misma? ${opciones}
          <button type="button" class="enlace${elegida === 0 ? " elegida" : ""}" data-fila="${i}" data-aop="0">No, es nueva</button></li>`);
      }
      for (const [campo, texto] of Object.entries(r.avisos || {})) {
        if (campo === "aop") continue;
        const sug = (r.sugerencias?.[campo] || []).map((s) => `<button type="button" class="enlace" data-fila="${i}" data-campo="${campo}" data-valor="${esc(s)}">${esc(s)}</button>`).join("");
        lista.push(`<li class="aviso">Fila ${i + 1} · ${esc(titulo(campo))}: ${esc(texto)}${sug ? ` ¿Quiso decir ${sug}?` : ""}</li>`);
      }
    });
    mensajes.innerHTML = lista.join("");
    mensajes.hidden = !lista.length;
  }

  function avisar(texto, tipo = "") {
    estado.textContent = texto;
    estado.className = `estado-pegar ${tipo || "tenue"}`;
  }

  // ---------------------------------------------------------------- edición

  const conDatos = () => filas.filter((f) => Object.values(f).some((v) => String(v).trim()));

  function invalidar() {
    resultado = null;
    seccion.classList.remove("revisado");
    try { localStorage.setItem("licencias.pegado", JSON.stringify({ destino, filas })); } catch (e) { /* sin almacenamiento */ }
  }

  tbody.addEventListener("input", (e) => {
    const td = e.target.closest("td[data-campo]");
    if (!td) return;
    filas[Number(td.dataset.fila)][td.dataset.campo] = td.innerText.replace(/\n+$/, "");
    td.classList.remove("error", "aviso");
    invalidar();
  });

  tbody.addEventListener("keydown", (e) => {
    const td = e.target.closest("td[data-campo]");
    if (!td || e.key !== "Enter") return;
    e.preventDefault(); // Enter baja a la misma columna de la fila siguiente (como en Excel)
    const i = Number(td.dataset.fila) + 1;
    if (i >= filas.length) { filas.push({}); dibujar(); }
    tbody.querySelector(`td[data-fila="${i}"][data-campo="${td.dataset.campo}"]`)?.focus();
  });

  // Portapapeles de Excel: columnas con tabulador, filas con salto de línea, celdas con saltos
  // de línea entre comillas ("a""b" = comilla dentro de la celda).
  function leerTSV(texto) {
    const filasTSV = [];
    let fila = [], celda = "", comillas = false;
    for (let i = 0; i < texto.length; i++) {
      const c = texto[i];
      if (comillas) {
        if (c === '"' && texto[i + 1] === '"') { celda += '"'; i++; }
        else if (c === '"') comillas = false;
        else celda += c;
      } else if (c === '"' && celda === "") comillas = true;
      else if (c === "\t") { fila.push(celda); celda = ""; }
      else if (c === "\n" || c === "\r") {
        if (c === "\r" && texto[i + 1] === "\n") i++;
        fila.push(celda); filasTSV.push(fila); fila = []; celda = "";
      } else celda += c;
    }
    if (celda !== "" || fila.length) { fila.push(celda); filasTSV.push(fila); }
    return filasTSV.filter((f) => f.some((x) => x.trim()));
  }

  tbody.addEventListener("paste", (e) => {
    const td = e.target.closest("td[data-campo]");
    const texto = e.clipboardData?.getData("text/plain") || "";
    if (!td || (!texto.includes("\t") && !texto.includes("\n"))) return; // un solo valor: pegado normal
    e.preventDefault();
    const pegadas = leerTSV(texto);
    const cols = columnas().map((c) => c.campo);
    const inicioFila = Number(td.dataset.fila);
    const inicioCol = cols.indexOf(td.dataset.campo);
    pegadas.forEach((valores, k) => {
      const i = inicioFila + k;
      while (filas.length <= i) filas.push({});
      valores.forEach((v, j) => {
        const campo = cols[inicioCol + j];
        if (!campo) return;
        const limpio = v.trim();
        filas[i][campo] = PERSONAS.has(campo)
          ? limpio.split(/\s*[\r\n]+\s*/).filter(Boolean).join(" / ")  // varios representantes en una celda
          : limpio.replace(/\s*[\r\n]+\s*/g, " ");
      });
    });
    invalidar();
    dibujar();
    avisar(`${pegadas.length} fila(s) pegada(s). Revise y guarde.`);
    revisar();
  });

  // ---------------------------------------------------------------- servidor

  // Solo van las filas con datos; la elección de AOP se reenumera con esa misma lista.
  async function enviar(url) {
    const indices = filas.map((f, i) => (Object.values(f).some((v) => String(v).trim()) ? i : -1)).filter((i) => i >= 0);
    const elegidas = {};
    indices.forEach((i, k) => { if (aops[i] !== undefined) elegidas[k] = aops[i]; });
    const respuesta = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf, Accept: "application/json" },
      body: JSON.stringify({ destino, filas: indices.map((i) => filas[i]), aops: elegidas }),
    });
    const cuerpo = await respuesta.json().catch(() => ({}));
    return { ok: respuesta.ok, cuerpo };
  }

  async function revisar() {
    if (!conDatos().length) return avisar("No hay datos para revisar.");
    avisar("Revisando…");
    const { ok, cuerpo } = await enviar(datos.revisar);
    if (!ok) return avisar(cuerpo.error || "No se pudo revisar.", "error");
    resultado = indexar(cuerpo.filas);
    datos.siguiente[destino] = cuerpo.siguiente;
    dibujar();
    const errores = (resultado || []).filter((r) => r && Object.keys(r.errores).length).length;
    const avisos = (resultado || []).filter((r) => r && (Object.keys(r.avisos).length)).length;
    seccion.classList.add("revisado");
    avisar(errores ? `${errores} fila(s) con errores (rojo).` : avisos ? `Se puede guardar; ${avisos} fila(s) con valores por revisar (amarillo).` : "Todo correcto: puede guardar.",
           errores ? "error" : avisos ? "aviso" : "correcto");
  }

  // El servidor solo recibe las filas con datos: se vuelve a ubicar cada resultado en su fila.
  function indexar(lista) {
    const porFila = [];
    let k = 0;
    filas.forEach((f, i) => {
      if (Object.values(f).some((v) => String(v).trim())) porFila[i] = lista[k++];
    });
    return porFila;
  }

  async function guardar() {
    if (!conDatos().length) return avisar("No hay datos para guardar.");
    avisar("Guardando…");
    filas = conDatos();
    const { ok, cuerpo } = await enviar(datos.guardar);
    if (!ok) {
      if (cuerpo.filas) { resultado = indexar(cuerpo.filas); dibujar(); }
      return avisar(cuerpo.error || "No se pudo guardar.", "error");
    }
    try { localStorage.removeItem("licencias.pegado"); } catch (e) { /* sin almacenamiento */ }
    window.location.reload(); // la tabla muestra lo nuevo y el mensaje de confirmación
  }

  // ---------------------------------------------------------------- botones

  seccion.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.accion === "revisar") revisar();
    if (b.dataset.accion === "guardar") guardar();
    if (b.dataset.accion === "fila") { filas.push({}); dibujar(); }
    if (b.dataset.accion === "limpiar") { filas = [{}]; aops = {}; invalidar(); dibujar(); avisar(""); }
    if (b.dataset.quitar !== undefined) {
      filas.splice(Number(b.dataset.quitar), 1);
      if (!filas.length) filas.push({});
      aops = {};
      invalidar(); dibujar();
    }
    if (b.dataset.valor !== undefined) { // sugerencia: reemplaza el texto de la celda
      filas[Number(b.dataset.fila)][b.dataset.campo] = b.dataset.valor;
      invalidar(); dibujar(); revisar();
    }
    if (b.dataset.aop !== undefined) {
      aops[Number(b.dataset.fila)] = Number(b.dataset.aop);
      revisar();
    }
  });

  document.querySelectorAll("[name=destino-ingreso]").forEach((r) => r.addEventListener("change", () => {
    destino = r.value;
    invalidar(); dibujar();
    if (conDatos().length) revisar();
  }));

  // Lo que quedó sin guardar (recarga o cierre de la pestaña) se recupera en este navegador.
  try {
    const guardado = JSON.parse(localStorage.getItem("licencias.pegado") || "null");
    if (guardado?.filas?.some((f) => Object.values(f).some((v) => String(v).trim()))) {
      filas = guardado.filas;
      destino = guardado.destino in datos.columnas ? guardado.destino : destino;
      document.querySelector(`[name=destino-ingreso][value=${destino}]`).checked = true;
      avisar("Se recuperó lo que estaba sin guardar.");
    }
  } catch (e) { /* sin almacenamiento */ }
  dibujar();
})();
