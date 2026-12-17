// Gráficos adaptativos de Estadísticas de revisión y Seguimiento de calidad.
(function () {
  "use strict";

  var COLORES = {
    info: "#0d6efd",
    primary: "#0d6efd",
    success: "#198754",
    warning: "#ffc107",
    danger: "#dc3545",
    secondary: "#6c757d",
  };
  var config = {
    responsive: true,
    displaylogo: false,
    displayModeBar: false,
  };
  var fuente = { size: 11 };
  var grilla = "#e9ecef";
  var IDS_GRAFICO = [
    "grafico-tendencia",
    "grafico-aceptacion",
    "grafico-resolucion",
    "grafico-tendencia-calidad",
    "grafico-verificacion",
  ];

  function leerDatos(id) {
    var nodo = document.getElementById(id);
    if (!nodo) {
      return null;
    }
    try {
      return JSON.parse(nodo.textContent || "{}");
    } catch (error) {
      return {};
    }
  }

  function nodosGrafico() {
    return IDS_GRAFICO.map(function (id) {
      return document.getElementById(id);
    }).filter(Boolean);
  }

  function sinDatos(id, mensaje) {
    var nodo = document.getElementById(id);
    if (!nodo) {
      return;
    }
    nodo.innerHTML =
      '<div class="estadistica-vacia">' +
      (mensaje || "Sin datos para los filtros seleccionados.") +
      "</div>";
  }

  function plotlyDisponible() {
    var nodos = nodosGrafico();
    if (!nodos.length) {
      return false;
    }
    if (window.Plotly) {
      return true;
    }
    nodos.forEach(function (nodo) {
      sinDatos(nodo.id, "No se pudo cargar el motor de gráficos.");
    });
    return false;
  }

  function layoutBase(extra) {
    return Object.assign(
      {
        margin: { l: 44, r: 14, t: 12, b: 36 },
        paper_bgcolor: "#ffffff",
        plot_bgcolor: "#ffffff",
        font: fuente,
        hovermode: "closest",
        xaxis: { gridcolor: grilla, zeroline: false, automargin: true },
        yaxis: {
          gridcolor: grilla,
          zeroline: false,
          rangemode: "tozero",
          tickformat: "d",
          automargin: true,
        },
      },
      extra || {}
    );
  }

  function dibujarTendencia(id, filas, series, tituloEje) {
    if (!document.getElementById(id)) {
      return;
    }
    filas = (filas || []).slice().reverse();
    if (!filas.length) {
      sinDatos(id, "Sin datos en el período.");
      return;
    }
    var periodos = filas.map(function (fila) {
      return fila.periodo;
    });
    var trazas = series.map(function (serie) {
      return {
        type: "bar",
        name: serie.nombre,
        x: periodos,
        y: filas.map(function (fila) {
          return Number(fila[serie.campo] || 0);
        }),
        marker: { color: COLORES[serie.color] || COLORES.info },
        hovertemplate:
          "%{x}<br>" + serie.nombre + ": %{y}<extra></extra>",
      };
    });
    window.Plotly.newPlot(
      id,
      trazas,
      layoutBase({
        barmode: "group",
        bargap: 0.24,
        legend: {
          orientation: "h",
          x: 0,
          y: 1.1,
          xanchor: "left",
          yanchor: "bottom",
        },
        margin: { l: 44, r: 14, t: 32, b: 36 },
        yaxis: {
          title: tituloEje || "Cantidad",
          gridcolor: grilla,
          zeroline: false,
          rangemode: "tozero",
          tickformat: "d",
          automargin: true,
        },
      }),
      config
    );
  }

  function dibujarHistograma(id, filas, tituloVacio) {
    if (!document.getElementById(id)) {
      return;
    }
    var total = (filas || []).reduce(function (suma, fila) {
      return suma + Number(fila.cantidad || 0);
    }, 0);
    if (!filas || !filas.length || total <= 0) {
      sinDatos(id, tituloVacio || "Sin datos suficientes.");
      return;
    }
    var etiquetas = filas.map(function (fila) {
      return fila.etiqueta;
    });
    var valores = filas.map(function (fila) {
      return Number(fila.cantidad || 0);
    });
    window.Plotly.newPlot(
      id,
      [
        {
          type: "bar",
          x: etiquetas,
          y: valores,
          text: valores.map(String),
          textposition: "auto",
          marker: { color: COLORES.info },
          hovertemplate: "%{x}<br>Cantidad: %{y}<extra></extra>",
        },
      ],
      layoutBase({
        margin: { l: 42, r: 12, t: 8, b: 38 },
        bargap: 0.2,
        xaxis: { gridcolor: grilla, zeroline: false, automargin: true },
        yaxis: {
          title: "Cantidad",
          gridcolor: grilla,
          zeroline: false,
          rangemode: "tozero",
          tickformat: "d",
          automargin: true,
        },
      }),
      config
    );
  }

  function dibujarRevision() {
    var datos = leerDatos("estadisticas-datos");
    if (!datos) {
      return;
    }
    var histogramas = datos.histogramas || {};
    dibujarTendencia(
      "grafico-tendencia",
      datos.tendencia || [],
      [
        { campo: "notificadas", nombre: "Notificadas", color: "info" },
        { campo: "aceptadas", nombre: "Aceptadas", color: "success" },
        { campo: "cerradas", nombre: "Cerradas", color: "secondary" },
      ],
      "Solicitudes"
    );
    dibujarHistograma(
      "grafico-aceptacion",
      histogramas.aceptacion,
      "Sin tiempos de aceptación."
    );
    dibujarHistograma(
      "grafico-resolucion",
      histogramas.resolucion,
      "Sin tiempos de resolución."
    );
  }

  function dibujarCalidad() {
    var datos = leerDatos("calidad-estadisticas-datos");
    if (!datos) {
      return;
    }
    var histogramas = datos.histogramas || {};
    dibujarTendencia(
      "grafico-tendencia-calidad",
      datos.tendencia || [],
      [
        { campo: "episodios", nombre: "Episodios", color: "info" },
        { campo: "confirmados", nombre: "Confirmados", color: "success" },
        { campo: "discrepancias", nombre: "Discrepancias", color: "danger" },
        { campo: "pendientes", nombre: "Pendientes", color: "warning" },
      ],
      "Episodios"
    );
    dibujarHistograma(
      "grafico-verificacion",
      histogramas.verificacion,
      "Sin tiempos de verificación."
    );
  }

  if (!plotlyDisponible()) {
    return;
  }
  dibujarRevision();
  dibujarCalidad();
})();
