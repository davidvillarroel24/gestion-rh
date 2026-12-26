(() => {
  const app = document.getElementById("movil-app");
  if (!app) return;
  const estado = document.getElementById("estado");
  const resultados = document.getElementById("resultados");
  const mas = document.getElementById("mas");
  const busqueda = document.getElementById("busqueda");
  const q = document.getElementById("q");
  const instalar = document.getElementById("instalar");
  const importarPaquete = document.getElementById("importar-paquete");
  const archivoPaquete = document.getElementById("archivo-paquete");
  const estadoImportacion = document.getElementById("estado-importacion");
  const configurarDestino = document.getElementById("configurar-destino");
  const exportarPaquete = document.getElementById("exportar-paquete");
  const estadoExportacion = document.getElementById("estado-exportacion");
  const destinoSede = document.getElementById("destino-sede");
  const destinoInstancia = document.getElementById("destino-instancia");
  const destinoClave = document.getElementById("destino-clave");
  const destinoHuella = document.getElementById("destino-huella");
  const desdeEventoId = document.getElementById("desde-evento-id");
  const destinoStorageKey = "licencias.destino-intercambio.v1";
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
  try {
    const guardado = JSON.parse(localStorage.getItem(destinoStorageKey) || "null");
    if (guardado) {
      destinoSede.value = guardado.sede || "";
      destinoInstancia.value = guardado.instancia_id || "";
      destinoClave.value = guardado.clave_publica || "";
      destinoHuella.value = guardado.huella_sha256 || "";
      desdeEventoId.value = String(guardado.desde_evento_id || 0);
    }
  } catch (_) {
    localStorage.removeItem(destinoStorageKey);
  }
  configurarDestino.addEventListener("submit", (evento) => {
    evento.preventDefault();
    const destino = {
      sede: destinoSede.value,
      instancia_id: destinoInstancia.value.trim(),
      clave_publica: destinoClave.value.trim(),
      huella_sha256: destinoHuella.value.trim().toLowerCase(),
      desde_evento_id: Number.parseInt(desdeEventoId.value || "0", 10),
    };
    if (!destino.instancia_id || !destino.clave_publica || !/^[0-9a-f]{64}$/.test(destino.huella_sha256)
        || !Number.isInteger(destino.desde_evento_id) || destino.desde_evento_id < 0) {
      estadoExportacion.textContent = "Completa la instancia, clave publica, huella valida y cursor numerico.";
      return;
    }
    localStorage.setItem(destinoStorageKey, JSON.stringify(destino));
    estadoExportacion.textContent = `Destino ${destino.sede} guardado en este dispositivo.`;
  });
  document.getElementById("borrar-destino").addEventListener("click", () => {
    localStorage.removeItem(destinoStorageKey);
    configurarDestino.reset();
    estadoExportacion.textContent = "Configuracion de destino borrada de este dispositivo.";
  });
  exportarPaquete.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    let destino;
    try {
      destino = JSON.parse(localStorage.getItem(destinoStorageKey) || "null");
    } catch (_) {
      destino = null;
    }
    if (!destino) {
      estadoExportacion.textContent = "Guarda primero la identidad y la clave publica del destino.";
      return;
    }
    if (!window.confirm(`Se preparara un archivo cifrado para ${destino.sede}. El archivo solo podra abrirse en esa instalacion. ¿Continuar?`)) return;
    const boton = exportarPaquete.querySelector("button[type=submit]");
    boton.disabled = true;
    estadoExportacion.textContent = "Preparando el archivo cifrado…";
    try {
      destino.desde_evento_id = Number.parseInt(desdeEventoId.value || "0", 10);
      const respuesta = await fetch(app.dataset.apiExportarCifrado, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": exportarPaquete.querySelector("[name=csrfmiddlewaretoken]").value,
          Accept: "application/json",
        },
        body: JSON.stringify({ destino, desde_evento_id: destino.desde_evento_id }),
      });
      if (!respuesta.ok) {
        const datos = await respuesta.json();
        throw new Error(datos.error || `Error ${respuesta.status}`);
      }
      const archivo = await respuesta.blob();
      const url = URL.createObjectURL(archivo);
      const enlace = document.createElement("a");
      enlace.href = url;
      enlace.download = `licencias-${destino.sede.toLowerCase()}-${new Date().toISOString().slice(0, 10)}.sdlic`;
      document.body.append(enlace);
      enlace.click();
      enlace.remove();
      URL.revokeObjectURL(url);
      const siguienteId = respuesta.headers.get("X-Proximo-Evento-Id");
      if (siguienteId && window.confirm(`Archivo descargado. ¿Avanzar el cursor al evento ${siguienteId}? Hazlo despues de guardar o enviar el archivo.`)) {
        destino.desde_evento_id = Number.parseInt(siguienteId, 10);
        desdeEventoId.value = String(destino.desde_evento_id);
        localStorage.setItem(destinoStorageKey, JSON.stringify(destino));
      }
      estadoExportacion.textContent = `Archivo cifrado para ${destino.sede} descargado. El paquete incluye hasta 100 eventos.`;
    } catch (error) {
      estadoExportacion.textContent = error.message || "No se pudo generar el archivo cifrado.";
    } finally {
      boton.disabled = false;
    }
  });
  importarPaquete.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const archivo = archivoPaquete.files?.[0];
    if (!archivo) return;
    if (archivo.size > 3 * 1024 * 1024) {
      estadoImportacion.textContent = "El archivo supera el lÃ­mite de 3 MB.";
      return;
    }
    if (!window.confirm(`Se enviarÃ¡ ${archivo.name} al servidor de esta sede para descifrarlo y aplicar los eventos permitidos. Â¿Continuar?`)) return;
    const boton = importarPaquete.querySelector("button[type=submit]");
    boton.disabled = true;
    estadoImportacion.textContent = "Enviando y validando el paqueteâ€¦";
    try {
      const respuesta = await fetch(app.dataset.apiAplicarCifrado, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": importarPaquete.querySelector("[name=csrfmiddlewaretoken]").value,
          Accept: "application/json",
        },
        body: await archivo.text(),
      });
      const datos = await respuesta.json();
      if (!respuesta.ok) throw new Error(datos.error || `Error ${respuesta.status}`);
      estadoImportacion.textContent = `Paquete ${datos.paquete_id}: ${datos.eventos} evento(s), ${datos.aplicado || 0} aplicado(s), ${datos.pendiente || 0} pendiente(s), ${datos.conflicto || 0} conflicto(s)${datos.duplicado ? `, ${datos.duplicado} duplicado(s)` : ""}.`;
      archivoPaquete.value = "";
      siguiente = 0;
      await cargar(true);
    } catch (error) {
      estadoImportacion.textContent = error.message || "No se pudo importar el paquete.";
    } finally {
      boton.disabled = false;
    }
  });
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
