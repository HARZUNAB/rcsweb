// Marcador de mina cercana para los mapas de Paneles y del detalle.
// La mina se dibuja solo para el evento seleccionado, salvo que el mapa
// reciba una mina fija (detalle del evento).

(function () {
  "use strict";

  const COLOR_MINA = "#6f42c1";
  const BORDE_MINA = "#ffffff";
  const SIMBOLO_MINA = "diamond";

  function numero(valor) {
    const n = Number(valor);
    return Number.isFinite(n) ? n : null;
  }

  function altitudTopo(alongKm, topoP, topoAlt) {
    const along = numero(alongKm);
    if (along === null || !topoP || !topoAlt || topoP.length < 2) {
      return 0;
    }
    let mejor = null;
    let mejorDist = Infinity;
    const limite = Math.min(topoP.length, topoAlt.length);
    for (let i = 0; i < limite; i += 1) {
      const p = numero(topoP[i]);
      if (p === null) {
        continue;
      }
      const distancia = Math.abs(p - along);
      if (distancia < mejorDist) {
        mejorDist = distancia;
        mejor = numero(topoAlt[i]);
      }
    }
    return mejor === null ? 0 : mejor / 1000.0;
  }

  function minaValida(mina) {
    if (!mina) {
      return null;
    }
    const lat = numero(mina.lat);
    const lon = numero(mina.lon);
    if (lat === null || lon === null) {
      return null;
    }
    return Object.assign({}, mina, { lat: lat, lon: lon });
  }

  function textoMina(mina) {
    return (mina && (mina.tooltip || mina.nombre)) || "";
  }

  function marcador() {
    return {
      symbol: SIMBOLO_MINA,
      size: 11,
      color: COLOR_MINA,
      line: { color: BORDE_MINA, width: 1.5 },
    };
  }

  function trazaPlanta(mina) {
    const m = minaValida(mina);
    return {
      type: "scattergeo",
      mode: "markers",
      lat: m ? [m.lat] : [],
      lon: m ? [m.lon] : [],
      text: m ? [textoMina(m)] : [],
      customdata: m ? [m] : [],
      marker: marcador(),
      hoverinfo: "text",
      name: "Mina cercana",
      showlegend: false,
    };
  }

  function trazaPerfil(mina, topoP, topoAlt) {
    const m = minaValida(mina);
    const along = m ? numero(m.along_km) : null;
    const altitud = along === null ? null : altitudTopo(along, topoP, topoAlt);
    return {
      type: "scatter",
      mode: "markers",
      x: along === null ? [] : [along],
      y: altitud === null ? [] : [altitud],
      text: m ? [textoMina(m)] : [],
      customdata: m ? [m] : [],
      marker: marcador(),
      hoverinfo: "text",
      name: "Mina cercana",
      showlegend: false,
    };
  }

  function actualizarPlanta(elemento, indice, mina) {
    if (
      !window.Plotly ||
      !elemento ||
      !elemento.data ||
      indice === null ||
      indice === undefined
    ) {
      return;
    }
    const m = minaValida(mina);
    window.Plotly.restyle(
      elemento,
      {
        lat: [m ? [m.lat] : []],
        lon: [m ? [m.lon] : []],
        text: [m ? [textoMina(m)] : []],
        customdata: [m ? [m] : []],
      },
      [indice]
    );
  }

  function actualizarPerfil(elemento, indice, mina, topoP, topoAlt) {
    if (
      !window.Plotly ||
      !elemento ||
      !elemento.data ||
      indice === null ||
      indice === undefined
    ) {
      return;
    }
    const m = minaValida(mina);
    const along = m ? numero(m.along_km) : null;
    const altitud = along === null ? null : altitudTopo(along, topoP, topoAlt);
    window.Plotly.restyle(
      elemento,
      {
        x: [along === null ? [] : [along]],
        y: [altitud === null ? [] : [altitud]],
        text: [m ? [textoMina(m)] : []],
        customdata: [m ? [m] : []],
      },
      [indice]
    );
  }

  function iconoLeaflet() {
    if (!window.L) {
      return null;
    }
    return window.L.divIcon({
      className: "rcs-mina-icono",
      html: '<span class="rcs-mina-simbolo"></span>',
      iconSize: [14, 14],
      iconAnchor: [7, 7],
    });
  }

  window.RCSMinasMapa = {
    altitudTopo: altitudTopo,
    trazaPlanta: trazaPlanta,
    trazaPerfil: trazaPerfil,
    actualizarPlanta: actualizarPlanta,
    actualizarPerfil: actualizarPerfil,
    iconoLeaflet: iconoLeaflet,
  };
})();
