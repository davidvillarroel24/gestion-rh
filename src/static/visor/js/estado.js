// Estado compartido del visor y un bus de eventos mínimo entre módulos.

const oyentes = {};

export const estado = {
  config: null,        // respuesta de /visor/api/config/
  filtros: {},         // unidad, estado, municipio, gestion, q
  filas: [],           // filas de la tabla de atributos (proyectos visibles con filtros)
  seleccion: new Set(),// ids de proyectos seleccionados
  // Mapa y leyenda: solo proyectos con ubicación y datos (los demás quedan en la tabla). Se recuerda en el navegador.
  soloCompletos: (() => { try { return localStorage.getItem("visor.soloCompletos") !== "0"; } catch { return true; } })(),
  modo: null,          // null | "identificar" | "medir-distancia" | "medir-area" | "seleccion-rectangulo" | "dibujar" | "editar"
};

// Parámetros para lo que se dibuja (geometrías y leyenda): los filtros y, si corresponde, «solo completos».
export const parametrosMapa = () => (estado.soloCompletos ? { ...estado.filtros, completos: 1 } : { ...estado.filtros });

// Devuelve una función que quita al oyente (para escuchar una sola vez).
export function on(evento, fn) {
  (oyentes[evento] ??= []).push(fn);
  return () => { oyentes[evento] = oyentes[evento].filter((f) => f !== fn); };
}

export function emitir(evento, datos) {
  [...(oyentes[evento] || [])].forEach((fn) => fn(datos));
}

// Cambia la herramienta activa. Volver a pulsar la misma la apaga.
export function setModo(modo, { alternar = true } = {}) {
  estado.modo = alternar && estado.modo === modo ? null : modo;
  emitir("modo", estado.modo);
}

export function seleccionar(ids, { agregar = false } = {}) {
  if (!agregar) estado.seleccion.clear();
  ids.forEach((id) => estado.seleccion.add(id));
  emitir("seleccion", estado.seleccion);
}

export function alternarSeleccion(id) {
  if (estado.seleccion.has(id)) estado.seleccion.delete(id);
  else estado.seleccion.add(id);
  emitir("seleccion", estado.seleccion);
}
