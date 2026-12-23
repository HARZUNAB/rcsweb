// Utilidades compartidas por todas las páginas.
(function () {
  "use strict";

  // Fechas dd/mm/aaaa con calendario local (Flatpickr).
  if (window.flatpickr) {
    if (window.flatpickr.l10ns && window.flatpickr.l10ns.es) {
      window.flatpickr.localize(window.flatpickr.l10ns.es);
    }
    window.flatpickr("[data-datepicker]", {
      dateFormat: "d/m/Y",
      allowInput: true,
      locale: "es",
    });
  }

  // Sincroniza checkboxes de fuentes con archivos y fuente principal.
  function sincronizarFuentes(form) {
    const radios = Array.from(
      form.querySelectorAll('input[name="primary_source"]')
    );
    if (!radios.length) {
      return;
    }
    form.querySelectorAll('input[id^="incluir_"]').forEach(function (check) {
      const destino = check.id.slice("incluir_".length);
      const archivo = form.querySelector("#" + destino);
      if (archivo) {
        archivo.disabled = !check.checked;
        archivo.required = check.checked;
      }
    });
    radios.forEach(function (radio) {
      const check = form.querySelector("#incluir_" + radio.value);
      radio.disabled = check ? !check.checked : false;
    });
    const habilitados = radios.filter(function (radio) {
      return !radio.disabled;
    });
    if (habilitados.length && !habilitados.some(function (radio) {
      return radio.checked;
    })) {
      habilitados[0].checked = true;
    }
  }

  function sincronizarTodos() {
    document.querySelectorAll("form").forEach(function (form) {
      if (form.querySelector('input[name="primary_source"]')) {
        sincronizarFuentes(form);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", sincronizarTodos);
  document.body.addEventListener("htmx:afterSwap", sincronizarTodos);
  document.body.addEventListener("change", function (evento) {
    const objetivo = evento.target;
    if (objetivo.matches && objetivo.matches('input[id^="incluir_"]')) {
      sincronizarFuentes(objetivo.form);
    }
  });

  // Filas de tabla que abren un detalle (sin botón redundante).
  document.body.addEventListener("click", function (evento) {
    const objetivo = evento.target;
    if (!objetivo.closest || objetivo.closest("a, button")) {
      return;
    }
    const fila = objetivo.closest("tr[data-href]");
    if (fila) {
      window.location = fila.dataset.href;
    }
  });
  document.body.addEventListener("keydown", function (evento) {
    const objetivo = evento.target;
    if (!objetivo.closest) {
      return;
    }
    const fila = objetivo.closest("tr[data-href]");
    if (fila && (evento.key === "Enter" || evento.key === " ")) {
      evento.preventDefault();
      window.location = fila.dataset.href;
    }
  });

  // HTMX: enviar el token CSRF en cada petición no-GET.
  document.body.addEventListener("htmx:configRequest", function (evento) {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta) {
      evento.detail.headers["X-CSRFToken"] = meta.getAttribute("content");
    }
  });

  // Cerrar automáticamente los avisos después de unos segundos.
  document.querySelectorAll(".alert-dismissible").forEach(function (alerta) {
    window.setTimeout(function () {
      if (window.bootstrap && window.bootstrap.Alert) {
        window.bootstrap.Alert.getOrCreateInstance(alerta).close();
      }
    }, 6000);
  });

  // Mantener el log del trabajo al final, también tras cada refresco de HTMX.
  function bajarLog() {
    document.querySelectorAll(".log-panel").forEach(function (panel) {
      panel.scrollTop = panel.scrollHeight;
    });
  }
  document.addEventListener("DOMContentLoaded", bajarLog);
  document.body.addEventListener("htmx:afterSwap", bajarLog);

  // No enviar filtros vacíos: mantiene la URL corta y legible.
  document.querySelectorAll('form#tabla-filtros').forEach(function (form) {
    form.addEventListener("submit", function () {
      form.querySelectorAll('input[name^="f_"]').forEach(function (input) {
        if (!input.value.trim()) {
          input.disabled = true;
        }
      });
    });
  });

  // Modal de eliminación: completar período y acción según el botón.
  document.querySelectorAll("#modalEliminar").forEach(function (modal) {
    modal.addEventListener("show.bs.modal", function (evento) {
      const boton = evento.relatedTarget;
      if (!boton) {
        return;
      }
      const form = modal.querySelector("#form-eliminar");
      if (form && boton.dataset.jobUrl) {
        form.action = boton.dataset.jobUrl;
      }
      const periodo = modal.querySelector("#eliminar-periodo");
      if (periodo) {
        periodo.textContent = boton.dataset.jobPeriod || "";
      }
    });
  });

  // Mostrar/ocultar contraseñas: el botón declara el id del campo.
  document.addEventListener("click", function (evento) {
    const boton = evento.target.closest("[data-toggle-password]");
    if (!boton) {
      return;
    }
    const campo = document.getElementById(boton.dataset.togglePassword);
    if (!campo) {
      return;
    }
    const mostrar = campo.type === "password";
    campo.type = mostrar ? "text" : "password";
    boton.textContent = mostrar ? "Ocultar" : "Ver";
    boton.setAttribute("aria-pressed", String(mostrar));
  });

  // Miniaturas de los listados: apagadas por defecto, se piden al mostrarlas.
  function cargarMiniaturas(contenedor) {
    contenedor.querySelectorAll("img[data-src]").forEach(function (img) {
      if (!img.getAttribute("src")) {
        img.src = img.dataset.src;
      }
    });
  }

  function aplicarMiniaturas(tabla, activo) {
    tabla.classList.toggle("con-miniaturas", activo);
    if (activo) {
      cargarMiniaturas(tabla);
    }
    document.querySelectorAll("[data-toggle-miniaturas]").forEach(function (caja) {
      caja.checked = activo;
    });
  }

  const tablaMiniaturas = document.querySelector("[data-miniaturas-tabla]");
  const interruptorMiniaturas = document.querySelector("[data-toggle-miniaturas]");
  if (tablaMiniaturas && interruptorMiniaturas) {
    let activo = false;
    try {
      activo = window.localStorage.getItem("rcs.miniaturas") === "1";
    } catch (error) {
      activo = false;
    }
    aplicarMiniaturas(tablaMiniaturas, activo);
    interruptorMiniaturas.addEventListener("change", function () {
      activo = interruptorMiniaturas.checked;
      try {
        window.localStorage.setItem("rcs.miniaturas", activo ? "1" : "0");
      } catch (error) {
        // Sin localStorage se mantiene solo durante esta página.
      }
      aplicarMiniaturas(tablaMiniaturas, activo);
    });
  }

  // Vista compacta de la revisión: conserva el modo completo en un interruptor.
  const tablaRevision = document.querySelector("[data-revision-tabla]");
  const interruptorCompacta = document.querySelector("[data-toggle-compacta]");
  if (tablaRevision && interruptorCompacta) {
    let compacta = false;
    try {
      compacta = window.localStorage.getItem("rcs.revision.compacta") === "1";
    } catch (error) {
      compacta = false;
    }
    const aplicarCompacta = function (activo) {
      tablaRevision.classList.toggle("compacta", activo);
      interruptorCompacta.checked = activo;
    };
    aplicarCompacta(compacta);
    interruptorCompacta.addEventListener("change", function () {
      compacta = interruptorCompacta.checked;
      try {
        window.localStorage.setItem(
          "rcs.revision.compacta",
          compacta ? "1" : "0"
        );
      } catch (error) {
        // Sin localStorage se mantiene solo durante esta página.
      }
      aplicarCompacta(compacta);
    });
  }

  document.querySelectorAll("[data-toggle-miniaturas-fila]").forEach(function (boton) {
    boton.addEventListener("click", function () {
      const celda = boton.closest("td");
      const caja = celda && celda.querySelector("[data-miniaturas-fila]");
      if (!caja) {
        return;
      }
      const abrir = !caja.classList.contains("abierta");
      caja.classList.toggle("abierta", abrir);
      const etiqueta = abrir ? "Ocultar miniaturas" : "Ver miniaturas";
      if (boton.classList.contains("btn-miniaturas-icono")) {
        boton.setAttribute("aria-label", etiqueta);
        boton.setAttribute("title", etiqueta);
      } else {
        boton.textContent = etiqueta;
      }
      boton.setAttribute("aria-expanded", String(abrir));
      const tabla = boton.closest("[data-miniaturas-tabla]");
      if (tabla) {
        const abiertas = tabla.querySelectorAll(".miniaturas-fila.abierta").length;
        tabla.classList.toggle("con-miniaturas-fila", abiertas > 0);
      }
      if (abrir) {
        cargarMiniaturas(caja);
      }
    });
  });
})();

// Aviso de carga para navegaciones internas lentas (paneles, catálogos).
(function () {
  const aviso = document.getElementById("cargando-pagina");
  if (!aviso) {
    return;
  }
  let temporizador = null;

  function mostrar() {
    window.clearTimeout(temporizador);
    temporizador = window.setTimeout(function () {
      aviso.classList.remove("d-none");
    }, 120);
  }

  function ocultar() {
    window.clearTimeout(temporizador);
    aviso.classList.add("d-none");
  }

  function esNavegacion(enlace) {
    if (enlace.hasAttribute("download")) {
      return false;
    }
    if (
      enlace.dataset.url ||
      enlace.classList.contains("js-mapa-ver") ||
      enlace.classList.contains("js-mapa-descargar") ||
      enlace.classList.contains("js-ver-archivo")
    ) {
      return false;
    }
    if (enlace.target && enlace.target !== "_self") {
      return false;
    }
    if (
      enlace.hasAttribute("hx-get") ||
      enlace.hasAttribute("hx-post") ||
      enlace.hasAttribute("hx-put") ||
      enlace.hasAttribute("hx-delete")
    ) {
      return false;
    }
    const href = enlace.getAttribute("href") || "";
    if (
      !href ||
      href.startsWith("#") ||
      href.startsWith("javascript:") ||
      href.startsWith("mailto:") ||
      href.startsWith("tel:")
    ) {
      return false;
    }
    if (
      href.includes("/exportar") ||
      href.includes("/descargar") ||
      href.includes("/pdf") ||
      href.includes("/docx") ||
      href.includes("/mapa.png") ||
      href.includes("/miniatura.png")
    ) {
      return false;
    }
    const url = new URL(enlace.href, window.location.href);
    return url.origin === window.location.origin;
  }

  document.addEventListener("click", function (evento) {
    if (
      evento.defaultPrevented ||
      evento.button !== 0 ||
      evento.metaKey ||
      evento.ctrlKey ||
      evento.shiftKey ||
      evento.altKey
    ) {
      return;
    }
    const enlace = evento.target.closest("a[href]");
    if (!enlace || !esNavegacion(enlace)) {
      return;
    }
    mostrar();
  });

  document.addEventListener("submit", function (evento) {
    if (evento.defaultPrevented) {
      return;
    }
    const formulario = evento.target;
    if (formulario.target && formulario.target !== "_self") {
      return;
    }
    if (
      formulario.hasAttribute("hx-get") ||
      formulario.hasAttribute("hx-post") ||
      formulario.hasAttribute("hx-put") ||
      formulario.hasAttribute("hx-delete")
    ) {
      return;
    }
    const accion = formulario.getAttribute("action") || "";
    if (accion.includes("/exportar")) {
      return;
    }
    if (formulario.dataset.url || formulario.id === "catalogo-zip") {
      return;
    }
    mostrar();
  });

  // Mapa comparativo de un evento sin cruce: se genera solo al pedirlo.
  document.querySelectorAll("[data-mapa-cruce]").forEach(function (boton) {
    const contenedor = boton.parentElement.querySelector(
      "[data-mapa-cruce-contenedor]"
    );
    const imagen = contenedor && contenedor.querySelector(
      "[data-mapa-cruce-img]"
    );
    const estado = boton.parentElement.querySelector(
      "[data-mapa-cruce-estado]"
    );
    const reintentar = estado && estado.querySelector(
      "[data-mapa-cruce-reintentar]"
    );
    if (!imagen) {
      return;
    }

    function cargar(reintento) {
      const src = boton.dataset.src;
      if (!src) {
        return;
      }
      if (estado) {
        estado.classList.add("d-none");
      }
      imagen.classList.remove("d-none");
      delete imagen.dataset.fallido;
      if (reintento) {
        const url = new URL(src, window.location.href);
        url.searchParams.set("reintento", String(Date.now()));
        imagen.src = url.toString();
      } else {
        imagen.src = src;
      }
    }

    imagen.addEventListener("load", function () {
      delete imagen.dataset.fallido;
      imagen.classList.remove("d-none");
      if (estado) {
        estado.classList.add("d-none");
      }
    });
    imagen.addEventListener("error", function () {
      imagen.dataset.fallido = "1";
      imagen.classList.add("d-none");
      if (estado && !contenedor.classList.contains("d-none")) {
        estado.classList.remove("d-none");
      }
    });
    if (reintentar) {
      reintentar.addEventListener("click", function () {
        cargar(true);
      });
    }

    boton.addEventListener("click", function () {
      const mostrando = contenedor.classList.contains("d-none");
      if (mostrando && boton.dataset.src) {
        const sinCargar = !imagen.getAttribute("src");
        const fallido = imagen.dataset.fallido === "1";
        if (sinCargar || fallido) {
          cargar(fallido);
        }
      }
      contenedor.classList.toggle("d-none");
      const visible = !contenedor.classList.contains("d-none");
      if (estado) {
        estado.classList.toggle(
          "d-none",
          !visible || imagen.dataset.fallido !== "1"
        );
      }
      boton.textContent = visible
        ? "Ocultar mapa comparativo"
        : "Ver mapa comparativo";
      boton.setAttribute("aria-expanded", String(visible));
    });
  });

  window.addEventListener("pageshow", ocultar);
  window.addEventListener("load", ocultar);
  window.addEventListener("popstate", ocultar);
  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape") {
      ocultar();
    }
  });
})();
