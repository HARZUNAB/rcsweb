// Barra horizontal superior sincronizada para las tablas que desbordan.
// Evita tener que bajar hasta el final del listado para mover la tabla.
// En los listados extensos también fija la cabecera y el scroll vertical.
(function () {
  "use strict";

  const FILAS_LISTADO_EXTENSO = 20;

  function preparar(contenedor) {
    if (contenedor.dataset.scrollSuperior === "1") {
      return;
    }
    contenedor.dataset.scrollSuperior = "1";

    const tabla = contenedor.querySelector("table");
    if (tabla && esListadoExtenso(contenedor, tabla)) {
      contenedor.classList.add("tabla-listado-scroll");
    }
    const persistente = contenedor.classList.contains("tabla-listado-scroll");

    const barra = document.createElement("div");
    barra.className =
      "tabla-scroll-superior" +
      (persistente ? " tabla-scroll-superior-fijo" : "");
    barra.setAttribute("aria-hidden", "true");
    const espacio = document.createElement("div");
    espacio.className = "tabla-scroll-superior-espacio";
    barra.appendChild(espacio);
    contenedor.parentNode.insertBefore(barra, contenedor);

    let cuadroPendiente = null;

    // El ancho del espaciador replica el de la tabla; la barra solo se muestra
    // cuando realmente hay desborde horizontal.
    function ajustar() {
      if (!tabla) {
        barra.style.display = "none";
        return;
      }
      const ancho = Math.max(tabla.scrollWidth, contenedor.scrollWidth);
      espacio.style.width = ancho + "px";
      barra.style.display =
        ancho > contenedor.clientWidth + 1 ? "block" : "none";
    }

    // En tablas con más de una fila de encabezado (por ejemplo, títulos y
    // filtros en Resultados), cada fila se fija debajo de la anterior.
    function ajustarCabecera() {
      if (!tabla) {
        return;
      }
      // Solo las filas del encabezado directo de la tabla; las tablas
      // anidadas en filas desplegables no deben recibir top inline.
      const filas = tabla.tHead ? Array.from(tabla.tHead.rows) : [];
      let desplazamiento = 0;
      filas.forEach(function (fila) {
        const alto = fila.getBoundingClientRect().height;
        Array.prototype.forEach.call(fila.cells, function (celda) {
          if (persistente) {
            celda.style.top = desplazamiento + "px";
          }
        });
        desplazamiento += alto;
      });
    }

    function actualizarAhora() {
      ajustar();
      ajustarCabecera();
    }

    function programarAjuste() {
      if (cuadroPendiente !== null) {
        return;
      }
      cuadroPendiente = window.requestAnimationFrame(function () {
        cuadroPendiente = null;
        actualizarAhora();
      });
    }

    function sincronizar(origen, destino) {
      if (Math.abs(destino.scrollLeft - origen.scrollLeft) < 1) {
        return;
      }
      destino.scrollLeft = origen.scrollLeft;
    }

    // Sincronización bidireccional entre la barra superior y el contenedor.
    barra.addEventListener("scroll", function () {
      sincronizar(barra, contenedor);
    });

    contenedor.addEventListener("scroll", function () {
      sincronizar(contenedor, barra);
    });

    window.addEventListener("resize", programarAjuste);
    if (window.ResizeObserver) {
      const observador = new ResizeObserver(programarAjuste);
      observador.observe(contenedor);
      if (tabla) {
        observador.observe(tabla);
      }
    }
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(programarAjuste);
    }

    // Guardar referencias para poder actualizar tablas que cambian de filas.
    contenedor._rcsScrollTabla = {
      barra: barra,
      actualizar: actualizarAhora,
      programarAjuste: programarAjuste,
      tabla: tabla,
    };
    actualizarAhora();
  }

  function tieneScrollVerticalExterno(contenedor) {
    if (contenedor.closest(".panel-grupos-scroll")) {
      return true;
    }
    let actual = contenedor.parentElement;
    while (actual && actual !== document.body) {
      const estilo = window.getComputedStyle(actual);
      if (
        (estilo.overflowY === "auto" || estilo.overflowY === "scroll") &&
        estilo.maxHeight !== "none"
      ) {
        return true;
      }
      actual = actual.parentElement;
    }
    return false;
  }

  function esListadoExtenso(contenedor, tabla) {
    if (contenedor.classList.contains("tabla-listado-scroll")) {
      return true;
    }
    if (contenedor.closest(".modal")) {
      return false;
    }
    if (contenedor.dataset.tablaScrollListado === "0") {
      return false;
    }
    if (tieneScrollVerticalExterno(contenedor)) {
      return false;
    }
    let filas = 0;
    Array.prototype.forEach.call(tabla.tBodies, function (cuerpo) {
      filas += cuerpo.rows.length;
    });
    return filas > FILAS_LISTADO_EXTENSO;
  }

  function prepararTodos(raiz) {
    const ambito = raiz || document;
    if (ambito.classList && ambito.classList.contains("table-responsive")) {
      preparar(ambito);
      return;
    }
    ambito.querySelectorAll(".table-responsive").forEach(preparar);
  }

  function actualizar(contenedor) {
    if (!contenedor) {
      return;
    }
    if (contenedor.dataset.scrollSuperior !== "1") {
      preparar(contenedor);
      return;
    }
    if (contenedor._rcsScrollTabla) {
      contenedor._rcsScrollTabla.actualizar();
    }
  }

  function inicializar() {
    prepararTodos(document);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", inicializar);
  } else {
    inicializar();
  }

  document.addEventListener("htmx:afterSwap", function (evento) {
    const destino =
      evento.detail && evento.detail.target ? evento.detail.target : document;
    prepararTodos(destino);
  });

  window.RCSTablasScroll = {
    actualizar: actualizar,
    prepararTodos: prepararTodos,
  };
})();
