// Paneles: planta del grupo seleccionado, perfil y viñeta del evento.
(function () {
  "use strict";

  const panelListadoEl = document.getElementById("panel-listado");
  const datosEl = document.getElementById("panel-datos");
  const graficosEl = document.getElementById("panel-perfiles-grafico");
  const mapaEl = document.getElementById("panel-mapa");
  const perfilEl = document.getElementById("panel-perfil");
  if (!mapaEl) {
    return;
  }

  const urlDatos = panelListadoEl
    ? panelListadoEl.dataset.urlDatos || ""
    : "";
  let datos = null;
  let graficos = {};
  const graficosPendientes = {};

  function decodificarDatosPanel(payload) {
    if (!payload || Array.isArray(payload.eventos) === false) {
      return payload;
    }
    const campos = payload.campos_evento || [];
    if (!campos.length) {
      return payload;
    }
    const defectos = payload.defectos_evento || {};
    const eventos = payload.eventos.map(function (fila) {
      const evento = {};
      campos.forEach(function (campo) {
        if (!Object.prototype.hasOwnProperty.call(defectos, campo)) {
          evento[campo] = null;
          return;
        }
        const valor = defectos[campo];
        if (Array.isArray(valor)) {
          evento[campo] = [];
        } else if (valor && typeof valor === "object") {
          evento[campo] = {};
        } else {
          evento[campo] = valor;
        }
      });
      if (Array.isArray(fila)) {
        for (let i = 0; i < fila.length; i += 2) {
          const campo = campos[fila[i]];
          if (campo) {
            evento[campo] = fila[i + 1];
          }
        }
      } else if (fila && typeof fila === "object") {
        Object.keys(fila).forEach(function (campo) {
          evento[campo] = fila[campo];
        });
      }
      return evento;
    });
    const resultado = Object.assign({}, payload);
    resultado.eventos = eventos;
    return resultado;
  }

  try {
    graficos = graficosEl ? JSON.parse(graficosEl.textContent || "{}") : {};
    if (datosEl) {
      datos = JSON.parse(datosEl.textContent || "null");
    }
  } catch (error) {
    graficos = {};
    datos = null;
  }
  if (datos && !Array.isArray(datos.eventos)) {
    datos = null;
  }
  if (!datos && !urlDatos) {
    return;
  }

  const mapaTitulo = document.getElementById("panel-mapa-titulo");
  const mapaDetalle = document.getElementById("panel-mapa-detalle");
  const mapaVacio = document.getElementById("panel-mapa-vacio");
  const perfilTitulo = document.getElementById("panel-perfil-titulo");
  const perfilVacio = document.getElementById("panel-perfil-vacio");
  const perfilDetalle = document.getElementById("panel-perfil-detalle");
  const historicoCheckbox = document.getElementById("panel-historico");
  const historicoEstado = document.getElementById("panel-historico-estado");
  const historicoTexto = document.getElementById("panel-historico-texto");
  const detalleEventoEl = document.getElementById("panel-evento-contenido");
  const cerrarEventoEl = document.getElementById("panel-cerrar-evento");
  const urlHistorico = perfilEl
    ? perfilEl.dataset.urlHistorico || ""
    : "";
  const urlGraficoPerfilBase = perfilEl
    ? perfilEl.dataset.urlGrafico || ""
    : "";
  const urlRegiones = mapaEl ? mapaEl.dataset.urlRegiones || "" : "";
  let regionesChile = null;
  let regionesCargadas = false;
  let cargandoRegiones = false;
  const gruposEl = document.getElementById("panel-grupos");
  const tbody = document.getElementById("panel-eventos");
  const titulo = document.getElementById("panel-grupo-titulo");
  const detalle = document.getElementById("panel-grupo-detalle");
  const total = document.getElementById("panel-grupo-total");
  const aviso = document.getElementById("panel-eventos-aviso");
  const soloSospechosos = document.getElementById("panel-sospechosos");
  const soloCruce = document.getElementById("panel-solo-cruce");
  const filtroAnalista = document.getElementById("panel-filtro-analista");
  const filtrosConteo = document.getElementById("panel-filtros-conteo");
  const limpiarFiltros = document.getElementById("panel-limpiar-filtros");
  const tarjetaTotal = document.getElementById("panel-total");
  const tarjetaConPerfil = document.getElementById("panel-con-perfil");
  const tarjetaSinPerfil = document.getElementById("panel-sin-perfil");
  const tarjetaPercibidos = document.getElementById(
    "panel-percibidos-total"
  );
  const tarjetaSospechosos = document.getElementById(
    "panel-sospechosos-total"
  );
  const listadoEl = document.getElementById("panel-listado");
  const filtrosEl = document.getElementById("panel-filtros");
  const seleccionadosCount = document.getElementById("panel-seleccionados-count");
  const botonDescargarTodo = document.getElementById("panel-descargar-todo");
  const botonDescargarFiltrado = document.getElementById("panel-descargar-filtrado");
  const botonDescargarSeleccionados = document.getElementById(
    "panel-descargar-seleccionados"
  );
  const seleccionarTodos = document.getElementById("panel-seleccionar-todos");
  const jobId = listadoEl ? listadoEl.dataset.jobId || "" : "";
  const dataset = listadoEl ? listadoEl.dataset.dataset || "" : "";
  const puedeAnalizarSenal =
    listadoEl && listadoEl.dataset.puedeAnalizarSenal === "1";
  const LIMITE = 200;
  const seleccionados = new Set();
  const CLAVE_SELECCION =
    "rcs-paneles-seleccion:" + jobId + ":" + dataset;
  const historicos = {};
  let mostrarHistorico = false;
  let cargandoHistorico = false;
  let temporizadorPrevio = null;
  const CLAVE_HISTORICO = "rcs-paneles-historico";

  try {
    mostrarHistorico =
      window.localStorage.getItem(CLAVE_HISTORICO) === "1";
  } catch (error) {
    mostrarHistorico = false;
  }
  if (historicoCheckbox) {
    historicoCheckbox.checked = mostrarHistorico;
  }

  const estado = {
    grupo: null,
    evento: null,
    solo: false,
    soloCruce: false,
    analista: filtroAnalista ? filtroAnalista.value : "",
    trazaMapa: null,
    trazaPerfil: null,
    trazaMinaMapa: null,
    trazaMinaPerfil: null,
  };

  function idsValidos() {
    return new Set(
      (datos.eventos || []).map(function (evento) {
        return String(evento.id);
      })
    );
  }

  function cargarSeleccion() {
    try {
      const guardados = JSON.parse(
        window.sessionStorage.getItem(CLAVE_SELECCION) || "[]"
      );
      if (!Array.isArray(guardados)) {
        return;
      }
      const validos = idsValidos();
      guardados.map(String).forEach(function (id) {
        if (validos.has(id)) {
          seleccionados.add(id);
        }
      });
    } catch (error) {
      // Sin almacenamiento: la selección empieza vacía.
    }
  }

  function guardarSeleccion() {
    try {
      window.sessionStorage.setItem(
        CLAVE_SELECCION,
        JSON.stringify(Array.from(seleccionados))
      );
    } catch (error) {
      // Sin almacenamiento: la selección sigue en memoria.
    }
  }

  const COLORES_TIPO = {
    no_actualizado: "#fd7e14",
    repetido: "#6f42c1",
    "": "#0d6efd",
  };
  const ETIQUETAS_TIPO = {
    no_actualizado: "No actualizado",
    repetido: "Repetido",
  };
  function esc(valor) {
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

  function analistaEvento(evento) {
    return String(
      evento.analista || evento.analista_canonico || ""
    ).trim();
  }

  function urlConFiltros(url, evento) {
    if (!url) {
      return url;
    }
    try {
      const destino = new URL(url, window.location.origin);
      const volver = destino.searchParams.get("volver");
      if (!volver) {
        return url;
      }
      const base = new URL(volver, window.location.origin);
      if (estado.grupo) {
        base.searchParams.set("grupo", estado.grupo.tipo);
        base.searchParams.set("ident", estado.grupo.id);
      }
      if (estado.analista) {
        base.searchParams.set("analista", estado.analista);
      } else {
        base.searchParams.delete("analista");
      }
      if (estado.soloCruce) {
        base.searchParams.set("cruce", "1");
      } else {
        base.searchParams.delete("cruce");
      }
      if (estado.solo) {
        base.searchParams.set("sospechosos", "1");
      } else {
        base.searchParams.delete("sospechosos");
      }
      if (evento && evento.id) {
        base.searchParams.set("sel", evento.id);
      }
      destino.searchParams.set(
        "volver",
        base.pathname + base.search + base.hash
      );
      return destino.pathname + destino.search + destino.hash;
    } catch (error) {
      return url;
    }
  }

  function etiquetaFuente(evento) {
    if (!evento) {
      return "";
    }
    if (typeof evento === "string") {
      return evento;
    }
    return evento.fuente_etiqueta || evento.fuente || "";
  }

  function identificadorEvento(evento) {
    const fuente = String(evento.fuente || "");
    const interno = String(evento.evento || "");
    const idFuente = String(evento.id_evento_fuente || "");
    if (idFuente) {
      return (
        '<span class="text-nowrap" title="Fuente: ' +
        esc(fuente) +
        '">' +
        esc(idFuente) +
        "</span>" +
        (interno
          ? '<div class="small text-secondary text-nowrap">' +
            esc(interno) +
            "</div>"
          : "")
      );
    }
    if (interno) {
      return (
        '<span class="text-nowrap" title="Fuente: ' +
        esc(fuente) +
        ' · sin ID propio">' +
        esc(interno) +
        "</span>"
      );
    }
    return '<span class="text-secondary">—</span>';
  }

  function eventosGrupo() {
    if (!estado.grupo) {
      return [];
    }
    return datos.eventos.filter(function (evento) {
      if (estado.grupo.tipo === "perfil") {
        return evento.perfil === estado.grupo.id;
      }
      return evento.territorio === estado.grupo.id;
    });
  }

  function cumpleFiltros(evento) {
    if (estado.solo && !evento.sospechoso) {
      return false;
    }
    if (estado.soloCruce && evento.cruce_eventquery !== "con_cruce") {
      return false;
    }
    if (estado.analista === "__sin__" && analistaEvento(evento)) {
      return false;
    }
    if (
      estado.analista &&
      estado.analista !== "__sin__" &&
      analistaEvento(evento) !== estado.analista
    ) {
      return false;
    }
    return true;
  }

  function eventosVisibles() {
    return eventosGrupo().filter(cumpleFiltros);
  }

  function esPercibido(evento) {
    return (
      String((evento && evento.percibido) || "").trim().toUpperCase() === "S"
    );
  }

  function eventosParaPlot(eventos) {
    return eventos.slice().sort(function (a, b) {
      return (esPercibido(a) ? 1 : 0) - (esPercibido(b) ? 1 : 0);
    });
  }

  function eventoMinaVisible(eventos) {
    if (!estado.evento) {
      return null;
    }
    const lista = eventos || eventosVisibles();
    return lista.some(function (evento) {
      return evento.id === estado.evento.id;
    })
      ? estado.evento
      : null;
  }

  const ESTADOS_SOLICITUD = [
    {
      clave: "borrador",
      etiqueta: "Borrador",
      corto: "Borr.",
      clase: "text-bg-secondary",
    },
    {
      clave: "notificada",
      etiqueta: "Notificada",
      corto: "Notif.",
      clase: "text-bg-warning text-dark",
    },
    {
      clave: "en_proceso",
      etiqueta: "En proceso",
      corto: "Proc.",
      clase: "text-bg-primary",
    },
    {
      clave: "cerrada",
      etiqueta: "Cerrada",
      corto: "Cerr.",
      clase: "text-bg-success",
    },
  ];

  function contarSolicitudes(eventos) {
    const conteo = {
      borrador: 0,
      notificada: 0,
      en_proceso: 0,
      cerrada: 0,
    };
    const vistos = new Set();
    (eventos || []).forEach(function (evento) {
      const solicitudes =
        evento && Array.isArray(evento.revision_solicitudes)
          ? evento.revision_solicitudes
          : [];
      solicitudes.forEach(function (solicitud) {
        if (!solicitud) {
          return;
        }
        const id = solicitud.id;
        if (id === null || id === undefined) {
          return;
        }
        const claveId = String(id);
        if (vistos.has(claveId)) {
          return;
        }
        const estado = String(solicitud.estado || "");
        if (!Object.prototype.hasOwnProperty.call(conteo, estado)) {
          return;
        }
        vistos.add(claveId);
        conteo[estado] += 1;
      });
    });
    return conteo;
  }

  function htmlResumenSolicitudes(eventos, compacto, vacio) {
    const conteo = contarSolicitudes(eventos || []);
    const total = ESTADOS_SOLICITUD.reduce(function (suma, estado) {
      return suma + (conteo[estado.clave] || 0);
    }, 0);
    if (!total) {
      return (
        '<span class="text-secondary">' + esc(vacio || "—") + "</span>"
      );
    }
    const chips = ESTADOS_SOLICITUD.filter(function (estado) {
      return (conteo[estado.clave] || 0) > 0;
    })
      .map(function (estado) {
        const cantidad = conteo[estado.clave];
        const titulo = estado.etiqueta + ": " + cantidad;
        return (
          '<span class="badge ' +
          estado.clase +
          '" title="' +
          esc(titulo) +
          '" aria-label="' +
          esc(titulo) +
          '">' +
          esc(compacto ? estado.corto : estado.etiqueta) +
          " " +
          cantidad +
          "</span>"
        );
      })
      .join("");
    return (
      '<span class="d-inline-flex flex-wrap align-items-center gap-1">' +
      chips +
      "</span>"
    );
  }

  function resumenGrupo(eventos) {
    const resumen = {
      eventos: 0,
      con_cruce: 0,
      no_actualizados: 0,
      repetidos: 0,
      sospechosos: 0,
      altas: 0,
      percibidos: 0,
      tiene_percibidos: false,
    };
    eventos.forEach(function (evento) {
      resumen.eventos += 1;
      if (evento.cruce_eventquery === "con_cruce") {
        resumen.con_cruce += 1;
      }
      if (evento.tipo_observacion === "no_actualizado") {
        resumen.no_actualizados += 1;
      } else if (evento.tipo_observacion === "repetido") {
        resumen.repetidos += 1;
      }
      if (evento.sospechoso) {
        resumen.sospechosos += 1;
      }
      if (evento.revision === "Alta") {
        resumen.altas += 1;
      }
      const percibido = String(evento.percibido || "").trim();
      if (percibido) {
        resumen.tiene_percibidos = true;
      }
      if (percibido.toUpperCase() === "S") {
        resumen.percibidos += 1;
      }
    });
    return resumen;
  }

  function urlGrupoConFiltros(url) {
    if (!url) {
      return url;
    }
    try {
      const destino = new URL(url, window.location.origin);
      if (estado.soloCruce) {
        destino.searchParams.set("cruce", "1");
      } else {
        destino.searchParams.delete("cruce");
      }
      if (estado.solo) {
        destino.searchParams.set("sospechosos", "1");
      } else {
        destino.searchParams.delete("sospechosos");
      }
      if (estado.analista) {
        destino.searchParams.set("analista", estado.analista);
      } else {
        destino.searchParams.delete("analista");
      }
      return destino.pathname + destino.search + destino.hash;
    } catch (error) {
      return url;
    }
  }

  function actualizarGrupos() {
    const filtrados = datos.eventos.filter(cumpleFiltros);
    const porPerfil = {};
    const porTerritorio = {};
    filtrados.forEach(function (evento) {
      const resumen = evento.perfil
        ? porPerfil[evento.perfil] || (porPerfil[evento.perfil] = [])
        : evento.territorio
          ? porTerritorio[evento.territorio] ||
            (porTerritorio[evento.territorio] = [])
          : null;
      if (resumen) {
        resumen.push(evento);
      }
    });
    document.querySelectorAll(".fila-panel").forEach(function (fila) {
      const tipo = fila.dataset.grupo;
      const id = fila.dataset.id;
      const eventos = tipo === "perfil" ? porPerfil[id] : porTerritorio[id];
      const resumen = resumenGrupo(eventos || []);
      fila.querySelectorAll("[data-campo]").forEach(function (celda) {
        const campo = celda.dataset.campo;
        if (campo === "solicitudes") {
          celda.innerHTML = htmlResumenSolicitudes(
            eventos || [],
            true,
            "—"
          );
          return;
        }
        if (campo === "percibidos") {
          celda.textContent = resumen.tiene_percibidos
            ? resumen.percibidos
            : "—";
          return;
        }
        celda.textContent =
          resumen[campo] === undefined ? "0" : resumen[campo];
      });
      fila.classList.toggle("opacity-50", resumen.eventos === 0);
      const enlace = fila.querySelector("[data-ver-grupo]");
      if (enlace) {
        enlace.href = urlGrupoConFiltros(enlace.href);
      }
    });
    if (tarjetaTotal) {
      tarjetaTotal.textContent = filtrados.length;
    }
    if (tarjetaPercibidos) {
      tarjetaPercibidos.textContent =
        "Percibidos: " +
        filtrados.filter(function (evento) {
          return String(evento.percibido || "").trim().toUpperCase() === "S";
        }).length;
    }
    if (tarjetaConPerfil) {
      tarjetaConPerfil.textContent = filtrados.filter(function (evento) {
        return Boolean(evento.perfil);
      }).length;
    }
    if (tarjetaSinPerfil) {
      tarjetaSinPerfil.textContent = filtrados.filter(function (evento) {
        return !evento.perfil;
      }).length;
    }
    if (tarjetaSospechosos) {
      tarjetaSospechosos.textContent = filtrados.filter(function (evento) {
        return Boolean(evento.sospechoso);
      }).length;
    }
  }

  // Los mapas usan la paleta base; el color del tipo queda solo en la etiqueta
  // del listado para no mezclar la lectura del mapa con la clasificación.
  function colorEvento(evento) {
    if (evento.color) {
      return evento.color;
    }
    if (evento.rol === "publicado") {
      return "#ffffff";
    }
    return "#ffff00";
  }

  function colorTipo(evento) {
    return COLORES_TIPO[evento.tipo_observacion || ""] || "#6c757d";
  }

  function nombreGrupo() {
    if (!estado.grupo) {
      return "Eventos del grupo";
    }
    return estado.grupo.tipo === "perfil"
      ? "Perfil " + estado.grupo.id
      : "Territorio " + estado.grupo.id;
  }

  function anchoEvento(evento) {
    if (estado.evento && evento.id === estado.evento.id) {
      return 2.5;
    }
    return evento.sospechoso ? 3 : 1.2;
  }

  function colorBorde(evento) {
    if (estado.evento && evento.id === estado.evento.id) {
      return "#000080";
    }
    return evento.sospechoso ? "#7b1196" : "#000000";
  }

  function actualizarUrlGrupo(tipo, id) {
    if (!window.history || !window.history.replaceState) {
      return;
    }
    const url = new URL(window.location.href);
    if (tipo && id) {
      url.searchParams.set("grupo", tipo);
      url.searchParams.set("ident", id);
    } else {
      url.searchParams.delete("grupo");
      url.searchParams.delete("ident");
    }
    if (estado.soloCruce) {
      url.searchParams.set("cruce", "1");
    } else {
      url.searchParams.delete("cruce");
    }
    if (estado.solo) {
      url.searchParams.set("sospechosos", "1");
    } else {
      url.searchParams.delete("sospechosos");
    }
    if (estado.analista) {
      url.searchParams.set("analista", estado.analista);
    } else {
      url.searchParams.delete("analista");
    }
    url.searchParams.delete("sel");
    window.history.replaceState(null, "", url.toString());
  }

  function seleccionarGrupo(tipo, id, conservarSeleccion) {
    estado.grupo = { tipo: tipo, id: id };
    actualizarUrlGrupo(tipo, id);
    estado.evento = null;
    document.dispatchEvent(new CustomEvent("rcs:punto-deseleccionado"));
    if (!conservarSeleccion) {
      seleccionados.clear();
      guardarSeleccion();
    }
    document.querySelectorAll(".fila-panel").forEach(function (fila) {
      const activo = fila.dataset.grupo === tipo && fila.dataset.id === id;
      fila.classList.toggle("table-active", activo);
    });
    cerrarVineta();
    renderEventos(true);
    dibujarMapa();
    renderPerfil();
    setTimeout(function () {
      if (window.Plotly) {
        window.Plotly.Plots.resize(mapaEl);
        if (tipo === "perfil") {
          window.Plotly.Plots.resize(perfilEl);
        }
      }
    }, 60);
  }

  function anclaDeEvento(evento, nodo) {
    if (evento && evento.event &&
        Number.isFinite(evento.event.clientX) &&
        Number.isFinite(evento.event.clientY)) {
      return { x: evento.event.clientX, y: evento.event.clientY };
    }
    if (window.RCSVineta) {
      return window.RCSVineta.anclaDeNodo(nodo || mapaEl);
    }
    return null;
  }

  function seleccionarEvento(evento, ancla) {
    if (!evento) {
      return;
    }
    estado.evento = evento;
    window.clearTimeout(temporizadorPrevio);
    temporizadorPrevio = null;
    mostrarVineta(evento, ancla);
    resaltarEventoMapa();
    resaltarEventoPerfil();
    document.dispatchEvent(
      new CustomEvent("rcs:punto-seleccionado", {
        detail: { clave: evento.id },
      })
    );
  }

  function limpiarEvento() {
    estado.evento = null;
    document.dispatchEvent(new CustomEvent("rcs:punto-deseleccionado"));
    cerrarVineta();
    dibujarMapa();
    renderPerfil();
  }

  // El hover no dibuja una etiqueta sobre el mapa: actualiza el panel fijo
  // para que se puedan seguir viendo y apuntando los eventos vecinos.
  function mostrarPrevio(evento) {
    if (!detalleEventoEl || !evento) {
      return;
    }
    window.clearTimeout(temporizadorPrevio);
    temporizadorPrevio = null;
    detalleEventoEl.innerHTML = htmlEvento(evento);
  }

  function restaurarPrevio() {
    if (!detalleEventoEl) {
      return;
    }
    window.clearTimeout(temporizadorPrevio);
    temporizadorPrevio = window.setTimeout(function () {
      temporizadorPrevio = null;
      if (estado.evento) {
        detalleEventoEl.innerHTML = htmlEvento(estado.evento);
      } else {
        detalleEventoEl.innerHTML =
          '<div class="small text-secondary">' +
          "Pase el cursor por un evento para previsualizarlo; " +
          "haga clic para fijarlo." +
          "</div>";
      }
    }, 60);
  }

  function cerrarVineta() {
    window.clearTimeout(temporizadorPrevio);
    temporizadorPrevio = null;
    if (window.RCSVineta) {
      window.RCSVineta.ocultar();
    }
    if (detalleEventoEl) {
      detalleEventoEl.innerHTML =
        '<div class="small text-secondary">' +
        "Pase el cursor por un evento para previsualizarlo; " +
        "haga clic para fijarlo." +
        "</div>";
    }
  }

  function fechaCorta(valor) {
    const texto = String(valor || "").trim();
    const m = texto.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2}:\d{2})/);
    return m ? m[3] + "/" + m[2] + " " + m[4] : texto;
  }

  function htmlCambioPreferente(cambio) {
    if (!cambio) {
      return "";
    }
    let etiqueta = "Cambió preferente";
    if (cambio.hay_mas_fases) {
      etiqueta += " +" + cambio.delta_fases + " fases";
    }
    const titulo =
      "Cambió la solución preferente. Antes: " +
      (cambio.resumen_anterior || "—") +
      ". Ahora: " +
      (cambio.resumen_actual || "—") +
      ". Verifique en las fuentes locales antes de solicitar revisión.";
    return (
      '<div class="mt-1"><span class="badge text-bg-warning text-dark" title="' +
      esc(titulo) +
      '">' +
      esc(etiqueta) +
      "</span></div>"
    );
  }

  function htmlAtribucionCompacta(atribucion, cambio) {
    if (!atribucion) {
      return htmlCambioPreferente(cambio);
    }
    const preferentes = atribucion.preferentes || (atribucion.preferente ? [atribucion.preferente] : []);
    const otros = atribucion.otros || [];
    if (!preferentes.length && !otros.length) {
      return '<span class="text-secondary">Sin atribución preferente</span>';
    }
    const multiple =
      Boolean(atribucion.multiple) || preferentes.length + otros.length > 1;
    const partesTitulo = [];
    preferentes.forEach(function (sol) {
      partesTitulo.push(
        (multiple ? "Preferente: " : "Solución local única: ") +
        (sol.analista || "Sin analista") +
        (sol.fuente_etiqueta || sol.fuente ? " · " + (sol.fuente_etiqueta || sol.fuente) : "") +
        (sol.fecha_local ? " · " + sol.fecha_local : "") +
        " · Δt " + Number(sol.dt_seg || 0).toFixed(1) + " s" +
        " · " + Number(sol.dist_km || 0).toFixed(1) + " km" +
        (sol.fecha_referencia ? " · Publicado: " + sol.fecha_referencia : "")
      );
    });
    otros.forEach(function (sol) {
      partesTitulo.push(
        "También cruza: " + (sol.analista || "Sin analista") +
        (sol.fuente_etiqueta || sol.fuente ? " · " + (sol.fuente_etiqueta || sol.fuente) : "") +
        (sol.fecha_local ? " · " + sol.fecha_local : "") +
        " · Δt " + Number(sol.dt_seg || 0).toFixed(1) + " s" +
        " · " + Number(sol.dist_km || 0).toFixed(1) + " km"
      );
    });
    let html = '<div class="atribucion-publicacion-linea" title="' +
      esc(partesTitulo.join("; ")) + '">';
    preferentes.forEach(function (sol) {
      if (multiple) {
        html += '<span class="badge text-bg-success me-1">' +
          (atribucion.empate ? "Preferente (empate)" : "Preferente") + '</span>';
      }
      html += '<span class="fw-semibold">' + esc(sol.analista || "Sin analista") + '</span>';
      if (sol.fuente_etiqueta || sol.fuente) {
        html += ' <span class="text-secondary small">· ' +
          esc(sol.fuente_etiqueta || sol.fuente) + '</span>';
      }
    });
    if (otros.length) {
      html += ' <span class="text-secondary">·</span> <span class="text-secondary">' +
        esc(otros.map(function (sol) {
          return (sol.analista || "Sin analista") +
            (sol.fuente_etiqueta || sol.fuente ? " · " + (sol.fuente_etiqueta || sol.fuente) : "");
        }).join(", ")) +
        '</span>';
    }
    return html + '</div>' + htmlCambioPreferente(cambio);
  }

  function htmlEvento(evento) {
    const tipo = evento.tipo_observacion
      ? ETIQUETAS_TIPO[evento.tipo_observacion] || evento.tipo_observacion
      : "—";
    const prof =
      evento.prof === null || evento.prof === undefined
        ? "—"
        : Number(evento.prof).toFixed(1) + " km";
    const perfil = evento.perfil
      ? esc(evento.perfil)
      : '<span class="text-secondary">No disponible</span>';
    let html =
      '<div class="small text-secondary mb-1">' +
      esc(evento.fecha) +
      " · " +
      esc(tipo) +
      " · " +
      esc(etiquetaFuente(evento)) +
      "</div>" +
      '<dl class="row mb-0 small g-0">' +
      '<dt class="col-5 text-secondary fw-normal">Magnitud</dt>' +
      '<dd class="col-7">' +
      esc(evento.mag || "—") +
      "</dd>" +
      '<dt class="col-5 text-secondary fw-normal">Profundidad</dt>' +
      '<dd class="col-7">' +
      esc(prof) +
      "</dd>" +
      '<dt class="col-5 text-secondary fw-normal">Perfil</dt>' +
      '<dd class="col-7">' +
      perfil +
      "</dd>";
    if (!evento.perfil && evento.territorio) {
      html +=
        '<dt class="col-5 text-secondary fw-normal">Territorio</dt>' +
        '<dd class="col-7">' +
        esc(evento.territorio) +
        "</dd>";
    }
    if (evento.es_referencia && evento.atribucion_publicacion) {
      html +=
        '<dt class="col-5 text-secondary fw-normal">Atribución</dt>' +
        '<dd class="col-7">' +
        htmlAtribucionCompacta(evento.atribucion_publicacion, evento.cambio_preferencia) +
        "</dd>";
    } else if (evento.analista) {
      html +=
        '<dt class="col-5 text-secondary fw-normal">' +
        (evento.es_referencia ? "Analista probable" : "Analista") +
        "</dt>" +
        '<dd class="col-7">' +
        esc(evento.analista) +
        "</dd>";
    }
    html +=
      '<dt class="col-5 text-secondary fw-normal">Prioridad</dt>' +
      '<dd class="col-7">' +
      esc(evento.prioridad || evento.revision || "—") +
      "</dd>" +
      '<dt class="col-5 text-secondary fw-normal">Sospechoso</dt>' +
      '<dd class="col-7">' +
      (evento.sospechoso
        ? '<span class="badge text-bg-danger">Sí</span>'
        : "No") +
      "</dd></dl>";
    if (evento.url || evento.revision_url) {
      html += '<div class="d-flex flex-wrap gap-2 mt-2">';
      if (evento.url) {
        html +=
          '<a class="btn btn-sm btn-primary" href="' +
          esc(urlConFiltros(evento.url, evento)) +
          '">Ver detalle</a>';
      }
      if (evento.revision_url) {
        html +=
          '<a class="btn btn-sm btn-outline-primary" href="' +
          esc(urlConFiltros(evento.revision_url, evento)) +
          '">Solicitar revisión</a>';
      }
      html += "</div>";
    }
    return html;
  }

  function mostrarVineta(evento, ancla) {
    const html = htmlEvento(evento);
    if (detalleEventoEl) {
      detalleEventoEl.innerHTML = html;
      return;
    }
    if (!window.RCSVineta) {
      return;
    }
    window.RCSVineta.mostrar(
      '<div class="fw-semibold mb-2">Evento seleccionado</div>' + html,
      {
        ancla: ancla,
        evitar: [mapaEl, perfilEl].filter(Boolean),
        preferir: gruposEl,
      }
    );
  }

  function celdaCruce(evento) {
    const referencia = (datos && datos.etiqueta_referencia) || "la referencia";
    if (evento.es_referencia) {
      return (
        '<td class="text-nowrap"><span class="badge text-bg-success"' +
        ' title="Catálogo publicado extraído al crear el trabajo">' +
        "Publicado</span></td>"
      );
    }
    if (evento.cruce_eventquery === "con_cruce") {
      let icono = "";
      let detalle = "";
      if (
        evento.cruce_preferente &&
        evento.cruce_preferencia &&
        evento.cruce_preferencia.multiple
      ) {
        const prefInfo = evento.cruce_preferencia;
        const pref = prefInfo.mejor || {};
        const extraFuentes = prefInfo.tooltip_otras_fuentes
          ? " · " + prefInfo.tooltip_otras_fuentes
          : "";
        const titulo =
          "Solución preferente: " + (pref.analista || "sin analista") +
          " · " + (pref.fecha_local || "—") +
          " · Δt " + Number(pref.dt_seg || 0).toFixed(1) + " s" +
          " · " + Number(pref.dist_km || 0).toFixed(1) + " km" +
          " · Publicado: " + (pref.fecha_referencia || "—") +
          extraFuentes;
        icono =
          '<span class="cruce-icono cruce-icono-preferente"' +
          ' title="Solución preferente del evento publicado. Menor distancia y, en empate, menor Δt."' +
          ' aria-label="Solución preferente">✓</span>';
        const etiquetaPreferente =
          prefInfo.preferente_sobre_otras_fuentes &&
          prefInfo.fuentes_alternativas &&
          prefInfo.fuentes_alternativas.length
            ? "Preferente sobre " + prefInfo.fuentes_alternativas.join(", ")
            : "Preferente";
        detalle =
          '<div class="cruce-atribucion-detalle" title="' + esc(titulo) + '">' +
          esc(etiquetaPreferente) + " · " +
          esc(fechaCorta(pref.fecha_referencia)) + "</div>";
      } else if (evento.cruce_no_preferente && evento.cruce_preferencia) {
        const prefInfo = evento.cruce_preferencia;
        const mejor = prefInfo.mejor || {};
        const extraFuentes = prefInfo.tooltip_otras_fuentes
          ? " · " + prefInfo.tooltip_otras_fuentes
          : "";
        const titulo =
          "Cruce no preferente. Solución preferente: " +
          (mejor.analista || "sin analista") +
          " · " + (mejor.fuente_etiqueta || mejor.fuente || "") +
          " · " + (mejor.fecha_local || "—") +
          " · Δt " + Number(mejor.dt_seg || 0).toFixed(1) + " s" +
          " · " + Number(mejor.dist_km || 0).toFixed(1) + " km" +
          " · Publicado: " + (mejor.fecha_referencia || "—") +
          extraFuentes;
        icono =
          '<span class="cruce-icono cruce-icono-alerta"' +
          ' title="Cruza con el evento publicado, pero existe otra solución preferente."' +
          ' aria-label="Cruce no preferente">⚠</span>';
        const fuenteMejor =
          mejor.fuente && mejor.fuente !== evento.fuente
            ? " · " + (mejor.fuente_etiqueta || mejor.fuente)
            : "";
        detalle =
          '<div class="cruce-atribucion-detalle" title="' + esc(titulo) + '">' +
          "Preferente: " + esc(mejor.analista || "sin analista") +
          esc(fuenteMejor) +
          " · " + esc(fechaCorta(mejor.fecha_referencia)) + "</div>";
      }
      return (
        '<td class="text-nowrap celda-cruce-td"><div class="cruce-atribucion-linea">' +
        '<span class="badge text-bg-primary"' +
        ' title="Se encontró en la extracción de ' +
        esc(referencia) +
        ' del trabajo. No confirma que el evento siga publicado.">' +
        "Con cruce</span>" + icono + "</div>" + detalle + "</td>"
      );
    }
    if (evento.cruce_eventquery === "sin_cruce") {
      const relacion = evento.posible_relacion_sin_cruce;
      if (relacion) {
        return (
          '<td class="text-nowrap"><div class="cruce-atribucion-linea">' +
          '<span class="badge text-bg-secondary" title="' +
          esc(relacion.tooltip) +
          '">Sin cruce</span>' +
          '<span class="cruce-icono cruce-icono-alerta" title="' +
          esc(relacion.tooltip) +
          '" aria-label="Posible relación con un evento publicado">⚠</span>' +
          "</div></td>"
        );
      }
      return (
        '<td class="text-nowrap"><span class="badge text-bg-secondary"' +
        ' title="No se encontró en la extracción de ' +
        esc(referencia) +
        ' del trabajo. No se detectó una solución local similar en tiempo y espacio.">' +
        "Sin cruce</span></td>"
      );
    }
    return (
      '<td class="text-nowrap"><span class="badge text-bg-light text-dark"' +
      ' title="No se pudo evaluar el cruce con ' +
      esc(referencia) +
      '.">Sin evaluar</span></td>'
    );
  }

  function celdaMina(evento) {
    const mina = evento.mina;
    if (!mina) {
      return '<td class="text-nowrap"><span class="text-secondary">—</span></td>';
    }
    const rumbo = [mina.distancia_texto, mina.direccion]
      .filter(Boolean)
      .join(" ");
    const contexto =
      mina.pais && mina.pais !== "Chile" ? mina.pais : mina.estado;
    const detalle = [rumbo, contexto].filter(Boolean).join(" · ");
    return (
      '<td class="text-nowrap">' +
      '<div class="small fw-semibold text-truncate" style="max-width:12rem" title="' +
      esc(mina.tooltip || "") +
      '">' +
      esc(mina.nombre) +
      "</div>" +
      '<div class="small text-secondary">' +
      esc(detalle) +
      "</div></td>"
    );
  }

  function celdaResponsable(evento) {
    if (evento.es_referencia && evento.atribucion_publicacion) {
      return (
        '<td title="Atribución del evento publicado">' +
        htmlAtribucionCompacta(evento.atribucion_publicacion, evento.cambio_preferencia) +
        "</td>"
      );
    }
    return (
      '<td class="text-nowrap" title="Analista del evento local">' +
      esc(
        evento.analista ||
          evento.analista_canonico ||
          "Sin responsable"
      ) +
      "</td>"
    );
  }

  function celdaSolucion(evento) {
    return (
      '<td class="text-nowrap">' +
      (evento.sospechoso
        ? '<span class="badge text-bg-danger">Sospechosa</span>'
        : '<span class="badge text-bg-success">Normal</span>') +
      "</td>"
    );
  }

  function celdaPrioridad(evento) {
    const prioridad = evento.prioridad || evento.revision || "";
    let badge = '<span class="text-secondary">—</span>';
    if (prioridad === "Alta") {
      badge = '<span class="badge text-bg-danger">Alta</span>';
    } else if (prioridad === "Media") {
      badge = '<span class="badge text-bg-warning text-dark">Media</span>';
    } else if (prioridad === "Baja") {
      badge = '<span class="badge text-bg-secondary">Baja</span>';
    } else if (prioridad === "Informativa") {
      badge =
        '<span class="badge text-bg-light text-dark"' +
        ' title="Prioridad informativa: sin acción prioritaria inmediata">' +
        "Informativa</span>";
    } else if (prioridad) {
      badge =
        '<span class="badge text-bg-light text-dark">' +
        esc(prioridad) +
        "</span>";
    }
    return '<td class="text-nowrap">' + badge + "</td>";
  }

  function celdaEstaciones(evento) {
    const usadas =
      evento.n_usadas === null || evento.n_usadas === undefined
        ? "—"
        : evento.n_usadas;
    const disponibles =
      evento.n_disponibles === null || evento.n_disponibles === undefined
        ? "—"
        : evento.n_disponibles;
    return (
      '<td class="text-end text-nowrap">' +
      esc(usadas) +
      " / " +
      esc(disponibles) +
      "</td>"
    );
  }

  function etiquetaEventoLocal(solucion) {
    const evento = String(solucion.evento_local || "");
    const partes = evento.split(":");
    const corto = partes.length > 1 ? partes[partes.length - 1] : evento;
    const fuente = solucion.fuente_etiqueta || solucion.fuente || "";
    return (fuente ? fuente + "·" : "") + corto;
  }

  function estadoSenalHtml(solucion, eventoId, fuente, estado) {
    let html = "";
    if (estado === "pendiente") {
      if (puedeAnalizarSenal && eventoId) {
        html +=
          ' <button type="button" class="btn btn-link btn-sm p-0 align-baseline"' +
          ' title="señal pendiente" data-senal-evento="' +
          esc(eventoId) +
          '" data-senal-fuente="' +
          esc(fuente) +
          '">⏳ Analizar</button>';
      } else {
        html +=
          ' <span class="text-secondary" title="señal pendiente">⏳ pendiente</span>';
      }
    } else if (estado === "analizado") {
      const debilesN = Number(solucion.picks_senal_debiles_n || 0);
      const soloPN = Number(solucion.picks_senal_solo_p_n || 0);
      const soloSN = Number(solucion.picks_senal_solo_s_n || 0);
      const senalN = Number(solucion.picks_senal_n || 0);
      if (senalN > 0 || debilesN > 0 || soloPN > 0 || soloSN > 0) {
        const etiquetaSenal = [];
        if (senalN > 0) {
          etiquetaSenal.push(senalN + " P+S");
        }
        if (soloPN > 0) {
          etiquetaSenal.push("+" + soloPN + " P");
        }
        if (soloSN > 0) {
          etiquetaSenal.push("+" + soloSN + " S");
        }
        if (debilesN > 0) {
          etiquetaSenal.push(
            "+" + debilesN + (debilesN === 1 ? " débil" : " débiles")
          );
        }
        html +=
          ' <button type="button" class="btn btn-link btn-sm p-0 align-baseline ' +
          (senalN > 0 ? "text-success" : "text-warning") +
          ' js-senal-detalle"' +
          ' data-senal-estaciones="' +
          esc(solucion.picks_senal_estaciones || "") +
          '" data-senal-distancias="' +
          esc(JSON.stringify(solucion.picks_distancias || {})) +
          '" data-senal-detalle="' +
          esc(JSON.stringify(solucion.picks_senal_detalle || {})) +
          '" title="Ver estaciones, bandas, distancia y evidencia de la señal">' +
          esc(etiquetaSenal.join(" ")) +
          ' <span aria-hidden="true">ⓘ</span></button>';
      } else {
        html += ' <span class="text-secondary">sin señal clara</span>';
      }
    } else if (estado === "sin_datos") {
      html += ' <span class="text-secondary">sin datos</span>';
    } else if (estado === "sin_candidatas") {
      html += ' <span class="text-secondary">sin candidatas</span>';
    }
    if (
      puedeAnalizarSenal &&
      eventoId &&
      (estado === "analizado" || estado === "sin_datos")
    ) {
      html +=
        ' <button type="button" class="btn btn-link btn-sm p-0 align-baseline"' +
        ' title="Reanalizar" aria-label="Reanalizar"' +
        ' data-senal-evento="' +
        esc(eventoId) +
        '" data-senal-fuente="' +
        esc(fuente) +
        '" data-senal-forzar="1">Reanalizar</button>';
    }
    return html;
  }

  function senalSolucionHtml(solucion, etiqueta) {
    if (!solucion.picks_total) {
      return '<span class="text-secondary text-nowrap">sin cobertura de picks</span>';
    }
    let html =
      '<span class="d-inline-flex align-items-center gap-1 text-nowrap small lh-sm celda-sin-aportar"' +
      ' title="Solución local cruzada">';
    if (etiqueta) {
      html +=
        '<span class="text-secondary text-truncate celda-solucion-etiqueta"' +
        ' title="Solución local cruzada · ' +
        esc(etiqueta) +
        '">' +
        esc(etiqueta) +
        "</span>";
    }
    html +=
      '<span class="badge ' +
      (solucion.picks_prioridad === "Alta"
        ? "text-bg-danger"
        : solucion.picks_prioridad === "Media"
          ? "text-bg-warning text-dark"
          : "text-bg-secondary") +
      '" title="' +
      esc(solucion.picks_estaciones) +
      " · " +
      esc(solucion.picks_sin_picar) +
      " sin picar + " +
      esc(solucion.picks_no_usadas) +
      ' no usadas">' +
      esc(solucion.picks_sin_picar) +
      " + " +
      esc(solucion.picks_no_usadas) +
      "</span>";
    if (solucion.picks_min_distancia) {
      html +=
        '<span class="text-secondary">' +
        esc(solucion.picks_min_distancia) +
        " km</span>";
    }
    const estado = solucion.picks_senal_estado || "pendiente";
    const eventoId = solucion.senal_evento_id || solucion.evento_id || "";
    const fuente = solucion.senal_fuente || solucion.fuente || "";
    html += estadoSenalHtml(solucion, eventoId, fuente, estado);
    return html + "</span>";
  }

  function celdaSenal(evento) {
    if (evento.soluciones_senal && evento.soluciones_senal.length) {
      const soluciones = evento.soluciones_senal;
      const principal = soluciones[0];
      const resumenOtras = [];
      soluciones.slice(1).forEach(function (solucion) {
        const estadoSecundaria =
          solucion.picks_senal_estado || "pendiente";
        if (estadoSecundaria === "pendiente") {
          resumenOtras.push("1 con señal pendiente");
        } else if (
          estadoSecundaria === "analizado" &&
          Number(solucion.picks_senal_n || 0) > 0
        ) {
          resumenOtras.push(
            "1 con " + Number(solucion.picks_senal_n) + " P+S"
          );
        }
      });
      let html =
        '<td class="celda-sin-aportar-td"><div class="d-inline-flex align-items-center gap-1 text-nowrap"' +
        ' title="Solución local cruzada · ' +
        soluciones.length +
        " solución" +
        (soluciones.length === 1 ? "" : "es") +
        ' local' +
        (soluciones.length === 1 ? "" : "es") +
        '">';
      html += senalSolucionHtml(principal, etiquetaEventoLocal(principal));
      if (soluciones.length > 1) {
        html +=
          ' <button type="button" class="btn btn-link btn-sm p-0 align-baseline js-soluciones-detalle"' +
          ' data-soluciones="' +
          esc(JSON.stringify(soluciones)) +
          '" title="Ver todas las soluciones locales' +
          (resumenOtras.length ? " · " + esc(resumenOtras.join(" · ")) : "") +
          '">+' +
          (soluciones.length - 1) +
          "</button>";
      }
      return html + "</div></td>";
    }
    if (evento.es_referencia) {
      return (
        '<td><span class="text-secondary text-nowrap">' +
        "Sin solución local con arribos</span></td>"
      );
    }
    if (!evento.picks_total) {
      return '<td><span class="text-secondary">—</span></td>';
    }
    return (
      '<td class="celda-sin-aportar-td"><div class="text-nowrap" title="Solución local cruzada">' +
      senalSolucionHtml(evento) +
      "</div></td>"
    );
  }

  function celdaWadati(evento) {
    const calidad = String(evento.wadati_calidad || "").toLowerCase();
    if (calidad && calidad !== "insuficiente") {
      const clase =
        calidad === "consistente"
          ? "text-bg-success"
          : calidad === "preliminar"
            ? "text-bg-info text-dark"
            : "text-bg-warning text-dark";
      return (
        '<td class="text-nowrap"><span class="badge ' +
        clase +
        '" title="Wadati: N ' +
        esc(evento.wadati_n) +
        " · Vp/Vs " +
        esc(evento.wadati_vp_vs) +
        " · R² " +
        esc(evento.wadati_r2) +
        " · dispersión " +
        esc(evento.wadati_dispersion) +
        ' s">' +
        esc(calidad.charAt(0).toUpperCase() + calidad.slice(1)) +
        "</span></td>"
      );
    }
    if (calidad === "insuficiente") {
      return '<td class="text-nowrap"><span class="badge text-bg-secondary">Insuficiente</span></td>';
    }
    return '<td class="text-nowrap"><span class="text-secondary">—</span></td>';
  }

  function celdaEstadoRevision(evento) {
    if (!datos.puede_ver_revisiones) {
      return '<td class="text-nowrap"><span class="text-secondary">—</span></td>';
    }
    const info = evento.revision_info;
    if (!info) {
      return (
        '<td class="text-nowrap">' +
        '<span class="text-secondary">Sin revisión</span></td>'
      );
    }
    const estado = info.estado || "";
    let clase = "text-bg-light text-dark";
    if (estado === "en_bandeja" || estado === "enviando") {
      clase = "text-bg-info text-dark";
    } else if (estado === "borrador") {
      clase = "text-bg-secondary";
    } else if (estado === "notificada") {
      clase = "text-bg-warning text-dark";
    } else if (estado === "en_proceso") {
      clase = "text-bg-primary";
    } else if (estado === "cerrada") {
      clase = "text-bg-success";
    }
    let badge =
      '<span class="badge ' +
      clase +
      '">' +
      esc(info.etiqueta || estado) +
      "</span>";
    if (info.solicitud_id) {
      badge =
        '<a class="text-decoration-none" href="/revisiones/' +
        esc(info.solicitud_id) +
        '">' +
        badge +
        "</a>";
    }
    let detalle = "";
    if (info.origen === "bandeja") {
      detalle = info.propia
        ? "Tu bandeja"
        : "Bandeja de " + (info.bandeja_usuario || "otro revisor");
    } else {
      if (info.creada_por) {
        detalle = info.creada_por;
      }
      if (info.asignada) {
        detalle += (detalle ? " → " : "") + info.asignada;
      }
      if (estado === "cerrada" && info.cerrada) {
        const fecha = String(info.cerrada).slice(0, 10);
        if (fecha) {
          detalle += (detalle ? " · " : "· ") + fecha;
        }
      }
      if (info.otro_trabajo && info.solicitud_job_id) {
        detalle +=
          (detalle ? " · " : "") +
          "Trabajo " +
          String(info.solicitud_job_id).slice(0, 8);
      }
    }
    let extra = "";
    if (info.datos_cambiados) {
      const cambios = (info.cambios || [])
        .map(function (cambio) {
          return (
            (cambio.campo || "") +
            ": " +
            (cambio.anterior || "") +
            " → " +
            (cambio.actual || "")
          );
        })
        .join(" · ");
      extra +=
        '<div class="small text-nowrap"><span class="badge text-bg-info text-dark" title="' +
        esc("Datos actuales distintos de la solicitud: " + cambios) +
        '">Datos actualizados</span></div>';
    }
    const solicitudes = Array.isArray(evento.revision_solicitudes)
      ? evento.revision_solicitudes
      : [];
    if (solicitudes.length > 1) {
      const detalleSolicitudes = solicitudes
        .map(function (solicitud) {
          return (
            "#" +
            solicitud.id +
            " " +
            (solicitud.etiqueta || solicitud.estado || "")
          );
        })
        .join(" · ");
      const restantes = solicitudes.length - 1;
      extra +=
        '<div class="small text-secondary text-nowrap" title="' +
        esc(detalleSolicitudes) +
        '">+' +
        esc(restantes) +
        " solicitud" +
        (restantes === 1 ? "" : "es") +
        " relacionada" +
        (restantes === 1 ? "" : "s") +
        "</div>";
    }
    return (
      '<td class="text-nowrap">' +
      badge +
      (detalle
        ? '<div class="small text-secondary">' + esc(detalle) + "</div>"
        : "") +
      extra +
      "</td>"
    );
  }

  function actualizarConteoFiltros(todos, visibles) {
    if (!filtrosConteo) {
      return;
    }
    if (!estado.grupo) {
      filtrosConteo.textContent = "";
      return;
    }
    const conCruce = todos.filter(function (evento) {
      return evento.cruce_eventquery === "con_cruce";
    }).length;
    let texto = datos.mostrar_cruce
      ? conCruce + " con cruce de " + todos.length
      : todos.length + " evento" + (todos.length === 1 ? "" : "s");
    if (estado.soloCruce || estado.solo || estado.analista) {
      texto += " · " + visibles.length + " visibles";
    }
    if (estado.analista) {
      texto +=
        " · " +
        (estado.analista === "__sin__"
          ? "sin analista"
          : estado.analista);
    }
    filtrosConteo.textContent = texto;
  }

  function mensajeSinVisibles(todos) {
    if (estado.analista) {
      const etiqueta =
        estado.analista === "__sin__"
          ? "sin analista"
          : estado.analista;
      return (
        "No hay eventos de " +
        etiqueta +
        " con los filtros activos."
      );
    }
    if (estado.soloCruce && estado.solo) {
      const conCruce = todos.filter(function (evento) {
        return evento.cruce_eventquery === "con_cruce";
      }).length;
      const sospechosos = todos.filter(function (evento) {
        return evento.sospechoso;
      }).length;
      return (
        "0 coincidencias con ambos filtros: " +
        conCruce +
        " con cruce y " +
        sospechosos +
        " sospechosos."
      );
    }
    if (estado.soloCruce) {
      return (
        "No hay eventos con cruce en este grupo (0 de " +
        todos.length +
        ")."
      );
    }
    if (estado.solo) {
      return "No hay eventos sospechosos en este grupo.";
    }
    return "No hay eventos con estos filtros.";
  }

  function renderEventos(reiniciarScrollVertical) {
    const contenedorTabla = tbody ? tbody.closest(".table-responsive") : null;
    const scrollLeft = contenedorTabla ? contenedorTabla.scrollLeft : 0;
    const scrollTop = contenedorTabla ? contenedorTabla.scrollTop : 0;

    function finalizarRender() {
      if (!contenedorTabla) {
        return;
      }
      contenedorTabla.scrollLeft = scrollLeft;
      contenedorTabla.scrollTop = reiniciarScrollVertical ? 0 : scrollTop;
      if (window.RCSTablasScroll) {
        window.RCSTablasScroll.actualizar(contenedorTabla);
      }
    }

    titulo.textContent = "Listado de eventos";
    const columnas =
      (datos.mostrar_cruce ? 19 : datos.mostrar_analista ? 18 : 17) +
      (datos.puede_ver_revisiones ? 1 : 0);
    const todos = eventosGrupo();
    const visibles = eventosVisibles();
    actualizarConteoFiltros(todos, visibles);
    detalle.textContent = estado.grupo
      ? nombreGrupo() +
        " · " +
        todos.length +
        " evento" +
        (todos.length === 1 ? "" : "s") +
        " en el grupo"
      : "";
    total.textContent = visibles.length
      ? visibles.length + " visible" + (visibles.length === 1 ? "" : "s")
      : "";
    if (!datos.eventos.length) {
      tbody.innerHTML =
        '<tr><td colspan="' +
        columnas +
        '" class="text-center text-secondary py-3">' +
        "No hay eventos para el filtro seleccionado.</td></tr>";
      aviso.classList.add("d-none");
      actualizarSeleccion();
      finalizarRender();
      return;
    }
    if (!estado.grupo) {
      tbody.innerHTML =
        '<tr><td colspan="' +
        columnas +
        '" class="text-center text-secondary py-3">' +
        "Seleccione un perfil o territorio.</td></tr>";
      aviso.classList.add("d-none");
      actualizarSeleccion();
      finalizarRender();
      return;
    }
    if (!visibles.length) {
      tbody.innerHTML =
        '<tr><td colspan="' +
        columnas +
        '" class="text-center text-secondary py-3">' +
        esc(mensajeSinVisibles(todos)) +
        "</td></tr>";
      aviso.classList.add("d-none");
      actualizarSeleccion();
      finalizarRender();
      return;
    }
    tbody.innerHTML = visibles
      .slice(0, LIMITE)
      .map(function (evento) {
        const tipo = evento.tipo_observacion
          ? '<span class="badge" style="background:' +
            colorTipo(evento) +
            '">' +
            esc(ETIQUETAS_TIPO[evento.tipo_observacion] || evento.tipo_observacion) +
            "</span>"
          : "—";
        const prof =
          evento.prof === null || evento.prof === undefined
            ? "—"
            : Number(evento.prof).toFixed(1);
        const acciones = [];
        if (evento.url) {
          acciones.push(
            '<a class="btn btn-sm btn-outline-primary" href="' +
              esc(urlConFiltros(evento.url, evento)) +
              '">Ver</a>'
          );
        }
        if (
          evento.revision_url &&
          (!evento.revision_info ||
            evento.revision_info.estado === "cerrada" ||
            evento.revision_info.datos_cambiados)
        ) {
          acciones.push(
            '<a class="btn btn-sm btn-outline-secondary" ' +
              'title="Solicitar revisión" ' +
              'aria-label="Solicitar revisión" href="' +
              esc(urlConFiltros(evento.revision_url, evento)) +
              '">Revisión</a>'
          );
        }
        const accion = acciones.length
          ? '<div class="acciones-lista">' + acciones.join("") + "</div>"
          : "";
        const patron = evento.patron
          ? '<span class="badge text-bg-light text-dark" title="' +
            esc(evento.patron) +
            '">' +
            esc(evento.patron) +
            "</span>"
          : '<span class="text-secondary">—</span>';
        const cobertura = evento.contexto
          ? '<span class="badge ' +
            (evento.contexto === "fuerte"
              ? "text-bg-success"
              : "text-bg-warning text-dark") +
            '">' +
            esc(evento.contexto) +
            "</span>"
          : '<span class="text-secondary">—</span>';
        const senalItems = (
          evento.soluciones_senal && evento.soluciones_senal.length
            ? evento.soluciones_senal
                .filter(function (solucion) {
                  return (
                    solucion.senal_pendiente &&
                    solucion.senal_evento_id &&
                    solucion.senal_fuente
                  );
                })
                .map(function (solucion) {
                  return {
                    evento: solucion.senal_evento_id,
                    fuente: solucion.senal_fuente,
                  };
                })
            : evento.senal_pendiente &&
                evento.senal_evento_id &&
                evento.senal_fuente
              ? [
                  {
                    evento: evento.senal_evento_id,
                    fuente: evento.senal_fuente,
                  },
                ]
              : []
        );
        return (
          '<tr class="fila-evento" data-id="' +
          esc(evento.id) +
          '" data-clave="' +
          esc(evento.id) +
          '" tabindex="0">' +
          '<td class="text-center">' +
          '<input class="form-check-input seleccion-evento-panel" type="checkbox" value="' +
          esc(evento.id) +
          '" data-fuente="' +
          esc(evento.fuente) +
          '" data-evento="' +
          esc(evento.evento_id || "") +
          '" data-senal-pendiente="' +
          (evento.senal_pendiente ? "1" : "0") +
          '" data-senal-items="' +
          esc(JSON.stringify(senalItems)) +
          '"' +
          (seleccionados.has(evento.id) ? " checked" : "") +
          ' aria-label="Seleccionar evento">' +
          "</td><td class=\"col-fecha\">" +
          esc(evento.fecha) +
          "</td><td>" +
          tipo +
          "</td><td>" +
          esc(etiquetaFuente(evento)) +
          '</td><td class="text-nowrap">' +
          identificadorEvento(evento) +
          '</td><td class="text-end">' +
          esc(evento.mag || "—") +
          '</td><td class="text-end">' +
          prof +
          "</td>" +
          celdaMina(evento) +
          (datos.mostrar_cruce
            ? celdaCruce(evento) + celdaResponsable(evento)
            : datos.mostrar_analista
              ? celdaResponsable(evento)
              : "") +
          celdaSolucion(evento) +
          celdaPrioridad(evento) +
          celdaEstaciones(evento) +
          celdaSenal(evento) +
          '<td class="text-end text-nowrap">' +
          esc(evento.max_residual_usado || "—") +
          "</td><td>" +
          patron +
          "</td><td>" +
          cobertura +
          "</td>" +
          celdaWadati(evento) +
          (datos.puede_ver_revisiones
            ? celdaEstadoRevision(evento)
            : "") +
          '<td class="text-end text-nowrap">' +
          accion +
          "</td></tr>"
        );
      })
      .join("");
    if (window.RCSSenalPicks) {
      window.RCSSenalPicks.inicializarPopovers(tbody);
    }
    if (window.PanelesSenal) {
      window.PanelesSenal.actualizarBoton();
    }
    if (visibles.length > LIMITE) {
      aviso.textContent =
        "Mostrando los primeros " + LIMITE + " de " + visibles.length + " eventos.";
      aviso.classList.remove("d-none");
    } else {
      aviso.classList.add("d-none");
    }
    actualizarSeleccion();
    finalizarRender();
    if (estado.evento) {
      document.dispatchEvent(
        new CustomEvent("rcs:punto-seleccionado", {
          detail: { clave: estado.evento.id },
        })
      );
    }
  }

  function actualizarSeleccion() {
    const visibles = tbody
      ? Array.from(tbody.querySelectorAll(".seleccion-evento-panel"))
      : [];
    const marcadas = visibles.filter(function (caja) {
      return caja.checked;
    }).length;
    if (seleccionadosCount) {
      seleccionadosCount.textContent =
        seleccionados.size +
        " seleccionado" +
        (seleccionados.size === 1 ? "" : "s");
    }
    if (botonDescargarSeleccionados) {
      botonDescargarSeleccionados.disabled = seleccionados.size === 0;
      botonDescargarSeleccionados.textContent = seleccionados.size
        ? "Descargar seleccionados (" + seleccionados.size + ")"
        : "Descargar seleccionados";
    }
    if (seleccionarTodos) {
      seleccionarTodos.checked =
        visibles.length > 0 && marcadas === visibles.length;
      seleccionarTodos.indeterminate =
        marcadas > 0 && marcadas < visibles.length;
    }
    if (botonDescargarTodo) {
      botonDescargarTodo.disabled =
        !estado.grupo || eventosGrupo().length === 0;
    }
    if (botonDescargarFiltrado) {
      botonDescargarFiltrado.disabled = eventosVisibles().length === 0;
    }
    if (window.PanelesSenal) {
      window.PanelesSenal.actualizarBoton();
    }
  }

  function csvCampo(valor) {
    const texto =
      valor === null || valor === undefined ? "" : String(valor);
    if (/[",\n\r]/.test(texto)) {
      return '"' + texto.replace(/"/g, '""') + '"';
    }
    return texto;
  }

  function descargarCSV(eventos, modo) {
    if (!eventos.length) {
      return;
    }
    const cabecera = [
      "Fecha",
      "Tipo",
      "Fuente",
      "ID de fuente",
      "ID interno",
      "Analista",
      "Magnitud",
      "Profundidad (km)",
      "Prioridad",
      "Sospechoso",
      "Perfil",
      "Territorio",
    ];
    const lineas = [cabecera.map(csvCampo).join(",")];
    eventos.forEach(function (evento) {
      const tipo = evento.tipo_observacion
        ? ETIQUETAS_TIPO[evento.tipo_observacion] ||
          evento.tipo_observacion
        : "";
      const profundidad =
        evento.prof === null || evento.prof === undefined
          ? ""
          : evento.prof;
      lineas.push(
        [
          evento.fecha || "",
          tipo,
          etiquetaFuente(evento),
          evento.id_evento_fuente || "",
          evento.evento || "",
          evento.analista || "",
          evento.mag || "",
          profundidad,
          evento.prioridad || evento.revision || "",
          evento.sospechoso ? "Sí" : "No",
          evento.perfil || "No disponible",
          evento.territorio || "",
        ]
          .map(csvCampo)
          .join(",")
      );
    });
    const blob = new Blob(["\ufeff" + lineas.join("\r\n")], {
      type: "text/csv;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const enlace = document.createElement("a");
    const grupo = estado.grupo ? estado.grupo.id : "grupo";
    enlace.href = url;
    enlace.download = (
      "paneles_" +
      String(jobId || "").slice(0, 8) +
      "_" +
      grupo +
      "_" +
      modo +
      ".csv"
    ).replace(/[^\w.-]+/g, "_");
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    window.setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1000);
  }

  function actualizarResumenSolicitudesMapas(eventos) {
    if (!datos || !datos.puede_ver_revisiones) {
      return;
    }
    const html = htmlResumenSolicitudes(
      eventos || [],
      false,
      "Sin solicitudes de revisión"
    );
    document
      .querySelectorAll("[data-resumen-solicitudes]")
      .forEach(function (nodo) {
        nodo.innerHTML = html;
      });
  }

  function actualizarConteos(eventos) {
    const texto =
      eventos.length + " evento" + (eventos.length === 1 ? "" : "s");
    if (mapaDetalle) {
      mapaDetalle.textContent = texto;
    }
    if (perfilDetalle) {
      perfilDetalle.textContent = texto + " ·";
    }
    actualizarResumenSolicitudesMapas(eventos);
  }

  function eventosPerfilFiltrados() {
    return eventosVisibles().filter(function (evento) {
      return (
        evento.along_km !== null &&
        evento.along_km !== undefined &&
        evento.prof !== null &&
        evento.prof !== undefined
      );
    });
  }

  function claveSuperpuesto(evento, perfil) {
    if (perfil) {
      if (
        evento.along_km === null ||
        evento.along_km === undefined ||
        evento.prof === null ||
        evento.prof === undefined
      ) {
        return null;
      }
      return (
        Number(evento.along_km).toFixed(1) +
        "|" +
        Number(evento.prof).toFixed(1)
      );
    }
    return (
      Number(evento.lat).toFixed(3) + "|" + Number(evento.lon).toFixed(3)
    );
  }

  function marcarSuperpuestos(eventos, perfil) {
    const grupos = new Map();
    eventos.forEach(function (evento) {
      const clave = claveSuperpuesto(evento, perfil);
      if (clave === null) {
        return;
      }
      if (!grupos.has(clave)) {
        grupos.set(clave, new Set());
      }
      grupos.get(clave).add(evento.fuente || "");
    });
    return eventos.filter(function (evento) {
      const clave = claveSuperpuesto(evento, perfil);
      const fuentes = clave === null ? null : grupos.get(clave);
      return fuentes && fuentes.size > 1;
    });
  }

  // Aro magenta para soluciones de fuentes distintas en la misma ubicación.
  function trazaSuperpuestos(eventos, perfil) {
    const marcados = marcarSuperpuestos(eventos, perfil);
    if (!marcados.length) {
      return null;
    }
    const traza = {
      type: perfil ? "scatter" : "scattergeo",
      mode: "markers",
      marker: {
        size: 18,
        color: "rgba(0,0,0,0)",
        line: { color: "#ff00ff", width: 2 },
      },
      hoverinfo: "skip",
      showlegend: false,
      name: "Soluciones superpuestas",
    };
    if (perfil) {
      traza.x = marcados.map(function (evento) {
        return evento.along_km;
      });
      traza.y = marcados.map(function (evento) {
        return -evento.prof;
      });
    } else {
      traza.lon = marcados.map(function (evento) {
        return evento.lon;
      });
      traza.lat = marcados.map(function (evento) {
        return evento.lat;
      });
    }
    return traza;
  }

  // Contorno y divisiones regionales para la planta. Se cargan una sola vez
  // desde un JSON estático y se dibujan como trazas ocultas para que no
  // intervengan en el fitbounds que ajusta el mapa a los eventos del grupo.
  function cargarRegiones() {
    if (!urlRegiones || regionesCargadas || cargandoRegiones) {
      return;
    }
    cargandoRegiones = true;
    fetch(urlRegiones, { headers: { Accept: "application/json" } })
      .then(function (respuesta) {
        return respuesta.ok ? respuesta.json() : null;
      })
      .then(function (datos) {
        regionesChile =
          datos && datos.contorno && datos.regiones ? datos : null;
      })
      .catch(function () {
        regionesChile = null;
      })
      .finally(function () {
        regionesCargadas = true;
        cargandoRegiones = false;
        if (regionesChile && estado.grupo) {
          dibujarMapa();
        }
      });
  }

  // Traza invisible en las esquinas del área del grupo: mantiene el encuadre
  // regional actual sin dibujar las líneas recortadas.
  function trazaContexto(eventos) {
    const lons = eventos.map(function (evento) {
      return evento.lon;
    });
    const lats = eventos.map(function (evento) {
      return evento.lat;
    });
    const minLon = Math.min.apply(null, lons);
    const maxLon = Math.max.apply(null, lons);
    const minLat = Math.min.apply(null, lats);
    const maxLat = Math.max.apply(null, lats);
    const margen = Math.max(
      1.5,
      Math.min(3, 0.35 * Math.max(maxLon - minLon, maxLat - minLat))
    );
    return {
      type: "scattergeo",
      mode: "markers",
      lon: [
        minLon - margen,
        maxLon + margen,
        minLon - margen,
        maxLon + margen,
      ],
      lat: [
        minLat - margen,
        minLat - margen,
        maxLat + margen,
        maxLat + margen,
      ],
      marker: { size: 1, opacity: 0 },
      hoverinfo: "skip",
      showlegend: false,
      name: "Contexto",
    };
  }

  // La capa regional va en un SVG sobre el mapa. No es una traza de Plotly,
  // así que no interviene en el fitbounds y puede mostrar todo Chile aunque
  // el encuadre inicial esté centrado en un grupo.
  function obtenerOverlay() {
    let overlay = mapaEl.querySelector(".panel-mapa-overlay");
    if (!overlay) {
      overlay = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      overlay.setAttribute("class", "panel-mapa-overlay");
      const contorno = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "path"
      );
      contorno.setAttribute("class", "overlay-contorno");
      contorno.setAttribute("fill", "none");
      contorno.setAttribute("stroke", "#52606d");
      contorno.setAttribute("stroke-width", "1");
      contorno.setAttribute("stroke-linecap", "round");
      const regiones = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "path"
      );
      regiones.setAttribute("class", "overlay-regiones");
      regiones.setAttribute("fill", "none");
      regiones.setAttribute("stroke", "#7a8794");
      regiones.setAttribute("stroke-width", "1");
      regiones.setAttribute("stroke-dasharray", "3 2");
      regiones.setAttribute("stroke-linecap", "round");
      overlay.appendChild(contorno);
      overlay.appendChild(regiones);
      mapaEl.appendChild(overlay);
    }
    // Refuerza el anclaje y el recorte aunque el CSS venga de caché: la capa
    // debe quedar siempre dentro del mapa, no sobre la tarjeta completa.
    mapaEl.style.position = "relative";
    overlay.style.position = "absolute";
    overlay.style.inset = "0";
    overlay.style.width = "100%";
    overlay.style.height = "100%";
    overlay.style.overflow = "hidden";
    overlay.style.pointerEvents = "none";
    overlay.style.zIndex = "10";
    return overlay;
  }

  function pathProyectado(datos, proyeccion) {
    const partes = [];
    let parte = [];
    function cerrar() {
      if (parte.length > 1) {
        partes.push("M " + parte.join(" L "));
      }
      parte = [];
    }
    for (let i = 0; i < datos.lon.length; i += 1) {
      const lon = datos.lon[i];
      const lat = datos.lat[i];
      if (lon === null || lat === null) {
        cerrar();
        continue;
      }
      const punto = proyeccion([lon, lat]);
      if (!punto || !Number.isFinite(punto[0]) || !Number.isFinite(punto[1])) {
        cerrar();
        continue;
      }
      parte.push(punto[0].toFixed(1) + "," + punto[1].toFixed(1));
    }
    cerrar();
    return partes.join(" ");
  }

  function dibujarOverlayRegiones() {
    const overlay = obtenerOverlay();
    if (!regionesChile) {
      overlay.classList.add("d-none");
      return;
    }
    const geo = mapaEl._fullLayout && mapaEl._fullLayout.geo;
    const sub = geo && geo._subplot;
    const proyeccion = sub && sub.projection;
    if (!proyeccion) {
      overlay.classList.add("d-none");
      return;
    }
    const ancho = mapaEl.clientWidth;
    const alto = mapaEl.clientHeight;
    overlay.setAttribute("viewBox", "0 0 " + ancho + " " + alto);
    overlay.classList.remove("d-none");
    overlay
      .querySelector(".overlay-contorno")
      .setAttribute(
        "d",
        pathProyectado(regionesChile.contorno, proyeccion)
      );
    overlay
      .querySelector(".overlay-regiones")
      .setAttribute(
        "d",
        pathProyectado(regionesChile.regiones, proyeccion)
      );

    // El contorno de Chile se proyecta con la vista completa, pero la planta
    // de Plotly conserva proporción y deja franjas blancas. Se recorta el SVG
    // al marco real del geo para que no se dibuje bajo el borde del mapa.
    const geoEl = mapaEl.querySelector(".geo");
    const clip = geoEl ? geoEl.getAttribute("clip-path") : "";
    const coincidencia = clip && clip.match(/^url\(#(.+)\)$/);
    const rectClip = coincidencia
      ? document.querySelector(
          "#" + coincidencia[1] + " rect"
        )
      : null;
    if (rectClip) {
      const x = Number(rectClip.getAttribute("x") || 0);
      const y = Number(rectClip.getAttribute("y") || 0);
      const w = Number(rectClip.getAttribute("width") || 0);
      const h = Number(rectClip.getAttribute("height") || 0);
      const izquierda = Math.max(0, x);
      const arriba = Math.max(0, y);
      const derecha = Math.max(0, ancho - (x + w));
      const abajo = Math.max(0, alto - (y + h));
      overlay.style.clipPath =
        "inset(" + arriba + "px " + derecha + "px " +
        abajo + "px " + izquierda + "px)";
    } else {
      overlay.style.clipPath = "none";
    }
  }

  function programarOverlay() {
    window.requestAnimationFrame(dibujarOverlayRegiones);
  }

  function mostrarMapaVacio(mostrar, titulo, detalle) {
    if (!mapaVacio) {
      return;
    }
    const tituloEl = mapaVacio.querySelector(".fw-semibold");
    const detalleEl = mapaVacio.querySelector(".small");
    if (titulo && tituloEl) {
      tituloEl.textContent = titulo;
    }
    if (detalle && detalleEl) {
      detalleEl.textContent = detalle;
    }
    mapaVacio.classList.toggle("d-none", !mostrar);
  }

  function dibujarMapa() {
    if (!window.Plotly) {
      mostrarMapaVacio(
        true,
        "No se pudo cargar el mapa",
        "Revise la conexión y vuelva a cargar la página."
      );
      return;
    }
    const esPerfil = estado.grupo && estado.grupo.tipo === "perfil";
    if (mapaTitulo) {
      mapaTitulo.textContent = esPerfil
        ? "Planta del perfil " + estado.grupo.id
        : "Planta del territorio " + (estado.grupo ? estado.grupo.id : "");
    }
    const eventos = eventosVisibles();
    const eventosPlot = eventosParaPlot(eventos);
    actualizarConteos(eventos);
    if (!eventos.length) {
      try {
        window.Plotly.purge(mapaEl);
      } catch (error) {
        // El mapa ya estaba vacío.
      }
      mapaEl._panelClick = false;
      estado.trazaMapa = null;
      estado.trazaMinaMapa = null;
      mostrarMapaVacio(
        true,
        "Sin eventos para mostrar",
        "El grupo seleccionado no tiene eventos con los filtros actuales."
      );
      return;
    }
    mostrarMapaVacio(false);

    const trazas = [];
    trazas.push(trazaContexto(eventos));
    if (esPerfil) {
      const grafico = graficos[estado.grupo.id];
      if (grafico && (grafico.slab_lon || []).length) {
        trazas.push({
          type: "scattergeo",
          mode: "lines",
          lon: grafico.slab_lon,
          lat: grafico.slab_lat,
          line: { color: "#1f1f1f", width: 2 },
          hoverinfo: "skip",
          name: "Perfil",
        });
      }
    }
    const superpuestosMapa = trazaSuperpuestos(eventosPlot, false);
    if (superpuestosMapa) {
      trazas.push(superpuestosMapa);
    }
    const indiceEventos = trazas.length;
    trazas.push({
      type: "scattergeo",
      mode: "markers",
      lon: eventosPlot.map(function (evento) {
        return evento.lon;
      }),
      lat: eventosPlot.map(function (evento) {
        return evento.lat;
      }),
      text: eventosPlot.map(function (evento) {
        return evento.fecha + " · " + etiquetaFuente(evento);
      }),
      customdata: eventosPlot,
      marker: {
        size: eventosPlot.map(function (evento) {
          return estado.evento && estado.evento.id === evento.id ? 18 : 13;
        }),
        color: eventosPlot.map(colorEvento),
        line: {
          color: eventosPlot.map(colorBorde),
          width: eventosPlot.map(anchoEvento),
        },
      },
      hoverinfo: "none",
      name: "Eventos",
    });

    if (window.RCSMinasMapa) {
      const eventoMina = eventoMinaVisible(eventos);
      estado.trazaMinaMapa = trazas.length;
      trazas.push(
        window.RCSMinasMapa.trazaPlanta(eventoMina && eventoMina.mina)
      );
    } else {
      estado.trazaMinaMapa = null;
    }

    const layout = {
      margin: { l: 0, r: 0, t: 0, b: 0 },
      geo: {
        fitbounds: "locations",
        showland: true,
        landcolor: "#f1f3f5",
        showcountries: true,
        countrycolor: "#ced4da",
        showcoastlines: true,
        coastlinecolor: "#adb5bd",
        projection: {
          type: esPerfil ? "mercator" : "natural earth",
        },
      },
      showlegend: false,
      paper_bgcolor: "#ffffff",
    };
    const dibujado = window.Plotly.react(mapaEl, trazas, layout, {
      responsive: true,
      displaylogo: false,
    });
    if (dibujado && dibujado.then) {
      dibujado.then(programarOverlay);
    } else {
      programarOverlay();
    }
    estado.trazaMapa = indiceEventos;
    if (!mapaEl._panelClick) {
      mapaEl._panelClick = true;
      mapaEl.on("plotly_click", function (evento) {
        const seleccion = evento.points[0];
        if (!seleccion || seleccion.curveNumber !== estado.trazaMapa) {
          return;
        }
        const punto = seleccion.customdata;
        if (punto && punto.id) {
          seleccionarEvento(punto, anclaDeEvento(evento, mapaEl));
        }
      });
      mapaEl.on("plotly_relayout", programarOverlay);
      mapaEl.on("plotly_afterplot", programarOverlay);
      mapaEl.on("plotly_hover", function (evento) {
        const seleccion = evento.points[0];
        if (!seleccion || seleccion.curveNumber !== estado.trazaMapa) {
          return;
        }
        const punto = seleccion.customdata;
        if (punto) {
          mostrarPrevio(punto);
        }
      });
      mapaEl.on("plotly_unhover", restaurarPrevio);
    }
  }

  function mostrarPerfilVacio(mostrar) {
    if (perfilVacio) {
      perfilVacio.classList.toggle("d-none", !mostrar);
    }
  }

  function limpiarPerfil() {
    estado.trazaPerfil = null;
    estado.trazaMinaPerfil = null;
    if (perfilEl && window.Plotly && perfilEl.data) {
      window.Plotly.purge(perfilEl);
      perfilEl._panelClick = false;
      perfilEl._panelHover = false;
    }
  }

  function actualizarEstadoHistorico(texto, visible) {
    if (!historicoEstado || !historicoTexto) {
      return;
    }
    historicoTexto.textContent = texto || "";
    historicoEstado.classList.toggle("d-none", !visible);
  }

  // La serie histórica se pide solo al activar la casilla y se cachea por
  // perfil; así el panel inicial no carga miles de puntos innecesarios.
  function cargarHistorico(perfilId) {
    if (!urlHistorico || historicos[perfilId] !== undefined || cargandoHistorico) {
      return;
    }
    cargandoHistorico = true;
    actualizarEstadoHistorico("Cargando sismicidad histórica…", true);
    const url = urlHistorico.replace(
      "__PERFIL__",
      encodeURIComponent(perfilId)
    );
    fetch(url, { headers: { Accept: "application/json" } })
      .then(function (respuesta) {
        if (!respuesta.ok) {
          throw new Error("No se pudo cargar la sismicidad histórica.");
        }
        return respuesta.json();
      })
      .then(function (datos) {
        historicos[perfilId] = datos;
      })
      .catch(function () {
        historicos[perfilId] = null;
      })
      .finally(function () {
        cargandoHistorico = false;
        // Al terminar, se vuelve a renderizar el perfil actual. Si el usuario
        // cambió de grupo mientras cargaba, esto inicia la consulta del nuevo.
        renderPerfil();
      });
  }

  // La topografía y el slab de cada perfil se piden al seleccionarlo; el HTML
  // solo lleva el perfil inicial para no incrustar todas las series.
  function cargarGraficoPerfil(perfilId) {
    if (
      !urlGraficoPerfilBase ||
      !perfilId ||
      graficos[perfilId] ||
      graficosPendientes[perfilId]
    ) {
      return;
    }
    graficosPendientes[perfilId] = true;
    const url = urlGraficoPerfilBase.replace(
      "__PERFIL__",
      encodeURIComponent(perfilId)
    );
    fetch(url, { headers: { Accept: "application/json" } })
      .then(function (respuesta) {
        if (!respuesta.ok) {
          throw new Error("No se pudo cargar el perfil.");
        }
        return respuesta.json();
      })
      .then(function (datos) {
        graficos[perfilId] = (datos && datos[perfilId]) || {};
      })
      .catch(function () {
        graficos[perfilId] = {};
      })
      .finally(function () {
        delete graficosPendientes[perfilId];
        if (
          estado.grupo &&
          estado.grupo.tipo === "perfil" &&
          estado.grupo.id === perfilId
        ) {
          renderPerfil();
        }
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

  function renderPerfil() {
    if (!perfilEl) {
      return;
    }
    if (estado.grupo) {
      actualizarConteos(eventosVisibles());
    }
    const esPerfil = !!(
      estado.grupo && estado.grupo.tipo === "perfil"
    );
    if (historicoCheckbox) {
      historicoCheckbox.disabled = !esPerfil;
    }
    if (!esPerfil) {
      actualizarEstadoHistorico("", false);
    }
    if (!estado.grupo || estado.grupo.tipo !== "perfil" || !window.Plotly) {
      if (perfilTitulo) {
        perfilTitulo.textContent = "Perfil";
      }
      limpiarPerfil();
      mostrarPerfilVacio(true);
      return;
    }
    if (perfilTitulo) {
      perfilTitulo.textContent = "Perfil " + estado.grupo.id;
    }
    const grafico = graficos[estado.grupo.id];
    if (!grafico) {
      cargarGraficoPerfil(estado.grupo.id);
      limpiarPerfil();
      mostrarPerfilVacio(true);
      return;
    }
    mostrarPerfilVacio(false);
    const cacheHistorico = mostrarHistorico
      ? historicos[estado.grupo.id]
      : undefined;
    if (mostrarHistorico) {
      if (cacheHistorico === undefined) {
        actualizarEstadoHistorico(
          "Cargando sismicidad histórica…",
          true
        );
        cargarHistorico(estado.grupo.id);
      } else if (cacheHistorico === null) {
        actualizarEstadoHistorico(
          "No se pudo cargar la sismicidad histórica.",
          true
        );
      } else {
        const total =
          (cacheHistorico.perfil && cacheHistorico.perfil.total) || 0;
        actualizarEstadoHistorico(
          (cacheHistorico.label || "Sismicidad histórica") +
            " · " +
            total +
            " punto" +
            (total === 1 ? "" : "s"),
          true
        );
      }
    } else {
      actualizarEstadoHistorico("", false);
    }
    const eventos = eventosPerfilFiltrados();
    const eventosPlot = eventosParaPlot(eventos);
    const trazas = [];
    if (
      mostrarHistorico &&
      cacheHistorico &&
      cacheHistorico.perfil &&
      (cacheHistorico.perfil.along || []).length
    ) {
      trazas.push({
        type: "scatter",
        mode: "markers",
        x: cacheHistorico.perfil.along,
        y: cacheHistorico.perfil.prof,
        marker: { size: 3, color: "#8c8c8c", opacity: 0.35 },
        hoverinfo: "skip",
        showlegend: false,
        name: "Sismicidad histórica",
      });
    }
    if ((grafico.topo_p || []).length) {
      trazas.push({
        type: "scatter",
        mode: "lines",
        x: grafico.topo_p,
        y: (grafico.topo_alt || []).map(function (valor) {
          return valor === null || valor === undefined ? null : valor / 1000.0;
        }),
        line: { color: "#b8a37a", width: 1 },
        fill: "tozeroy",
        fillcolor: "rgba(232, 220, 194, 0.55)",
        hoverinfo: "skip",
        name: "Topografía",
      });
    }
    if ((grafico.slab_p || []).length) {
      trazas.push({
        type: "scatter",
        mode: "lines",
        x: grafico.slab_p,
        y: (grafico.slab_depth || []).map(function (valor) {
          return valor === null || valor === undefined ? null : -valor;
        }),
        line: { color: "#1f1f1f", width: 2 },
        hoverinfo: "skip",
        name: "Slab",
      });
    }
    const superpuestosPerfil = trazaSuperpuestos(eventosPlot, true);
    if (superpuestosPerfil) {
      trazas.push(superpuestosPerfil);
    }
    const indiceEventos = trazas.length;
    trazas.push({
      type: "scatter",
      mode: "markers",
      x: eventosPlot.map(function (evento) {
        return evento.along_km;
      }),
      y: eventosPlot.map(function (evento) {
        return -evento.prof;
      }),
      text: eventosPlot.map(function (evento) {
        return evento.fecha + " · " + etiquetaFuente(evento);
      }),
      customdata: eventosPlot,
      marker: {
        size: eventosPlot.map(function (evento) {
          return estado.evento && estado.evento.id === evento.id ? 16 : 11;
        }),
        color: eventosPlot.map(colorEvento),
        line: {
          color: eventosPlot.map(colorBorde),
          width: eventosPlot.map(anchoEvento),
        },
      },
      hoverinfo: "none",
      name: "Eventos",
    });

    if (window.RCSMinasMapa) {
      const eventoMina = eventoMinaVisible(eventos);
      estado.trazaMinaPerfil = trazas.length;
      trazas.push(
        window.RCSMinasMapa.trazaPerfil(
          eventoMina && eventoMina.mina,
          grafico.topo_p,
          grafico.topo_alt
        )
      );
    } else {
      estado.trazaMinaPerfil = null;
    }

    const shapes = [
      {
        type: "line",
        xref: "paper",
        x0: 0,
        x1: 1,
        y0: 0,
        y1: 0,
        line: { color: "#adb5bd", width: 1, dash: "dot" },
      },
    ];
    // La capa histórica no entra en el rango: si entra, el perfil cambia de
    // escala al activar la casilla. Se conserva el encuadre entre rerenderizados.
    const xs = [];
    const ys = [];
    (grafico.topo_p || []).concat(grafico.slab_p || []).concat(
      eventos.map(function (evento) { return evento.along_km; })
    ).forEach(function (valor) {
      if (typeof valor === "number" && Number.isFinite(valor)) xs.push(valor);
    });
    (grafico.topo_alt || []).forEach(function (valor) {
      if (typeof valor === "number" && Number.isFinite(valor)) ys.push(valor / 1000.0);
    });
    (grafico.slab_depth || []).forEach(function (valor) {
      if (typeof valor === "number" && Number.isFinite(valor)) ys.push(-valor);
    });
    eventos.forEach(function (evento) { ys.push(-evento.prof); });
    const eventoMina = eventoMinaVisible(eventos);
    if (window.RCSMinasMapa && eventoMina && eventoMina.mina) {
      const alongMina = Number(eventoMina.mina.along_km);
      if (Number.isFinite(alongMina)) {
        xs.push(alongMina);
        ys.push(
          window.RCSMinasMapa.altitudTopo(
            alongMina,
            grafico.topo_p,
            grafico.topo_alt
          )
        );
      }
    }
    const xMin = xs.length ? Math.min.apply(null, xs) : undefined;
    const xMax = xs.length ? Math.max.apply(null, xs) : undefined;
    const yMin = ys.length ? Math.min.apply(null, ys) : undefined;
    const yMax = ys.length ? Math.max.apply(null, ys) : undefined;
    const layout = {
      margin: { l: 55, r: 15, t: 15, b: 45 },
      xaxis: {
        title: "Distancia a lo largo del perfil (km)",
        range: rangoConMargen(xMin, xMax, 10, 0.03),
        zeroline: false,
      },
      yaxis: {
        title: "Elevación / Profundidad (km)",
        range: rangoConMargen(yMin, yMax, 8, 0.08),
        zeroline: true,
      },
      showlegend: false,
      paper_bgcolor: "#ffffff",
      plot_bgcolor: "#ffffff",
      shapes: shapes,
      uirevision: estado.grupo.id,
    };
    window.Plotly.react(perfilEl, trazas, layout, {
      responsive: true,
      displaylogo: false,
    });
    estado.trazaPerfil = indiceEventos;
    if (!perfilEl._panelClick) {
      perfilEl._panelClick = true;
      perfilEl.on("plotly_click", function (evento) {
        const seleccion = evento.points[0];
        if (!seleccion || seleccion.curveNumber !== estado.trazaPerfil) {
          return;
        }
        const punto = seleccion.customdata;
        if (punto && punto.id) {
          seleccionarEvento(punto, anclaDeEvento(evento, perfilEl));
        }
      });
      perfilEl.on("plotly_hover", function (evento) {
        const seleccion = evento.points[0];
        if (!seleccion || seleccion.curveNumber !== estado.trazaPerfil) {
          return;
        }
        const punto = seleccion.customdata;
        if (punto) {
          mostrarPrevio(punto);
        }
      });
      perfilEl.on("plotly_unhover", restaurarPrevio);
    }
  }

  function resaltarEventoMapa() {
    if (!window.Plotly || estado.trazaMapa === null) {
      return;
    }
    const eventos = eventosParaPlot(eventosVisibles());
    window.Plotly.restyle(
      mapaEl,
      {
        "marker.size": [
          eventos.map(function (evento) {
            return estado.evento && estado.evento.id === evento.id ? 18 : 13;
          }),
        ],
        "marker.line.width": [eventos.map(anchoEvento)],
        "marker.line.color": [eventos.map(colorBorde)],
      },
      [estado.trazaMapa]
    );
    if (window.RCSMinasMapa) {
      const eventoMina = eventoMinaVisible(eventos);
      window.RCSMinasMapa.actualizarPlanta(
        mapaEl,
        estado.trazaMinaMapa,
        eventoMina && eventoMina.mina
      );
    }
  }

  function resaltarEventoPerfil() {
    if (!window.Plotly || estado.trazaPerfil === null || !perfilEl) {
      return;
    }
    const eventos = eventosParaPlot(
      eventosVisibles().filter(function (evento) {
        return (
          evento.along_km !== null &&
          evento.along_km !== undefined &&
          evento.prof !== null &&
          evento.prof !== undefined
        );
      })
    );
    window.Plotly.restyle(
      perfilEl,
      {
        "marker.size": [
          eventos.map(function (evento) {
            return estado.evento && estado.evento.id === evento.id ? 16 : 11;
          }),
        ],
        "marker.line.width": [eventos.map(anchoEvento)],
        "marker.line.color": [eventos.map(colorBorde)],
      },
      [estado.trazaPerfil]
    );
    if (window.RCSMinasMapa) {
      const grafico = estado.grupo ? graficos[estado.grupo.id] : null;
      const eventoMina = eventoMinaVisible(eventos);
      window.RCSMinasMapa.actualizarPerfil(
        perfilEl,
        estado.trazaMinaPerfil,
        eventoMina && eventoMina.mina,
        grafico ? grafico.topo_p : [],
        grafico ? grafico.topo_alt : []
      );
    }
  }

  function encontrarEvento(id) {
    return datos.eventos.find(function (evento) {
      return evento.id === id;
    });
  }

  // Navegación con teclado: las flechas recorren perfiles/territorios y
  // activan los dos mapas sin necesidad de hacer clic en cada fila.
  const filasPanel = Array.from(document.querySelectorAll(".fila-panel"));
  filasPanel.forEach(function (fila) {
    fila.addEventListener("click", function (evento) {
      if (evento.target.closest("[data-ver-grupo]")) {
        return;
      }
      seleccionarGrupo(fila.dataset.grupo, fila.dataset.id);
    });
    fila.addEventListener("keydown", function (evento) {
      if (evento.target.closest("[data-ver-grupo]")) {
        return;
      }
      if (evento.key === "ArrowDown" || evento.key === "ArrowUp") {
        evento.preventDefault();
        const posicion = filasPanel.indexOf(fila);
        const destino =
          filasPanel[
            posicion + (evento.key === "ArrowDown" ? 1 : -1)
          ];
        if (destino) {
          destino.focus();
          seleccionarGrupo(destino.dataset.grupo, destino.dataset.id);
        }
        return;
      }
      if (evento.key === "Home" || evento.key === "End") {
        evento.preventDefault();
        const destino =
          evento.key === "Home"
            ? filasPanel[0]
            : filasPanel[filasPanel.length - 1];
        if (destino) {
          destino.focus();
          seleccionarGrupo(destino.dataset.grupo, destino.dataset.id);
        }
        return;
      }
      if (evento.key === "Enter" || evento.key === " ") {
        evento.preventDefault();
        seleccionarGrupo(fila.dataset.grupo, fila.dataset.id);
      }
    });
  });

  if (tbody) {
    tbody.addEventListener("click", function (evento) {
      if (evento.target.closest(".seleccion-evento-panel")) {
        return;
      }
      const fila = evento.target.closest(".fila-evento");
      if (!fila) {
        return;
      }
      const encontrado = encontrarEvento(fila.dataset.id);
      if (encontrado) {
        const ancla = window.RCSVineta
          ? window.RCSVineta.anclaDeNodo(fila)
          : null;
        seleccionarEvento(encontrado, ancla);
      }
    });
    tbody.addEventListener("keydown", function (evento) {
      if (evento.target.closest(".seleccion-evento-panel")) {
        return;
      }
      if (evento.key !== "Enter" && evento.key !== " ") {
        return;
      }
      const fila = evento.target.closest(".fila-evento");
      if (!fila) {
        return;
      }
      evento.preventDefault();
      const encontrado = encontrarEvento(fila.dataset.id);
      if (encontrado) {
        const ancla = window.RCSVineta
          ? window.RCSVineta.anclaDeNodo(fila)
          : null;
        seleccionarEvento(encontrado, ancla);
      }
    });
    tbody.addEventListener("change", function (evento) {
      const caja = evento.target.closest(".seleccion-evento-panel");
      if (!caja) {
        return;
      }
      if (caja.checked) {
        seleccionados.add(caja.value);
      } else {
        seleccionados.delete(caja.value);
      }
      guardarSeleccion();
      actualizarSeleccion();
    });
  }

  if (seleccionarTodos) {
    seleccionarTodos.addEventListener("change", function () {
      const visibles = tbody
        ? tbody.querySelectorAll(".seleccion-evento-panel")
        : [];
      visibles.forEach(function (caja) {
        caja.checked = seleccionarTodos.checked;
        if (seleccionarTodos.checked) {
          seleccionados.add(caja.value);
        } else {
          seleccionados.delete(caja.value);
        }
      });
      guardarSeleccion();
      actualizarSeleccion();
    });
  }

  if (botonDescargarTodo) {
    botonDescargarTodo.addEventListener("click", function () {
      descargarCSV(eventosGrupo(), "todo");
    });
  }
  if (botonDescargarFiltrado) {
    botonDescargarFiltrado.addEventListener("click", function () {
      descargarCSV(eventosVisibles(), "filtrado");
    });
  }
  if (botonDescargarSeleccionados) {
    botonDescargarSeleccionados.addEventListener("click", function () {
      descargarCSV(
        eventosGrupo().filter(function (evento) {
          return seleccionados.has(evento.id);
        }),
        "seleccionados"
      );
    });
  }

  if (soloSospechosos) {
    soloSospechosos.addEventListener("change", function () {
      estado.solo = soloSospechosos.checked;
      estado.evento = null;
      actualizarUrlGrupo(
        estado.grupo ? estado.grupo.tipo : "",
        estado.grupo ? estado.grupo.id : ""
      );
      cerrarVineta();
      actualizarGrupos();
      renderEventos(true);
      dibujarMapa();
      renderPerfil();
    });
  }
  if (soloCruce) {
    soloCruce.addEventListener("change", function () {
      estado.soloCruce = soloCruce.checked;
      estado.evento = null;
      actualizarUrlGrupo(
        estado.grupo ? estado.grupo.tipo : "",
        estado.grupo ? estado.grupo.id : ""
      );
      cerrarVineta();
      actualizarGrupos();
      renderEventos(true);
      dibujarMapa();
      renderPerfil();
    });
  }
  if (filtroAnalista) {
    filtroAnalista.addEventListener("change", function () {
      estado.analista = filtroAnalista.value;
      estado.evento = null;
      actualizarUrlGrupo(
        estado.grupo ? estado.grupo.tipo : "",
        estado.grupo ? estado.grupo.id : ""
      );
      cerrarVineta();
      actualizarGrupos();
      renderEventos(true);
      dibujarMapa();
      renderPerfil();
    });
  }
  if (limpiarFiltros) {
    limpiarFiltros.addEventListener("click", function () {
      estado.solo = false;
      estado.soloCruce = false;
      estado.analista = "";
      if (soloSospechosos) {
        soloSospechosos.checked = false;
      }
      if (soloCruce) {
        soloCruce.checked = false;
      }
      if (filtroAnalista) {
        filtroAnalista.value = "";
      }
      estado.evento = null;
      actualizarUrlGrupo(
        estado.grupo ? estado.grupo.tipo : "",
        estado.grupo ? estado.grupo.id : ""
      );
      cerrarVineta();
      actualizarGrupos();
      renderEventos(true);
      dibujarMapa();
      renderPerfil();
    });
  }
  if (cerrarEventoEl) {
    cerrarEventoEl.addEventListener("click", limpiarEvento);
  }
  document.addEventListener("rcs:vineta-cerrada", limpiarEvento);

  function resaltarListado() {
    if (!listadoEl) {
      return;
    }
    listadoEl.classList.remove("listado-resaltado");
    void listadoEl.offsetWidth;
    listadoEl.classList.add("listado-resaltado");
    window.setTimeout(function () {
      listadoEl.classList.remove("listado-resaltado");
    }, 1800);
  }

  function ajustarMargenes() {
    if (!filtrosEl) {
      return;
    }
    const fija = window.getComputedStyle(filtrosEl).position === "sticky";
    const margen = fija
      ? Math.ceil(filtrosEl.getBoundingClientRect().height + 16)
      : 16;
    if (listadoEl) {
      listadoEl.style.scrollMarginTop = margen + "px";
      const altoFiltros = fija
        ? Math.ceil(filtrosEl.getBoundingClientRect().height)
        : 0;
      listadoEl.style.setProperty("--tabla-scroll-top", altoFiltros + "px");
      const contenedorTabla = listadoEl.querySelector(
        ".table-responsive.tabla-listado-scroll"
      );
      if (contenedorTabla) {
        const disponible = Math.max(
          320,
          window.innerHeight - altoFiltros - 190
        );
        contenedorTabla.style.setProperty(
          "--tabla-listado-alto",
          disponible + "px"
        );
      }
    }
    if (gruposEl) {
      gruposEl.style.scrollMarginTop = margen + "px";
    }
  }

  function desplazarAlListado() {
    if (!listadoEl) {
      return;
    }
    ajustarMargenes();
    const caja = listadoEl.getBoundingClientRect();
    if (caja.top < 0 || caja.bottom > window.innerHeight) {
      listadoEl.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    resaltarListado();
  }

  document.querySelectorAll("[data-ir-listado]").forEach(function (enlace) {
    enlace.addEventListener("click", function (evento) {
      evento.preventDefault();
      desplazarAlListado();
    });
  });
  document.querySelectorAll("[data-volver-paneles]").forEach(function (enlace) {
    enlace.addEventListener("click", function (evento) {
      evento.preventDefault();
      ajustarMargenes();
      const destino = gruposEl || filtrosEl;
      if (destino) {
        destino.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  });

  ajustarMargenes();
  window.addEventListener("resize", ajustarMargenes);

  if (historicoCheckbox) {
    historicoCheckbox.addEventListener("change", function () {
      mostrarHistorico = historicoCheckbox.checked;
      try {
        window.localStorage.setItem(
          CLAVE_HISTORICO,
          mostrarHistorico ? "1" : "0"
        );
      } catch (error) {
        // Sin almacenamiento disponible: se mantiene en memoria.
      }
      if (mostrarHistorico) {
        Object.keys(historicos).forEach(function (id) {
          if (historicos[id] === null) {
            delete historicos[id];
          }
        });
      }
      renderPerfil();
    });
  }

  const botonCentrarMapa = document.getElementById("panel-centrar-mapa");
  if (botonCentrarMapa) {
    botonCentrarMapa.addEventListener("click", function () {
      if (window.Plotly && mapaEl && mapaEl.data) {
        window.Plotly.relayout(mapaEl, {
          "geo.fitbounds": "locations",
        });
      }
    });
  }

  // Las regiones se piden al cargar la página; cuando llegan se redibuja el
  // mapa del grupo ya seleccionado.
  cargarRegiones();
  // Al cambiar el ancho de la tarjeta se vuelve a proyectar la capa regional.
  window.addEventListener("resize", programarOverlay);

  function mostrarErrorCargaPanel() {
    if (aviso) {
      aviso.textContent = "No se pudieron cargar los datos del panel.";
      aviso.classList.remove("d-none");
    }
  }

  function iniciarPanel() {
    if (!datos || !Array.isArray(datos.eventos)) {
      mostrarErrorCargaPanel();
      return;
    }
    cargarSeleccion();
    if (!datos.eventos.length) {
      actualizarConteos([]);
    }
    const parametros = new URLSearchParams(window.location.search);
    if (soloSospechosos && parametros.get("sospechosos") === "1") {
      soloSospechosos.checked = true;
      estado.solo = true;
    }
    if (soloCruce && parametros.get("cruce") === "1") {
      soloCruce.checked = true;
      estado.soloCruce = true;
    }
    actualizarGrupos();

    const grupoInicial = gruposEl ? gruposEl.dataset.grupoInicial || "" : "";
    const identInicial = gruposEl ? gruposEl.dataset.identInicial || "" : "";
    if (grupoInicial && identInicial) {
      seleccionarGrupo(grupoInicial, identInicial, true);
    } else if (datos.perfiles && datos.perfiles.length) {
      seleccionarGrupo("perfil", datos.perfiles[0].id, true);
    } else if (datos.territorios && datos.territorios.length) {
      seleccionarGrupo("territorio", datos.territorios[0].nombre, true);
    }
    const filaActiva = gruposEl
      ? gruposEl.querySelector(".fila-panel.table-active")
      : null;
    const scrollPendiente =
      window.RCSSenalProgreso &&
      window.RCSSenalProgreso.hayScrollPendiente();
    if (filaActiva && !scrollPendiente) {
      filaActiva.scrollIntoView({ block: "nearest" });
    }
    if (
      listadoEl &&
      listadoEl.dataset.scroll === "1" &&
      !scrollPendiente
    ) {
      window.setTimeout(desplazarAlListado, 250);
    }
  }

  if (datos) {
    iniciarPanel();
  } else if (urlDatos) {
    fetch(urlDatos, { headers: { Accept: "application/json" } })
      .then(function (respuesta) {
        if (!respuesta.ok) {
          throw new Error("No se pudieron cargar los datos del panel.");
        }
        return respuesta.json();
      })
      .then(function (payload) {
        datos = decodificarDatosPanel(payload);
        iniciarPanel();
      })
      .catch(mostrarErrorCargaPanel);
  }

  window.PanelesSeleccion = {
    clave: CLAVE_SELECCION,
    contar: function () {
      return seleccionados.size;
    },
    guardar: guardarSeleccion,
  };
})();
