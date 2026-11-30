// Catálogos: mapas generados a demanda, con indicador de actividad y ZIP opcional.
(function () {
  "use strict";

  const modalEl = document.getElementById("modalMapaCatalogo");
  const modalArchivoEl = document.getElementById("modalArchivoCatalogo");
  const modalArchivoTitulo = document.getElementById(
    "modal-archivo-titulo"
  );
  const modalArchivoIframe = document.getElementById(
    "modal-archivo-iframe"
  );
  const actividad = document.getElementById("catalogo-actividad");
  const actividadTexto = document.getElementById("catalogo-actividad-texto");
  const actividadSpinner = actividad
    ? actividad.querySelector(".spinner-border")
    : null;
  const formZip = document.getElementById("catalogo-zip");
  const sinLeyendaEl = document.getElementById("mapas-sin-leyenda");
  const zoomEl = document.getElementById("mapas-zoom");
  const zoomValorEl = document.getElementById("mapa-zoom-valor");
  const zoomControles = document.getElementById("mapa-zoom-controles");
  const vistaControles = document.getElementById("mapa-vista-controles");
  const vistaRegional = document.getElementById("mapa-vista-regional");
  const vistaLocal = document.getElementById("mapa-vista-local");

  let modal = null;
  let modalArchivo = null;
  let urlObjeto = null;
  let pendientes = 0;
  let mapaActual = null;

  function abrirArchivo(url, titulo) {
    if (!modalArchivoEl || !window.bootstrap || !modalArchivoIframe) {
      window.location.href = url;
      return;
    }
    const avisoPagina = document.getElementById("cargando-pagina");
    if (avisoPagina) {
      avisoPagina.classList.add("d-none");
      window.setTimeout(function () {
        avisoPagina.classList.add("d-none");
      }, 250);
    }
    if (!modalArchivo) {
      modalArchivo = new window.bootstrap.Modal(modalArchivoEl);
    }
    if (modalArchivoTitulo) {
      modalArchivoTitulo.textContent = titulo || "Vista previa";
    }
    let destino = url;
    try {
      const partes = new URL(url, window.location.origin);
      partes.searchParams.set("embed", "1");
      destino = partes.toString();
    } catch (error) {
      destino = url + (url.includes("?") ? "&" : "?") + "embed=1";
    }
    modalArchivoIframe.src = destino;
    modalArchivo.show();
  }

  function conOpcionesMapa(url) {
    if (!url) {
      return url;
    }
    try {
      const destino = new URL(url, window.location.origin);
      if (sinLeyendaEl && sinLeyendaEl.checked) {
        destino.searchParams.set("sin_leyenda", "1");
      }
      if (zoomEl) {
        destino.searchParams.set("zoom", zoomEl.value);
      }
      return destino.toString();
    } catch (error) {
      const extra = [];
      if (sinLeyendaEl && sinLeyendaEl.checked) {
        extra.push("sin_leyenda=1");
      }
      if (zoomEl) {
        extra.push("zoom=" + encodeURIComponent(zoomEl.value));
      }
      if (!extra.length) {
        return url;
      }
      return url + (url.includes("?") ? "&" : "?") + extra.join("&");
    }
  }

  function zoomPorcentaje() {
    const valor = zoomEl ? parseFloat(zoomEl.value) : 1;
    return Math.round((Number.isFinite(valor) ? valor : 1) * 100) + " %";
  }

  function actualizarEtiquetaZoom() {
    if (zoomValorEl) {
      zoomValorEl.textContent = zoomPorcentaje();
    }
  }

  function actualizarVistaControles(vista, vistaLocalDisponible) {
    if (vistaControles) {
      vistaControles.classList.toggle(
        "d-none",
        !vistaLocalDisponible
      );
    }
    const activa = vista === "local" ? vistaLocal : vistaRegional;
    const inactiva = vista === "local" ? vistaRegional : vistaLocal;
    if (activa) {
      activa.classList.remove("btn-outline-secondary");
      activa.classList.add("btn-primary");
      activa.setAttribute("aria-pressed", "true");
    }
    if (inactiva) {
      inactiva.classList.remove("btn-primary");
      inactiva.classList.add("btn-outline-secondary");
      inactiva.setAttribute("aria-pressed", "false");
    }
  }

  function recargarMapaActual() {
    if (
      !mapaActual ||
      !mapaActual.soportado ||
      !modalEl ||
      !modalEl.classList.contains("show")
    ) {
      return;
    }
    let url = mapaActual.url;
    try {
      const destino = new URL(mapaActual.url, window.location.origin);
      if (zoomEl) {
        destino.searchParams.set("zoom", zoomEl.value);
      }
      if (sinLeyendaEl && sinLeyendaEl.checked) {
        destino.searchParams.set("sin_leyenda", "1");
      } else {
        destino.searchParams.delete("sin_leyenda");
      }
      url = destino.toString();
    } catch (error) {
      // Se conserva la URL anterior si no se puede reconstruir.
    }
    verMapa(
      url,
      mapaActual.titulo,
      mapaActual.nombre,
      mapaActual.soportado,
      mapaActual.vista,
      mapaActual.vistaLocal
    );
  }

  function cambiarZoom(paso) {
    if (!zoomEl) {
      return;
    }
    const opciones = Array.from(zoomEl.options).map(function (opcion) {
      return opcion.value;
    });
    let indice = opciones.indexOf(zoomEl.value);
    if (indice < 0) {
      indice = opciones.indexOf("1");
    }
    indice = Math.min(
      opciones.length - 1,
      Math.max(0, indice + paso)
    );
    zoomEl.value = opciones[indice];
    zoomEl.dispatchEvent(new Event("change"));
  }

  function cambiarVista(vista) {
    if (
      !mapaActual ||
      !mapaActual.vistaLocal ||
      vista === mapaActual.vista
    ) {
      return;
    }
    let url = mapaActual.url;
    try {
      const destino = new URL(mapaActual.url, window.location.origin);
      destino.searchParams.set("vista", vista);
      if (zoomEl) {
        destino.searchParams.set("zoom", zoomEl.value);
      }
      if (sinLeyendaEl && sinLeyendaEl.checked) {
        destino.searchParams.set("sin_leyenda", "1");
      } else {
        destino.searchParams.delete("sin_leyenda");
      }
      url = destino.toString();
    } catch (error) {
      // Se conserva la URL anterior si no se puede reconstruir.
    }
    const titulo = String(mapaActual.titulo || "").replace(
      / · (regional|local)$/,
      " · " + vista
    );
    let nombre = mapaActual.nombre || "mapa.png";
    if (vista === "local" && !nombre.includes("_local")) {
      nombre = nombre.replace(/\.png$/, "_local.png");
    } else if (vista === "regional" && nombre.includes("_local")) {
      nombre = nombre.replace("_local.png", ".png");
    }
    verMapa(
      url,
      titulo,
      nombre,
      mapaActual.soportado,
      vista,
      true
    );
  }

  function iniciarActividad(texto) {
    if (!actividad || !actividadTexto) {
      return;
    }
    const avisoPagina = document.getElementById("cargando-pagina");
    if (avisoPagina) {
      avisoPagina.classList.add("d-none");
    }
    pendientes += 1;
    actividadTexto.textContent = texto;
    actividad.classList.remove("d-none", "alert-danger");
    actividad.classList.add("alert-info");
    if (actividadSpinner) {
      actividadSpinner.classList.remove("d-none");
    }
  }

  function terminarActividad() {
    if (!actividad) {
      return;
    }
    pendientes = Math.max(0, pendientes - 1);
    if (!pendientes) {
      actividad.classList.add("d-none");
    }
  }

  function fallarActividad(texto) {
    if (!actividad || !actividadTexto) {
      return;
    }
    pendientes = Math.max(0, pendientes - 1);
    actividad.classList.remove("d-none", "alert-info");
    actividad.classList.add("alert-danger");
    actividadTexto.textContent = texto;
    if (actividadSpinner) {
      actividadSpinner.classList.add("d-none");
    }
  }

  async function pedir(url, tipo) {
    const respuesta = await fetch(url, {
      headers: { Accept: tipo },
      credentials: "same-origin",
      cache: "no-store",
    });
    if (!respuesta.ok) {
      throw new Error("El servidor respondió con error " + respuesta.status + ".");
    }
    const contenido = respuesta.headers.get("content-type") || "";
    if (!contenido.includes(tipo)) {
      throw new Error("La respuesta no tiene el formato esperado.");
    }
    return respuesta.blob();
  }

  function descargar(blob, nombre) {
    const enlace = document.createElement("a");
    const url = URL.createObjectURL(blob);
    enlace.href = url;
    enlace.download = nombre || "mapa.png";
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    window.setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 30000);
  }

  function liberarUrl() {
    if (urlObjeto) {
      URL.revokeObjectURL(urlObjeto);
      urlObjeto = null;
    }
  }

  function abrirModal(titulo, nombre, soportado, vista, vistaLocal) {
    if (!modalEl || !window.bootstrap) {
      return null;
    }
    if (zoomControles) {
      zoomControles.classList.toggle("d-none", !soportado);
    }
    actualizarVistaControles(vista || "regional", Boolean(vistaLocal));
    if (!modal) {
      modal = new window.bootstrap.Modal(modalEl);
    }
    const tituloEl = document.getElementById("modal-mapa-titulo");
    const cargando = document.getElementById("modal-mapa-cargando");
    const error = document.getElementById("modal-mapa-error");
    const imagen = document.getElementById("modal-mapa-imagen");
    const descarga = document.getElementById("modal-mapa-descargar");

    tituloEl.textContent = titulo || "Mapa del catálogo";
    cargando.classList.remove("d-none");
    error.classList.add("d-none");
    error.textContent = "";
    imagen.classList.add("d-none");
    imagen.removeAttribute("src");
    descarga.classList.add("disabled");
    descarga.setAttribute("aria-disabled", "true");
    descarga.href = "#";
    descarga.download = nombre || "mapa.png";
    liberarUrl();
    modal.show();
    return { cargando, error, imagen, descarga };
  }

  async function verMapa(
    url,
    titulo,
    nombre,
    soportado,
    vista,
    vistaLocal
  ) {
    const vistaActual = vista || "regional";
    const localDisponible = Boolean(vistaLocal);
    const partes = abrirModal(
      titulo,
      nombre,
      soportado !== false,
      vistaActual,
      localDisponible
    );
    if (!partes) {
      window.location.href = url;
      return;
    }
    mapaActual = {
      url: url,
      titulo: titulo,
      nombre: nombre,
      soportado: soportado !== false,
      vista: vistaActual,
      vistaLocal: localDisponible,
    };
    actualizarEtiquetaZoom();
    iniciarActividad("Generando " + (titulo || "mapa") + "…");
    try {
      const blob = await pedir(url, "image/png");
      urlObjeto = URL.createObjectURL(blob);
      partes.imagen.src = urlObjeto;
      partes.imagen.alt = titulo || "Mapa del catálogo";
      partes.imagen.classList.remove("d-none");
      partes.cargando.classList.add("d-none");
      partes.descarga.href = urlObjeto;
      partes.descarga.download = nombre || "mapa.png";
      partes.descarga.classList.remove("disabled");
      partes.descarga.setAttribute("aria-disabled", "false");
      terminarActividad();
    } catch (error) {
      partes.cargando.classList.add("d-none");
      partes.error.textContent =
        "No se pudo generar el mapa. " + (error.message || "Intente nuevamente.");
      partes.error.classList.remove("d-none");
      fallarActividad("No se pudo generar el mapa.");
    }
  }

  async function descargarMapa(url, nombre, boton) {
    if (boton) {
      boton.classList.add("disabled");
      boton.setAttribute("aria-busy", "true");
    }
    iniciarActividad("Generando " + (nombre || "mapa") + "…");
    try {
      const blob = await pedir(url, "image/png");
      descargar(blob, nombre);
      terminarActividad();
    } catch (error) {
      fallarActividad(
        "No se pudo generar el mapa. " + (error.message || "Intente nuevamente.")
      );
    } finally {
      if (boton) {
        boton.classList.remove("disabled");
        boton.removeAttribute("aria-busy");
      }
    }
  }

  async function descargarCompleto(enlace) {
    if (enlace.getAttribute("aria-busy") === "true") {
      return;
    }
    const url = enlace.dataset.url || enlace.getAttribute("href");
    const nombre = enlace.dataset.nombre || "catalogo_completo.zip";
    const eventos = enlace.dataset.eventos || "";
    enlace.setAttribute("aria-busy", "true");
    enlace.classList.add("disabled");
    iniciarActividad(
      "Generando catálogo completo" +
        (eventos ? " (" + eventos + " eventos)" : "") +
        "… puede tardar varios minutos."
    );
    try {
      const blob = await pedir(url, "application/zip");
      descargar(blob, nombre);
      terminarActividad();
    } catch (error) {
      fallarActividad(
        "No se pudo generar el catálogo completo. " +
          (error.message || "Intente nuevamente.")
      );
    } finally {
      enlace.classList.remove("disabled");
      enlace.removeAttribute("aria-busy");
    }
  }

  document.addEventListener("click", function (evento) {
    const archivo = evento.target.closest(".js-ver-archivo");
    if (archivo) {
      evento.preventDefault();
      abrirArchivo(
        archivo.getAttribute("href") || archivo.dataset.url || "",
        archivo.dataset.titulo || "Vista previa"
      );
      return;
    }
    const completo = evento.target.closest(".js-catalogo-completo");
    if (completo) {
      evento.preventDefault();
      descargarCompleto(completo);
      return;
    }
    const ver = evento.target.closest(".js-mapa-ver");
    if (ver) {
      evento.preventDefault();
      verMapa(
        conOpcionesMapa(ver.dataset.url || ver.getAttribute("href")),
        ver.dataset.titulo || "",
        ver.dataset.nombre || "mapa.png",
        ver.dataset.zoom !== "0",
        ver.dataset.vista || "regional",
        ver.dataset.vistaLocal === "1"
      );
      return;
    }
    const bajar = evento.target.closest(".js-mapa-descargar");
    if (bajar) {
      evento.preventDefault();
      descargarMapa(
        conOpcionesMapa(bajar.dataset.url || bajar.getAttribute("href")),
        bajar.dataset.nombre || "mapa.png",
        bajar
      );
    }
  });

  if (modalEl) {
    modalEl.addEventListener("hidden.bs.modal", function () {
      mapaActual = null;
      liberarUrl();
      const imagen = document.getElementById("modal-mapa-imagen");
      const descarga = document.getElementById("modal-mapa-descargar");
      if (imagen) {
        imagen.removeAttribute("src");
        imagen.classList.add("d-none");
      }
      if (descarga) {
        descarga.href = "#";
        descarga.classList.add("disabled");
        descarga.setAttribute("aria-disabled", "true");
      }
    });
  }

  if (modalArchivoEl) {
    modalArchivoEl.addEventListener("hidden.bs.modal", function () {
      if (modalArchivoIframe) {
        modalArchivoIframe.src = "about:blank";
      }
    });
  }

  const zoomMenos = document.getElementById("mapa-zoom-menos");
  const zoomMas = document.getElementById("mapa-zoom-mas");
  const zoomRestablecer = document.getElementById("mapa-zoom-restablecer");
  if (zoomMenos) {
    zoomMenos.addEventListener("click", function () {
      cambiarZoom(-1);
    });
  }
  if (zoomMas) {
    zoomMas.addEventListener("click", function () {
      cambiarZoom(1);
    });
  }
  if (zoomRestablecer) {
    zoomRestablecer.addEventListener("click", function () {
      if (!zoomEl) {
        return;
      }
      zoomEl.value = "1";
      zoomEl.dispatchEvent(new Event("change"));
    });
  }
  if (vistaRegional) {
    vistaRegional.addEventListener("click", function () {
      cambiarVista("regional");
    });
  }
  if (vistaLocal) {
    vistaLocal.addEventListener("click", function () {
      cambiarVista("local");
    });
  }
  actualizarEtiquetaZoom();

  if (formZip) {
    const botonZip = document.getElementById("zip-boton");
    const textoBoton = botonZip ? botonZip.innerHTML : "";

    function resumenZip() {
      const plantas = document.getElementById("zip-plantas");
      const incluirPlantas = plantas && plantas.checked;
      const totalPlantas = Number(formZip.dataset.totalPlantas || 0);
      const totalPerfiles = Number(formZip.dataset.totalPerfiles || 0);
      const variante = formZip.querySelector(
        'input[name="perfiles"]:checked'
      );
      let perfiles = 0;
      if (variante) {
        perfiles =
          variante.value === "ambos" ? totalPerfiles * 2 : totalPerfiles;
      }
      return {
        plantas: incluirPlantas ? totalPlantas : 0,
        perfiles: perfiles,
      };
    }

    function cantidadMapas() {
      const resumen = resumenZip();
      return resumen.plantas + resumen.perfiles;
    }

    function actualizarResumen() {
      const resumenEl = document.getElementById("zip-resumen");
      if (!resumenEl) {
        return;
      }
      const resumen = resumenZip();
      const total = resumen.plantas + resumen.perfiles;
      if (!total) {
        resumenEl.textContent =
          "El ZIP incluirá catalogo.csv, catalogo.txt y LEEME.txt.";
        return;
      }
      const partes = [];
      if (resumen.plantas) {
        partes.push(
          resumen.plantas +
            " mapa" +
            (resumen.plantas === 1 ? "" : "s") +
            " de planta"
        );
      }
      if (resumen.perfiles) {
        partes.push(
          resumen.perfiles +
            " mapa" +
            (resumen.perfiles === 1 ? "" : "s") +
            " de perfil"
        );
      }
      resumenEl.textContent =
        "El ZIP incluirá " +
        partes.join(" y ") +
        ": " +
        total +
        " PNG + catalogo.csv + catalogo.txt + LEEME.txt." +
        " Zoom de mapas: " +
        zoomPorcentaje() +
        "." +
        (sinLeyendaEl && sinLeyendaEl.checked
          ? " Mapas sin leyenda ni encabezado."
          : "");
    }

    function actualizarVerContenido() {
      const enlace = document.getElementById("zip-ver-contenido");
      if (!enlace) {
        return;
      }
      const plantas = document.getElementById("zip-plantas");
      const variante = formZip.querySelector(
        'input[name="perfiles"]:checked'
      );
      const params = new URLSearchParams({
        plantas: plantas && plantas.checked ? "1" : "0",
        perfiles: variante ? variante.value : "ambos",
      });
      if (sinLeyendaEl && sinLeyendaEl.checked) {
        params.set("sin_leyenda", "1");
      }
      if (zoomEl) {
        params.set("zoom", zoomEl.value);
      }
      const base = enlace.dataset.url || enlace.getAttribute("href") || "";
      try {
        const destino = new URL(base, window.location.origin);
        params.forEach(function (valor, clave) {
          destino.searchParams.set(clave, valor);
        });
        if (!sinLeyendaEl || !sinLeyendaEl.checked) {
          destino.searchParams.delete("sin_leyenda");
        }
        enlace.href = destino.toString();
      } catch (error) {
        enlace.href =
          base + (base.includes("?") ? "&" : "?") + params.toString();
      }
    }

    formZip
      .querySelectorAll('input[type="checkbox"], input[type="radio"]')
      .forEach(function (control) {
        control.addEventListener("change", function () {
          actualizarResumen();
          actualizarVerContenido();
        });
      });

    const botonTodo = document.getElementById("zip-todo");
    const estadoTodo = document.getElementById("zip-todo-estado");
    let temporizadorTodo = null;
    if (botonTodo) {
      botonTodo.addEventListener("click", function () {
        const plantas = document.getElementById("zip-plantas");
        const ambos = document.getElementById("zip-perfil-ambos");
        if (plantas) {
          plantas.checked = true;
        }
        if (ambos) {
          ambos.checked = true;
        }
        actualizarResumen();
        botonTodo.classList.remove("btn-outline-secondary");
        botonTodo.classList.add("btn-success");
        botonTodo.textContent = "Todo seleccionado";
        if (estadoTodo) {
          estadoTodo.classList.remove("d-none");
        }
        window.clearTimeout(temporizadorTodo);
        temporizadorTodo = window.setTimeout(function () {
          botonTodo.classList.remove("btn-success");
          botonTodo.classList.add("btn-outline-secondary");
          botonTodo.textContent = "Seleccionar todo";
          if (estadoTodo) {
            estadoTodo.classList.add("d-none");
          }
        }, 2200);
      });
    }

    if (sinLeyendaEl) {
      sinLeyendaEl.addEventListener("change", function () {
        actualizarResumen();
        actualizarVerContenido();
        recargarMapaActual();
      });
    }

    if (zoomEl) {
      zoomEl.addEventListener("change", function () {
        actualizarEtiquetaZoom();
        actualizarResumen();
        actualizarVerContenido();
        recargarMapaActual();
      });
    }

    actualizarResumen();
    actualizarVerContenido();

    formZip.addEventListener("submit", async function (evento) {
      evento.preventDefault();
      const plantas = document.getElementById("zip-plantas");
      const variante = formZip.querySelector(
        'input[name="perfiles"]:checked'
      );
      const params = new URLSearchParams({
        plantas: plantas && plantas.checked ? "1" : "0",
        perfiles: variante ? variante.value : "ambos",
      });
      if (sinLeyendaEl && sinLeyendaEl.checked) {
        params.set("sin_leyenda", "1");
      }
      if (zoomEl) {
        params.set("zoom", zoomEl.value);
      }
      const base = formZip.dataset.url || "";
      let url;
      try {
        const destino = new URL(base, window.location.origin);
        params.forEach(function (valor, clave) {
          destino.searchParams.set(clave, valor);
        });
        if (!sinLeyendaEl || !sinLeyendaEl.checked) {
          destino.searchParams.delete("sin_leyenda");
        }
        url = destino.toString();
      } catch (error) {
        url = base + (base.includes("?") ? "&" : "?") + params.toString();
      }
      const total = cantidadMapas();

      if (botonZip) {
        botonZip.disabled = true;
        botonZip.innerHTML =
          '<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>Generando…';
      }
      iniciarActividad(
        total > 0
          ? "Generando ZIP con " + total + " mapa" + (total === 1 ? "" : "s") + "…"
          : "Generando ZIP con el CSV…"
      );
      try {
        const blob = await pedir(url, "application/zip");
        descargar(blob, formZip.dataset.nombre || "catalogo.zip");
        terminarActividad();
      } catch (error) {
        fallarActividad(
          "No se pudo generar el ZIP. " +
            (error.message || "Intente nuevamente.")
        );
      } finally {
        if (botonZip) {
          botonZip.disabled = false;
          botonZip.innerHTML = textoBoton;
        }
      }
    });
  }
})();
