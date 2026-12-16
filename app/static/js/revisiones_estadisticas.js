// Gráficos compactos de Estadísticas de revisión.
(function () {
  "use strict";

  var datosEl = document.getElementById("estadisticas-datos");
  if (!datosEl) {
    return;
  }
  var datos = {};
  try {
    datos = JSON.parse(datosEl.textContent || "{}");
  } catch (error) {
    datos = {};
  }
  var config = {
    responsive: true,
    displaylogo: false,
    displayModeBar: false,
  };
  var fuente = { size: 11 };
  var grilla = "#e9ecef";

  function sinDatos(id, mensaje) {
    var nodo = document.getElementById(id);
    if (!nodo) {
      return;
    }
    nodo.innerHTML =
      '<div class="text-secondary small py-5 text-center">' +
      (mensaje || "Sin datos para los filtros seleccionados.") +
      "</div>";
  }

  function plotlyDisponible() {
    if (window.Plotly) {
      return true;
    }
    [
      "grafico-tendencia",
      "grafico-motivos",
      "grafico-analistas",
      "grafico-aceptacion",
      "grafico-resolucion",
    ].forEach(function (id) {
      sinDatos(id, "No se pudo cargar el motor de gráficos.");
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
        xaxis: { gridcolor: grilla, zeroline: false },
        yaxis: { gridcolor: grilla, zeroline: false },
      },
      extra || {}
    );
  }

  function dibujarTendencia() {
    var filas = (datos.tendencia || []).slice().reverse();
    if (!filas.length) {
      sinDatos("grafico-tendencia", "Sin datos en el período.");
      return;
    }
    var periodos = filas.map(function (fila) {
      return fila.periodo;
    });
    var series = [
      { campo: "notificadas", nombre: "Notificadas", color: "#0d6efd" },
      { campo: "aceptadas", nombre: "Aceptadas", color: "#198754" },
      { campo: "cerradas", nombre: "Cerradas", color: "#6c757d" },
    ];
    var trazas = series.map(function (serie) {
      return {
        type: "bar",
        name: serie.nombre,
        x: periodos,
        y: filas.map(function (fila) {
          return Number(fila[serie.campo] || 0);
        }),
        marker: { color: serie.color },
        hovertemplate:
          "%{x}<br>" +
          serie.nombre +
          ": %{y}<extra></extra>",
      };
    });
    window.Plotly.newPlot(
      "grafico-tendencia",
      trazas,
      layoutBase({
        barmode: "group",
        bargap: 0.2,
        legend: {
          orientation: "h",
          x: 0,
          y: 1.08,
          xanchor: "left",
          yanchor: "bottom",
        },
        margin: { l: 44, r: 14, t: 28, b: 36 },
        yaxis: {
          title: "Solicitudes",
          gridcolor: grilla,
          zeroline: false,
          rangemode: "tozero",
        },
      }),
      config
    );
  }

  function dibujarMotivos() {
    var filas = (datos.por_motivo || []).slice(0, 8).reverse();
    if (!filas.length) {
      sinDatos("grafico-motivos");
      return;
    }
    var etiquetas = filas.map(function (fila) {
      return fila.etiqueta;
    });
    var valores = filas.map(function (fila) {
      return Number(fila.eventos || 0);
    });
    window.Plotly.newPlot(
      "grafico-motivos",
      [
        {
          type: "bar",
          orientation: "h",
          x: valores,
          y: etiquetas,
          text: valores.map(String),
          textposition: "auto",
          marker: { color: "#0d6efd" },
          hovertemplate:
            "%{y}<br>Eventos: %{x}<extra></extra>",
        },
      ],
      layoutBase({
        margin: { l: 150, r: 18, t: 8, b: 32 },
        xaxis: {
          title: "Eventos",
          gridcolor: grilla,
          zeroline: false,
          rangemode: "tozero",
        },
        yaxis: { gridcolor: grilla, zeroline: false },
      }),
      config
    );
  }

  function dibujarHistograma(id, filas, tituloVacio) {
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
          marker: { color: "#0d6efd" },
          hovertemplate:
            "%{x}<br>Solicitudes: %{y}<extra></extra>",
        },
      ],
      layoutBase({
        margin: { l: 42, r: 12, t: 8, b: 34 },
        bargap: 0.18,
        xaxis: { gridcolor: grilla, zeroline: false },
        yaxis: {
          title: "Solicitudes",
          gridcolor: grilla,
          zeroline: false,
          rangemode: "tozero",
        },
      }),
      config
    );
  }

  function dibujarAnalistas() {
    var filas = (datos.por_analista || []).slice(0, 10).reverse();
    if (!filas.length) {
      sinDatos("grafico-analistas");
      return;
    }
    var nombres = filas.map(function (fila) {
      return fila.analista;
    });
    var segmentos = [
      { campo: "borradores", nombre: "Borradores", color: "#adb5bd" },
      { campo: "notificadas", nombre: "Pendientes", color: "#ffc107" },
      { campo: "en_proceso", nombre: "En proceso", color: "#0d6efd" },
      { campo: "cerradas", nombre: "Cerradas", color: "#198754" },
    ];
    var trazas = segmentos.map(function (segmento) {
      return {
        type: "bar",
        orientation: "h",
        name: segmento.nombre,
        y: nombres,
        x: filas.map(function (fila) {
          return Number(fila[segmento.campo] || 0);
        }),
        marker: { color: segmento.color },
        hovertemplate:
          "%{y}<br>" +
          segmento.nombre +
          ": %{x}<extra></extra>",
      };
    });
    window.Plotly.newPlot(
      "grafico-analistas",
      trazas,
      layoutBase({
        barmode: "stack",
        margin: { l: 110, r: 14, t: 28, b: 32 },
        legend: {
          orientation: "h",
          x: 0,
          y: 1.1,
          xanchor: "left",
          yanchor: "bottom",
        },
        xaxis: {
          title: "Solicitudes",
          gridcolor: grilla,
          zeroline: false,
          rangemode: "tozero",
        },
        yaxis: { gridcolor: grilla, zeroline: false },
      }),
      config
    );
  }

  if (!plotlyDisponible()) {
    return;
  }
  var histogramas = datos.histogramas || {};
  dibujarTendencia();
  dibujarMotivos();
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
  dibujarAnalistas();
})();
