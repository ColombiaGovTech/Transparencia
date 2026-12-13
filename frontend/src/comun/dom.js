// Constructor mínimo de elementos. Todo texto entra con textContent, nunca con
// innerHTML: lo que llega de la API se muestra como texto, no como HTML.
//
//   el("button", { class: "boton", type: "button", onclick: fn }, "Entrar")
//
// Atributos con valor false, null o undefined se omiten; los que empiezan con
// "on" son manejadores de eventos.
export function el(etiqueta, atributos = {}, ...hijos) {
  const nodo = document.createElement(etiqueta);
  for (const [nombre, valor] of Object.entries(atributos ?? {})) {
    if (valor === false || valor == null) continue;
    if (nombre.startsWith("on") && typeof valor === "function") {
      nodo.addEventListener(nombre.slice(2), valor);
    } else if (valor === true) {
      nodo.setAttribute(nombre, "");
    } else {
      nodo.setAttribute(nombre, String(valor));
    }
  }
  nodo.append(...hijos.flat().filter((h) => h !== false && h != null));
  return nodo;
}

export function vaciar(nodo) {
  nodo.replaceChildren();
  return nodo;
}
