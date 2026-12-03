// Logotipos de la imagen exportada, sin entrar a la administración: subir, renombrar, ordenar (izquierda → derecha),
// activar/desactivar y borrar. Los activos son los que se ofrecen al exportar.

import { enviar, get, subir, textoError } from "./api.js";
import { estado } from "./estado.js";
import { aviso, esc, nodo, panel } from "./ui.js";

let lista = [];

// La ventana de exportar lee estado.config.logos: se mantiene al día con lo activo.
function publicar() {
  estado.config.logos = lista.filter((l) => l.activo);
}

function fila(l, i) {
  return `<li class="logo-fila${l.activo ? "" : " inactivo"}" data-id="${l.id}">
    <img src="${esc(l.url)}" alt="">
    <div class="logo-datos">
      <input data-nombre maxlength="80" value="${esc(l.nombre)}" aria-label="Nombre">
      <label class="casilla"><input type="checkbox" data-activo ${l.activo ? "checked" : ""}> Usar al exportar</label>
    </div>
    <div class="logo-botones">
      <button type="button" class="boton-icono" data-mover="-1" title="Más a la izquierda" ${i === 0 ? "disabled" : ""}><i class="bi bi-arrow-up"></i></button>
      <button type="button" class="boton-icono" data-mover="1" title="Más a la derecha" ${i === lista.length - 1 ? "disabled" : ""}><i class="bi bi-arrow-down"></i></button>
      ${estado.config.permisos.borrar_logos ? '<button type="button" class="boton-icono peligro" data-borrar title="Borrar"><i class="bi bi-trash"></i></button>' : ""}
    </div>
  </li>`;
}

export async function abrirLogos({ volver = null } = {}) {
  try {
    lista = await get("logos/");
  } catch (error) {
    aviso(textoError(error), "error");
    return;
  }
  const caja = nodo(`<div class="logos-panel">
    <p class="tenue">Aparecen en la imagen exportada del mapa, en este orden (de izquierda a derecha).</p>
    <ul class="logo-lista"></ul>
    <form class="formulario logo-subir">
      <fieldset><legend>Subir un logotipo</legend>
        <label>Imagen <input type="file" name="imagen" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" required></label>
        <label>Nombre <input name="nombre" maxlength="80" placeholder="Ej. Escudo de Cochabamba"></label>
        <p class="tenue">PNG con fondo transparente se ve mejor. También JPG o WEBP, hasta 2 MB.</p>
        <div class="acciones"><button class="boton"><i class="bi bi-upload"></i> Subir</button></div>
      </fieldset>
    </form>
    ${volver ? '<div class="acciones"><button type="button" class="boton secundario" data-volver><i class="bi bi-arrow-left"></i> Volver a Exportar imagen</button></div>' : ""}
  </div>`);
  const ul = caja.querySelector(".logo-lista");
  const pintar = () => {
    ul.innerHTML = lista.length ? lista.map(fila).join("") : '<li class="tenue">Todavía no hay logotipos.</li>';
    publicar();
  };
  const cambiar = async (id, datos) => {
    try {
      const nuevo = await enviar("PATCH", `logos/${id}/`, datos);
      lista = lista.map((l) => (l.id === id ? nuevo : l));
    } catch (error) {
      aviso(textoError(error), "error");
    }
  };

  // Nombre: se guarda al salir del campo; activo: al marcar.
  ul.addEventListener("change", async (e) => {
    const id = Number(e.target.closest("[data-id]")?.dataset.id);
    if (!id) return;
    if (e.target.matches("[data-nombre]")) {
      const nombre = e.target.value.trim();
      if (!nombre) return pintar();
      await cambiar(id, { nombre });
    } else if (e.target.matches("[data-activo]")) {
      await cambiar(id, { activo: e.target.checked });
    }
    pintar();
  });

  ul.addEventListener("click", async (e) => {
    const boton = e.target.closest("button");
    const id = Number(boton?.closest("[data-id]")?.dataset.id);
    if (!id) return;
    const i = lista.findIndex((l) => l.id === id);
    if (boton.matches("[data-borrar]")) {
      if (!confirm(`¿Borrar el logotipo «${lista[i].nombre}»? No se puede deshacer.`)) return;
      try {
        await enviar("DELETE", `logos/${id}/`);
        lista.splice(i, 1);
        aviso("Logotipo borrado.", "ok");
      } catch (error) {
        aviso(textoError(error), "error");
      }
      return pintar();
    }
    if (boton.matches("[data-mover]")) {
      const j = i + Number(boton.dataset.mover);
      if (j < 0 || j >= lista.length) return;
      [lista[i], lista[j]] = [lista[j], lista[i]];
      // Se renumera todo (1, 2, 3…): así el orden queda claro aunque antes hubiera empates.
      const cambios = lista.map((l, k) => [l, k + 1]).filter(([l, orden]) => l.orden !== orden);
      boton.disabled = true;
      await Promise.all(cambios.map(([l, orden]) => cambiar(l.id, { orden })));
      lista.sort((a, b) => a.orden - b.orden || a.nombre.localeCompare(b.nombre));
      pintar();
    }
  });

  const formulario = caja.querySelector(".logo-subir");
  formulario.addEventListener("submit", async (e) => {
    e.preventDefault();
    const archivo = formulario.imagen.files[0];
    if (!archivo) return;
    if (archivo.size > 2 * 1024 * 1024) {
      aviso("La imagen pesa más de 2 MB.", "error");
      return;
    }
    const datos = new FormData();
    datos.append("imagen", archivo);
    datos.append("nombre", formulario.nombre.value.trim());
    const boton = formulario.querySelector("button");
    boton.disabled = true;
    try {
      lista.push(await subir("logos/", datos));
      formulario.reset();
      aviso("Logotipo subido.", "ok");
      pintar();
    } catch (error) {
      aviso(textoError(error), "error");
    } finally {
      boton.disabled = false;
    }
  });

  caja.querySelector("[data-volver]")?.addEventListener("click", volver);
  pintar();
  panel.abrir("Logotipos", caja);
}
