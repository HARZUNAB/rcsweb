// Comparación visual de la solución preferida y una alternativa en planta y
// perfil. Usa Plotly (zoom/pan nativos) y reutiliza los datos de perfil que ya
// calcula el backend con los servicios de mapas existentes.
(function () {
  "use strict";

  // Encuadre inicial con contexto regional, alineado con mapa_detalle.js.
  const SPAN_MIN_LAT_PLOTLY = 5.0;
  const SPAN_MIN_LON = 8.0;
  const FACTOR_SPAN = 1.2;
  const COLOR_FONDO_PREFERIDA = "#eef4fa";
  const COLOR_BORDE_PREFERIDA = "#0d6efd";
  const COLOR_FONDO_ALTERNATIVA = "#fff1e6";
  const COLOR_BORDE_ALTERNATIVA = "#fd7e14";
  const COLOR_FONDO_ALTERNATIVA_MEJOR = "#fff8e1";
  const COLOR_BORDE_ALTERNATIVA_MEJOR = "#e0a800";

  let promesaPlotly = null;

  function cargarPlotly() {
    if (window.Plotly) {
      return Promise.resolve(window.Plotly);
    }
    if (promesaPlotly) {
      return promesaPlotly;
    }
    const scripts = Array.from(document.querySelectorAll("script[src]"));
    const existente = scripts.find(function (script) {
      return /plotly(?:\.min)?\.js/i.test(script.src || "");
    });
    const origen = existente
      ? existente.src
      : (document.querySelector("[data-plotly-src]") || {}).dataset
          ?.plotlySrc || "/static/vendor/plotly/plotly.min.js";
    promesaPlotly = new Promise(function (resolve, reject) {
      if (window.Plotly) {
        resolve(window.Plotly);
        return;
      }
      const script = document.createElement("script");
      script.src = origen;
      script.async = true;
      script.onload = function () {
        if (window.Plotly) {
          resolve(window.Plotly);
        } else {
          reject(new Error("Plotly no quedó disponible."));
        }
      };
      script.onerror = function () {
        reject(new Error("No se pudo cargar Plotly."));
      };
      document.head.appendChild(script);
    });
    return promesaPlotly;
  }

  function escapar(valor) {
    return String(valor === null || valor === undefined ? "" : valor).replace(
      /[&<>"']/g,
      function (caracter) {
        return {
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        }[caracter];
      }
    );
  }

  function numero(valor) {
    const n = Number(valor);
    return Number.isFinite(n) ? n : null;
  }

  function textoNumero(valor, decimales) {
    const n = numero(valor);
    return n === null ? "—" : n.toFixed(decimales);
  }

  function etiquetaModo(origen) {
    const modo = String((origen || {}).evaluation_mode || "")
      .trim()
      .toLowerCase();
    if (modo === "manual") {
      return "manual";
    }
    if (modo === "automatic" || modo === "automatica" || modo === "auto") {
      return "automático";
    }
    return "sin modo";
  }

  function puntoMapa(origen, etiqueta) {
    const lat = numero(origen && origen.latitude);
    const lon = numero(origen && origen.longitude);
    const prof = numero(origen && origen.depth_km);
    const along = numero(origen && origen.along_km);
    return {
      etiqueta: etiqueta,
      origin_id: String((origen && origen.origin_id) || ""),
      fecha: String((origen && origen.event_time) || ""),
      lat: lat,
      lon: lon,
      prof: prof,
      along_km: along,
      fases: origen ? origen.used_phase_count : null,
      estaciones: origen ? origen.used_station_count : null,
      modo: etiquetaModo(origen),
    };
  }

  function hover(origen, etiqueta) {
    const p = puntoMapa(origen, etiqueta);
    const lineas = [
      "<b>" + escapar(etiqueta) + "</b>",
      escapar(p.origin_id),
    ];
    if (p.fecha) {
      lineas.push("Fecha: " + escapar(p.fecha));
    }
    lineas.push(
      "Lat/Lon: " +
        textoNumero(p.lat, 3) +
        ", " +
        textoNumero(p.lon, 3)
    );
    lineas.push("Profundidad: " + textoNumero(p.prof, 1) + " km");
    lineas.push(
      "Fases: " +
        (p.fases === null ? "—" : escapar(p.fases)) +
        " · Estaciones: " +
        (p.estaciones === null ? "—" : escapar(p.estaciones))
    );
    lineas.push("Modo: " + escapar(p.modo));
    return lineas.join("<br>");
  }

  function trazaPunto(origen, etiqueta, colorFondo, colorBorde, symbol) {
    const p = puntoMapa(origen, etiqueta);
    return {
      type: "scattergeo",
      mode: "markers",
      name: etiqueta,
      lat: p.lat === null ? [] : [p.lat],
      lon: p.lon === null ? [] : [p.lon],
      text: [hover(origen, etiqueta)],
      hovertemplate: "%{text}<extra></extra>",
      marker: {
        size: 15,
        color: colorFondo,
        symbol: symbol,
        line: { color: colorBorde, width: 3 },
      },
      showlegend: true,
      legendgroup: etiqueta,
    };
  }

  function trazaPuntoPerfil(origen, etiqueta, colorFondo, colorBorde, symbol) {
    const p = puntoMapa(origen, etiqueta);
    const valido = p.along_km !== null && p.prof !== null;
    return {
      type: "scatter",
      mode: "markers",
      name: etiqueta,
      x: valido ? [p.along_km] : [],
      y: valido ? [-p.prof] : [],
      text: [hover(origen, etiqueta)],
      hovertemplate: "%{text}<extra></extra>",
      marker: {
        size: 15,
        color: colorFondo,
        symbol: symbol,
        line: { color: colorBorde, width: 3 },
      },
      showlegend: true,
      legendgroup: etiqueta,
    };
  }

  function puntosValidos(lista) {
    return (lista || []).filter(function (p) {
      return p.lat !== null && p.lon !== null;
    });
  }

  function rangoConMargen(minimo, maximo, margenMinimo, porcentaje) {
    if (minimo === undefined || maximo === undefined) {
      return undefined;
    }
    const margen = Math.max(
      margenMinimo,
      Math.abs(maximo - minimo) * porcentaje
    );
    return [minimo - margen, maximo + margen];
  }

  function layoutPlanta(preferida, alternativa) {
    const puntos = puntosValidos([
      puntoMapa(preferida, "Preferida"),
      puntoMapa(alternativa, "Alternativa"),
    ]);
    if (!puntos.length) {
      return null;
    }
    const lats = puntos.map(function (p) {
      return p.lat;
    });
    const lons = puntos.map(function (p) {
      return p.lon;
    });
    const latMin = Math.min.apply(null, lats);
    const latMax = Math.max.apply(null, lats);
    const lonMin = Math.min.apply(null, lons);
    const lonMax = Math.max.apply(null, lons);
    const latSpan = Math.max(
      (latMax - latMin) * FACTOR_SPAN,
      SPAN_MIN_LAT_PLOTLY
    );
    const lonSpan = Math.max(
      (lonMax - lonMin) * FACTOR_SPAN,
      SPAN_MIN_LON
    );
    const latCentro = (latMin + latMax) / 2;
    const lonCentro = (lonMin + lonMax) / 2;
    return {
      margin: { l: 0, r: 0, t: 26, b: 0 },
      geo: {
        showland: true,
        landcolor: "#f1f3f5",
        showcountries: true,
        countrycolor: "#ced4da",
        showcoastlines: true,
        coastlinecolor: "#adb5bd",
        projection: { type: "mercator" },
        lonaxis: { range: [lonCentro - lonSpan / 2, lonCentro + lonSpan / 2] },
        lataxis: { range: [latCentro - latSpan / 2, latCentro + latSpan / 2] },
      },
      showlegend: true,
      legend: {
        orientation: "h",
        x: 0,
        y: 1.04,
        xanchor: "left",
        yanchor: "bottom",
      },
      paper_bgcolor: "#ffffff",
      font: { size: 11 },
    };
  }

  function trazaLineaPlanta(preferida, alternativa) {
    const p1 = puntoMapa(preferida, "Preferida");
    const p2 = puntoMapa(alternativa, "Alternativa");
    if (
      p1.lat === null ||
      p1.lon === null ||
      p2.lat === null ||
      p2.lon === null
    ) {
      return null;
    }
    return {
      type: "scattergeo",
      mode: "lines",
      lat: [p1.lat, p2.lat],
      lon: [p1.lon, p2.lon],
      line: { color: "#6c757d", width: 1.5, dash: "dot" },
      hoverinfo: "skip",
      showlegend: false,
    };
  }

  function layoutPerfil(perfil, preferida, alternativa) {
    const topoP = (perfil && perfil.topo_p) || [];
    const topoAlt = (perfil && perfil.topo_alt) || [];
    const slabP = (perfil && perfil.slab_p) || [];
    const slabDepth = (perfil && perfil.slab_depth) || [];
    const p1 = puntoMapa(preferida, "Preferida");
    const p2 = puntoMapa(alternativa, "Alternativa");
    const xs = [];
    const ys = [];
    topoP.concat(slabP).forEach(function (valor) {
      const n = numero(valor);
      if (n !== null) {
        xs.push(n);
      }
    });
    [p1, p2].forEach(function (p) {
      if (p.along_km !== null) {
        xs.push(p.along_km);
      }
      if (p.prof !== null) {
        ys.push(-p.prof);
      }
    });
    topoAlt.forEach(function (valor) {
      const n = numero(valor);
      if (n !== null) {
        ys.push(n / 1000.0);
      }
    });
    slabDepth.forEach(function (valor) {
      const n = numero(valor);
      if (n !== null) {
        ys.push(-n);
      }
    });
    const xMin = xs.length ? Math.min.apply(null, xs) : undefined;
    const xMax = xs.length ? Math.max.apply(null, xs) : undefined;
    const yMin = ys.length ? Math.min.apply(null, ys) : undefined;
    const yMax = ys.length ? Math.max.apply(null, ys) : undefined;
    return {
      margin: { l: 52, r: 14, t: 26, b: 42 },
      xaxis: {
        title: "Distancia a lo largo del perfil (km)",
        range: rangoConMargen(xMin, xMax, 8, 0.03),
        zeroline: false,
      },
      yaxis: {
        title: "Elevación / Profundidad (km)",
        range: rangoConMargen(yMin, yMax, 6, 0.08),
        zeroline: true,
      },
      showlegend: true,
      legend: {
        orientation: "h",
        x: 0,
        y: 1.04,
        xanchor: "left",
        yanchor: "bottom",
      },
      hovermode: "closest",
      paper_bgcolor: "#ffffff",
      plot_bgcolor: "#ffffff",
      font: { size: 11 },
    };
  }

  function trazasPerfil(
    perfil,
    preferida,
    alternativa,
    fondoAlternativa,
    bordeAlternativa
  ) {
    const trazas = [];
    if (perfil && (perfil.topo_p || []).length) {
      trazas.push({
        type: "scatter",
        mode: "lines",
        x: perfil.topo_p,
        y: (perfil.topo_alt || []).map(function (valor) {
          const n = numero(valor);
          return n === null ? null : n / 1000.0;
        }),
        line: { color: "#b8a37a", width: 1 },
        fill: "tozeroy",
        fillcolor: "rgba(232, 220, 194, 0.55)",
        hoverinfo: "skip",
        name: "Topografía",
        showlegend: true,
      });
    }
    if (perfil && (perfil.slab_p || []).length) {
      trazas.push({
        type: "scatter",
        mode: "lines",
        x: perfil.slab_p,
        y: (perfil.slab_depth || []).map(function (valor) {
          const n = numero(valor);
          return n === null ? null : -n;
        }),
        line: { color: "#1f1f1f", width: 2 },
        hoverinfo: "skip",
        name: "Slab",
        showlegend: true,
      });
    }
    trazas.push(
      trazaPuntoPerfil(
        preferida,
        "Preferida",
        COLOR_FONDO_PREFERIDA,
        COLOR_BORDE_PREFERIDA,
        "circle"
      )
    );
    trazas.push(
      trazaPuntoPerfil(
        alternativa,
        "Alternativa",
        fondoAlternativa,
        bordeAlternativa,
        "diamond"
      )
    );
    return trazas;
  }

  function crearContenedor(contenedor) {
    contenedor.innerHTML =
      '<div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">' +
      '<div class="small text-secondary">Rueda del mouse o botones de Plotly para zoom; arrastre para mover; doble clic para restablecer.</div>' +
      '<div class="mapas-origenes-resumen small"></div>' +
      "</div>" +
      '<div class="row g-3">' +
      '<div class="col-lg-6">' +
      '<div class="small fw-semibold text-secondary text-uppercase mb-1">Planta</div>' +
      '<div class="mapas-origenes-planta border rounded" style="height: 330px;"></div>' +
      "</div>" +
      '<div class="col-lg-6">' +
      '<div class="small fw-semibold text-secondary text-uppercase mb-1">Perfil</div>' +
      '<div class="mapas-origenes-perfil border rounded" style="height: 330px;"></div>' +
      "</div>" +
      "</div>";
    return {
      planta: contenedor.querySelector(".mapas-origenes-planta"),
      perfil: contenedor.querySelector(".mapas-origenes-perfil"),
      resumen: contenedor.querySelector(".mapas-origenes-resumen"),
    };
  }

  function actualizarResumen(resumen, preferida, alternativa, esMejor) {
    if (!resumen) {
      return;
    }
    const p1 = puntoMapa(preferida, "Preferida");
    const p2 = puntoMapa(alternativa, "Alternativa");
    const badgeAlternativa = esMejor
      ? '<span class="badge badge-solucion badge-solucion-alternativa-mejor ms-2 me-1">Alternativa</span>'
      : '<span class="badge badge-solucion badge-solucion-alternativa ms-2 me-1">Alternativa</span>';
    resumen.innerHTML =
      '<span class="badge badge-solucion badge-solucion-preferida me-1">Preferida</span>' +
      escapar(p1.origin_id || "—") +
      ' <span class="text-secondary">· ' +
      escapar(p1.fases === null ? "—" : p1.fases) +
      " fases</span>" +
      badgeAlternativa +
      escapar(p2.origin_id || "—") +
      ' <span class="text-secondary">· ' +
      escapar(p2.fases === null ? "—" : p2.fases) +
      " fases · " +
      escapar(p2.modo) +
      "</span>";
  }

  function limpiar(contenedor) {
    if (!contenedor) {
      return;
    }
    contenedor._rcsMapasToken = (contenedor._rcsMapasToken || 0) + 1;
    if (window.Plotly) {
      contenedor
        .querySelectorAll(".mapas-origenes-planta, .mapas-origenes-perfil")
        .forEach(function (nodo) {
          try {
            window.Plotly.purge(nodo);
          } catch (error) {
            // El nodo ya fue reemplazado.
          }
        });
    }
    contenedor.replaceChildren();
    delete contenedor._rcsDatos;
    delete contenedor._rcsAlternativa;
  }

  function render(contenedor, datos, alternativaId) {
    if (!contenedor || !datos) {
      return;
    }
    const token = (contenedor._rcsMapasToken || 0) + 1;
    contenedor._rcsMapasToken = token;
    contenedor._rcsDatos = datos;
    contenedor._rcsAlternativa = alternativaId || "";
    const alternativas = datos.alternativas || [];
    const preferida = datos.preferida || null;
    const seleccionada =
      alternativas.find(function (item) {
        return item.origin_id === alternativaId;
      }) ||
      datos.mejor_alternativa ||
      alternativas[0] ||
      null;
    if (!preferida || !seleccionada) {
      contenedor.innerHTML =
        '<div class="alert alert-secondary small mb-0">No hay dos soluciones con coordenadas para comparar.</div>';
      return;
    }
    const esAlternativaMejor = Boolean(
      datos.tiene_alternativa_mejor &&
        datos.mejor_alternativa &&
        seleccionada.origin_id === datos.mejor_alternativa.origin_id
    );
    const fondoAlternativa = esAlternativaMejor
      ? COLOR_FONDO_ALTERNATIVA_MEJOR
      : COLOR_FONDO_ALTERNATIVA;
    const bordeAlternativa = esAlternativaMejor
      ? COLOR_BORDE_ALTERNATIVA_MEJOR
      : COLOR_BORDE_ALTERNATIVA;
    const partes = crearContenedor(contenedor);
    actualizarResumen(
      partes.resumen,
      preferida,
      seleccionada,
      esAlternativaMejor
    );
    cargarPlotly()
      .then(function (Plotly) {
        if (contenedor._rcsMapasToken !== token) {
          return;
        }
        const trazasPlanta = [];
        const linea = trazaLineaPlanta(preferida, seleccionada);
        if (linea) {
          trazasPlanta.push(linea);
        }
        trazasPlanta.push(
          trazaPunto(
            preferida,
            "Preferida",
            COLOR_FONDO_PREFERIDA,
            COLOR_BORDE_PREFERIDA,
            "circle"
          )
        );
        trazasPlanta.push(
          trazaPunto(
            seleccionada,
            "Alternativa",
            fondoAlternativa,
            bordeAlternativa,
            "diamond"
          )
        );
        const layoutMapaPlanta = layoutPlanta(preferida, seleccionada);
        if (layoutMapaPlanta) {
          Plotly.react(partes.planta, trazasPlanta, layoutMapaPlanta, {
            responsive: true,
            displaylogo: false,
            scrollZoom: true,
          });
        } else {
          partes.planta.innerHTML =
            '<div class="small text-secondary p-3">Las soluciones no tienen coordenadas válidas para la planta.</div>';
        }

        if (datos.perfil_mapa) {
          const trazas = trazasPerfil(
            datos.perfil_mapa,
            preferida,
            seleccionada,
            fondoAlternativa,
            bordeAlternativa
          );
          const layout = layoutPerfil(
            datos.perfil_mapa,
            preferida,
            seleccionada
          );
          Plotly.react(partes.perfil, trazas, layout, {
            responsive: true,
            displaylogo: false,
            scrollZoom: true,
          });
        } else {
          partes.perfil.innerHTML =
            '<div class="small text-secondary p-3">El evento no tiene perfil de subducción asignado.</div>';
        }
      })
      .catch(function () {
        if (contenedor._rcsMapasToken !== token) {
          return;
        }
        contenedor.innerHTML =
          '<div class="alert alert-warning small mb-0">No se pudo cargar el mapa interactivo.</div>';
      });
  }

  function iniciarAutomaticos() {
    document
      .querySelectorAll("[data-mapas-origenes][data-datos-id]")
      .forEach(function (contenedor) {
        const datosEl = document.getElementById(contenedor.dataset.datosId);
        if (!datosEl) {
          return;
        }
        try {
          render(contenedor, JSON.parse(datosEl.textContent || "{}"));
        } catch (error) {
          contenedor.innerHTML =
            '<div class="alert alert-warning small mb-0">No se pudieron leer los datos del mapa.</div>';
        }
      });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", iniciarAutomaticos);
  } else {
    iniciarAutomaticos();
  }

  window.RCSMapasOrigenes = {
    cargarPlotly: cargarPlotly,
    limpiar: limpiar,
    render: render,
  };
})();
