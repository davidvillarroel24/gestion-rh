// Formulario de trámite y ficha de la AOP (licencias, etapa 11.3).
// - AOP y proyecto: sugerencias mientras se escribe; al elegir una AOP existente se llenan sus datos
//   (reingreso sin duplicarla). Si se cambia el texto después de elegir, vuelve a ser «nueva».
// - Botones con data-confirmar piden confirmación; las filas con data-href se abren con clic.
(function () {
  "use strict";

  const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const form = document.querySelector("form.form-tramite");
  const urlBuscar = form?.dataset.buscar;

  // Representante y consultor: la lista de personas (miles) se pide al servidor mientras se escribe.
  const listaPersonas = document.getElementById("lista-personas");
  if (listaPersonas) {
    let espera;
    document.querySelectorAll('input[list="lista-personas"]').forEach((campo) => campo.addEventListener("input", () => {
      clearTimeout(espera);
      const q = campo.value.trim();
      if (q.length < 2) return;
      espera = setTimeout(async () => {
        const r = await fetch(`${listaPersonas.dataset.buscar}&q=${encodeURIComponent(q)}`, { headers: { Accept: "application/json" } });
        if (!r.ok) return;
        const { resultados } = await r.json();
        listaPersonas.innerHTML = resultados.map((x) => `<option value="${esc(x.texto)}">`).join("");
      }, 250);
    }));
  }

  function fijar(selector, valor) {
    const campo = form.querySelector(selector);
    if (campo) campo.value = valor ?? "";
  }

  function llenarAOP(datos) {
    fijar("#id_representante", datos.representante);
    fijar("#id_consultor", datos.consultor);
    fijar("#id_telefono", datos.telefono);
    const elegidos = new Set((datos.municipios || []).map(String));
    form.querySelectorAll("#id_municipios input[type=checkbox]").forEach((c) => { c.checked = elegidos.has(c.value); });
    form.querySelector(".buscar-municipio")?.dispatchEvent(new Event("input"));
  }

  function avisoAOP(texto) {
    const aviso = form.querySelector(".aviso-aop");
    if (!aviso) return;
    aviso.textContent = texto || "";
    aviso.hidden = !texto;
  }

  // Campo de texto con lista de sugerencias del servidor y un campo oculto con el id elegido.
  function autocompletar(entrada, que, oculto, alElegir) {
    const lista = entrada.closest("label").querySelector(".sugerencias");
    let espera = null;
    let resultados = [];
    let pedido = 0;

    const cerrar = () => { lista.hidden = true; };
    entrada.addEventListener("input", () => {
      if (oculto) oculto.value = "";
      if (que === "aop") avisoAOP(entrada.value.trim() ? "AOP nueva: se creará al guardar." : "");
      clearTimeout(espera);
      const q = entrada.value.trim();
      if (q.length < 2) return cerrar();
      espera = setTimeout(async () => {
        const numero = ++pedido;
        const r = await fetch(`${urlBuscar}?que=${que}&q=${encodeURIComponent(q)}`, { headers: { Accept: "application/json" } });
        if (!r.ok || numero !== pedido) return;
        resultados = (await r.json()).resultados;
        lista.innerHTML = resultados.map((x, i) =>
          `<li><button type="button" data-i="${i}">${esc(x.texto)}${x.tramites !== undefined ? ` <span class="tenue">· ${x.tramites} trámite(s)</span>` : ""}</button></li>`).join("");
        lista.hidden = !resultados.length;
      }, 250);
    });
    lista.addEventListener("mousedown", (e) => e.preventDefault()); // que no se pierda el foco antes del clic
    lista.addEventListener("click", (e) => {
      const boton = e.target.closest("button[data-i]");
      if (!boton) return;
      const elegido = resultados[Number(boton.dataset.i)];
      entrada.value = elegido.texto;
      if (oculto) oculto.value = elegido.id;
      cerrar();
      alElegir?.(elegido);
      form.dispatchEvent(new Event("input"));
    });
    entrada.addEventListener("blur", () => setTimeout(cerrar, 150));
    entrada.addEventListener("keydown", (e) => { if (e.key === "Escape") cerrar(); });
  }

  if (form && urlBuscar) {
    const aop = form.querySelector(".buscar-aop");
    if (aop) {
      autocompletar(aop, "aop", form.querySelector("#id_aop_id"), (x) => {
        llenarAOP(x);
        avisoAOP(`AOP existente (${x.tramites} trámite/s): se registra como otro trámite de la misma AOP. Sus datos valen para todos sus trámites.`);
        const crear = form.querySelector("#id_crear_aop");
        if (crear) crear.checked = false;
      });
    }
    const proyecto = form.querySelector(".buscar-proyecto");
    if (proyecto) autocompletar(proyecto, "proyecto", form.querySelector("#id_proyecto_id"));

    // AOP parecidas que mostró el servidor al guardar: clic = usar esa.
    form.querySelectorAll(".usar-aop").forEach((b) => b.addEventListener("click", async () => {
      aop.value = b.dataset.nombre;
      fijar("#id_aop_id", b.dataset.id);
      const crear = form.querySelector("#id_crear_aop");
      if (crear) crear.checked = false;
      b.closest(".parecidas").querySelectorAll(".usar-aop").forEach((x) => x.classList.toggle("elegida", x === b));
      // Trae los datos guardados de esa AOP para no pisarlos con lo escrito para la «nueva».
      const r = await fetch(`${urlBuscar}?que=aop&q=${encodeURIComponent(b.dataset.nombre)}`, { headers: { Accept: "application/json" } });
      const datos = r.ok ? (await r.json()).resultados.find((x) => String(x.id) === b.dataset.id) : null;
      if (datos) llenarAOP(datos);
      avisoAOP("Se usará la AOP elegida, con sus datos guardados (revíselos antes de guardar).");
    }));
  }

  document.querySelectorAll("[data-confirmar]").forEach((b) => b.addEventListener("click", (e) => {
    if (!confirm(b.dataset.confirmar)) e.preventDefault();
  }));
  document.querySelectorAll("tr[data-href]").forEach((fila) => fila.addEventListener("click", (e) => {
    if (!e.target.closest("a, button, input")) window.location = fila.dataset.href;
  }));
})();
