(() => {
  const app = document.getElementById("movil-app");
  if (!app) return;
  const estado = document.getElementById("estado");
  const resultados = document.getElementById("resultados");
  const mas = document.getElementById("mas");
  const busqueda = document.getElementById("busqueda");
  const q = document.getElementById("q");
  const instalar = document.getElementById("instalar");
  const titulos = {
    numero: "Número", numero_asignado: "Número asignado", municipios: "Municipios",
    fecha_presentacion: "Presentación", aop: "AOP", tipo_documento: "Documento",
    gestion_documento: "Gestión", representante: "Representante", consultor: "Consultor",
    telefono: "Teléfono", correo: "Correo", tipo_ingreso: "Ingreso", tecnico: "Técnico",
    legal: "Legal", categoria: "Categoría / resultado", fecha_resultado: "Fecha del resultado",
    entregado: "Entregado", fecha_recepcion: "Fecha de recepción", nro_recepcion: "N.º recepción",
    vencimiento: "Vencimiento", observaciones: "Observaciones", proyecto: "Proyecto",
    registrado_por: "Registrado por", id: "ID", mes: "Mes", anio: "Año",
  };
  let columnas = [];
  let siguiente = 0;
  let deferredInstall = null;
  let consultaActiva = false;

  function estadoTexto(texto, error = false) {
    estado.textContent = texto;
    estado.dataset.error = error ? "true" : "false";
  }

  function tarjeta(registro) {
    const campos = registro.campos || {};
    const elemento = document.createElement("article");
    elemento.className = "movil-tarjeta";
    const titulo = document.createElement("h2");
    titulo.textContent = String(campos.aop || campos.numero || `Trámite ${registro.referencia_origen?.id_local ?? ""}`);
    elemento.append(titulo);
    const lista = document.createElement("dl");
    lista.className = "movil-campos";
    for (const clave of columnas) {
      if (clave === "aop") continue;
      const valor = campos[clave];
      if (valor === null || valor === undefined || valor === "") continue;
      const nombre = document.createElement("dt");
      nombre.textContent = titulos[clave] || clave;
      const dato = document.createElement("dd");
      dato.textContent = typeof valor === "object" ? JSON.stringify(valor) : String(valor);
      lista.append(nombre, dato);
    }
    elemento.append(lista);
    return elemento;
  }

  async function cargar(limpiar = false) {
    if (consultaActiva) return;
    consultaActiva = true;
    mas.disabled = true;
    estadoTexto("Cargando trámites…");
    try {
      const url = new URL(app.dataset.api, location.origin);
      url.searchParams.set("desde", limpiar ? "0" : String(siguiente));
      url.searchParams.set("limite", "30");
      if (q.value.trim()) url.searchParams.set("q", q.value.trim());
      const respuesta = await fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" });
      const datos = await respuesta.json();
      if (!respuesta.ok) throw new Error(datos.error || `Error ${respuesta.status}`);
      columnas = datos.columnas_autorizadas || [];
      if (limpiar) resultados.replaceChildren();
      for (const registro of datos.registros || []) resultados.append(tarjeta(registro));
      siguiente = datos.siguiente_desde;
      mas.hidden = siguiente === null;
      estadoTexto(datos.registros.length ? `${datos.registros.length} trámite(s) cargado(s).` : "No hay trámites para mostrar.");
    } catch (error) {
      estadoTexto(error.message || "No se pudo consultar. Comprueba la conexión y vuelve a intentar.", true);
      mas.hidden = true;
    } finally {
      consultaActiva = false;
      mas.disabled = false;
    }
  }

  busqueda.addEventListener("submit", (evento) => {
    evento.preventDefault();
    siguiente = 0;
    cargar(true);
  });
  mas.addEventListener("click", () => cargar(false));
  window.addEventListener("online", () => estadoTexto("Conexión restablecida. Vuelve a buscar para actualizar."));
  window.addEventListener("offline", () => estadoTexto("Sin conexión. Los trámites no están guardados para consulta offline.", true));

  window.addEventListener("beforeinstallprompt", (evento) => {
    evento.preventDefault();
    deferredInstall = evento;
    instalar.hidden = false;
  });
  instalar.addEventListener("click", async () => {
    if (!deferredInstall) return;
    deferredInstall.prompt();
    await deferredInstall.userChoice;
    deferredInstall = null;
    instalar.hidden = true;
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/licencias/sw.js", { scope: "/licencias/" })
      .catch(() => estadoTexto("La consulta funciona, pero no se pudo preparar la instalación offline de la interfaz.", true));
  }
  cargar(true);
})();
