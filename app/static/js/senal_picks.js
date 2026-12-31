/* Análisis bajo demanda de la señal de estaciones sin aportar. */
(function () {
  "use strict";

  function escaparSenal(texto) {
    return String(texto)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function distanciasSenal(elemento) {
    var texto = elemento.getAttribute("data-senal-distancias") || "{}";
    try {
      var datos = JSON.parse(texto);
      return datos && typeof datos === "object" ? datos : {};
    } catch (error) {
      return {};
    }
  }

  function etiquetaSenal(parte) {
    return String(parte).split("(")[0].trim();
  }

  function detalleSenal(elemento) {
    var texto = elemento.getAttribute("data-senal-detalle") || "";
    if (!texto) {
      return {};
    }
    try {
      var datos = JSON.parse(texto);
      return datos && typeof datos === "object" ? datos : {};
    } catch (error) {
      return {};
    }
  }

  function textoOrigen(origen, meta) {
    var datos = meta && typeof meta === "object" ? meta : {};
    if (origen === "no_usada") {
      var base = "Picada no usada";
      var estado = String(datos.pick_status || "").trim().toLowerCase();
      var etiqueta = "";
      if (
        estado === "automatic" ||
        estado === "automatica" ||
        estado === "automática" ||
        estado === "auto"
      ) {
        etiqueta = "Automática";
      } else if (estado === "manual") {
        etiqueta = "Manual";
      } else if (estado) {
        etiqueta = estado;
      }
      var metodo = String(datos.pick_method || "").trim();
      if (etiqueta) {
        base += " · " + etiqueta;
        if (metodo) {
          base += " (" + metodo + ")";
        }
      }
      return base;
    }
    if (origen === "sin_picar") {
      return "Sin picar";
    }
    return "—";
  }

  function tituloOrigen(meta) {
    var datos = meta && typeof meta === "object" ? meta : {};
    var partes = [];
    var estado = String(datos.pick_status || "").trim();
    var metodo = String(datos.pick_method || "").trim();
    var autor = String(datos.pick_author || "").trim();
    if (estado) {
      partes.push("Tipo de pick: " + estado);
    }
    if (metodo) {
      partes.push("Método: " + metodo);
    }
    if (autor) {
      partes.push("Autor: " + autor);
    }
    return partes.join(" · ");
  }

  function numeroOpcional(valor) {
    if (valor === null || valor === undefined || valor === "") {
      return null;
    }
    var numero = Number(valor);
    return Number.isFinite(numero) ? numero : null;
  }

  function textoRuido(metrica) {
    var planitud = numeroOpcional(metrica && metrica.ruido_planitud_median);
    var entropia = numeroOpcional(metrica && metrica.ruido_entropia_median);
    if (planitud === null && entropia === null) {
      return "—";
    }
    var partes = [];
    if (planitud !== null) {
      partes.push("plan. " + planitud.toFixed(2));
    }
    if (entropia !== null) {
      partes.push("ent. " + entropia.toFixed(2));
    }
    return partes.join(" · ");
  }

  function tituloRuido(metrica) {
    if (!metrica || typeof metrica !== "object") {
      return "";
    }
    var partes = [];
    [
      ["Planitud", "ruido_planitud_median", 2],
      ["Entropía", "ruido_entropia_median", 2],
      ["Concentración", "ruido_concentracion_median", 2],
      ["Pendiente", "ruido_pendiente_espectral_median", 2],
    ].forEach(function (item) {
      var valor = numeroOpcional(metrica[item[1]]);
      if (valor !== null) {
        partes.push(item[0] + " " + valor.toFixed(item[2]));
      }
    });
    [
      ["Potencia mediana", "ruido_potencia_median"],
      ["Potencia máxima", "ruido_potencia_max"],
    ].forEach(function (item) {
      var valor = numeroOpcional(metrica[item[1]]);
      if (valor !== null) {
        partes.push(item[0] + " " + valor.toPrecision(4));
      }
    });
    return partes.length ? "Diagnóstico de ruido · " + partes.join(" · ") : "";
  }

  function etiquetaStream(stream) {
    return String(stream || "").split(".").slice(0, 2).join(".");
  }

  function claseEstadoSenal(estado) {
    if (estado === "P+S" || estado === "Con señal") {
      return "text-bg-success";
    }
    if (estado === "Solo P" || estado === "Dudosa") {
      return "text-bg-warning text-dark";
    }
    if (estado === "Solo S") {
      return "text-bg-info text-dark";
    }
    return "text-bg-secondary";
  }

  function tablaSenal(detalle, distancias) {
    var filas = [];
    var vistos = {};
    function agregar(mapa, estado, motivoDefecto) {
      Object.keys(mapa || {}).forEach(function (etiqueta) {
        if (vistos[etiqueta]) {
          return;
        }
        vistos[etiqueta] = true;
        var valor = mapa[etiqueta];
        var bandas = Array.isArray(valor)
          ? valor
          : (valor && valor.bandas) || [];
        var motivo =
          (valor && (valor.senal || valor.motivo)) || motivoDefecto || "";
        filas.push({
          etiqueta: etiqueta,
          bandas: bandas,
          estado: estado,
          motivo: motivo,
        });
      });
    }
    agregar(detalle.claras, detalle.s_verificada ? "P+S" : "Con señal");
    agregar(detalle.debiles, "Débil");
    agregar(detalle.solo_p, "Solo P");
    agregar(detalle.solo_s, "Solo S");
    agregar(detalle.dudosas, "Dudosa");
    if (!filas.length) {
      return "";
    }
    filas.sort(function (a, b) {
      var da = Number(distancias[a.etiqueta]);
      var db = Number(distancias[b.etiqueta]);
      if (Number.isFinite(da) && Number.isFinite(db) && da !== db) {
        return da - db;
      }
      if (Number.isFinite(da) && !Number.isFinite(db)) {
        return -1;
      }
      if (!Number.isFinite(da) && Number.isFinite(db)) {
        return 1;
      }
      return a.etiqueta.localeCompare(b.etiqueta);
    });
    var html =
      "<table class='table table-sm align-middle mb-0 rcs-senal-tabla rcs-senal-tabla-fija'>" +
      "<thead><tr>" +
      "<th>Estación</th>" +
      "<th>Estado</th>" +
      "<th class='text-end'>Dist.</th>" +
      "<th>Origen</th>" +
      "<th>Ruido</th>" +
      "<th>Bandas (Hz)</th>" +
      "<th>Evidencia</th>" +
      "</tr></thead><tbody>";
    filas.forEach(function (fila) {
      var distancia = Number(distancias[fila.etiqueta]);
      var textoDistancia = Number.isFinite(distancia)
        ? distancia.toFixed(1) + " km"
        : "—";
      var origenMeta =
        (detalle.origenes_detalle || {})[fila.etiqueta] || {};
      var origen = textoOrigen(
        (detalle.origenes || {})[fila.etiqueta],
        origenMeta
      );
      var origenTitulo = tituloOrigen(origenMeta);
      var metrica = (detalle.metricas || {})[fila.etiqueta] || {};
      var ruido = textoRuido(metrica);
      var ruidoTitulo = tituloRuido(metrica);
      var evidencia = [];
      var cc = Number(metrica.cc_max);
      if (Number.isFinite(cc)) {
        evidencia.push("CC " + cc.toFixed(2));
      }
      var sta = Number(metrica.sta_lta_max);
      if (Number.isFinite(sta)) {
        evidencia.push("STA/LTA " + sta.toFixed(1));
      }
      var lag = Number(metrica.lag_s);
      if (Number.isFinite(lag)) {
        evidencia.push("lag " + lag.toFixed(2) + " s");
      }
      var snrP = Number(metrica.p_espectral_snr_db);
      if (Number.isFinite(snrP)) {
        evidencia.push("SNR esp. P " + snrP.toFixed(1) + " dB");
      }
      var cohRef = Number(metrica.coherencia_ref);
      if (Number.isFinite(cohRef)) {
        evidencia.push("coh ref " + cohRef.toFixed(2));
      }
      var sSta = Number(metrica.s_sta_lta_max);
      if (Number.isFinite(sSta)) {
        evidencia.push("S STA/LTA " + sSta.toFixed(1));
      }
      var snrS = Number(metrica.s_espectral_snr_db);
      if (Number.isFinite(snrS)) {
        evidencia.push("SNR esp. S " + snrS.toFixed(1) + " dB");
      }
      var spObs = Number(metrica.s_p_observado_s);
      var spEsp = Number(metrica.s_p_esperado_s);
      if (Number.isFinite(spObs) && Number.isFinite(spEsp)) {
        evidencia.push(
          "S-P " + spObs.toFixed(1) + "/" + spEsp.toFixed(1) + " s"
        );
      }
      var textoEvidencia = evidencia.join(" · ") || "—";
      var detalleEvidencia = metrica.motivo || "";
      if (metrica.banda) {
        detalleEvidencia +=
          (detalleEvidencia ? " · banda " : "banda ") + metrica.banda;
      }
      [
        ["entropía P", metrica.p_espectral_entropia, 2],
        ["planitud P", metrica.p_espectral_planitud, 2],
        ["f P", metrica.p_espectral_frecuencia_hz, 2],
        ["ancho P", metrica.p_espectral_ancho_banda_hz, 2],
        ["entropía S", metrica.s_espectral_entropia, 2],
        ["planitud S", metrica.s_espectral_planitud, 2],
        ["f S", metrica.s_espectral_frecuencia_hz, 2],
        ["ancho S", metrica.s_espectral_ancho_banda_hz, 2],
      ].forEach(function (item) {
        var valor = Number(item[1]);
        if (Number.isFinite(valor)) {
          detalleEvidencia +=
            (detalleEvidencia ? " · " : "") +
            item[0] + " " + valor.toFixed(item[2]);
        }
      });
      var diferencia = Number(metrica.s_p_diferencia_s);
      if (Number.isFinite(diferencia)) {
        detalleEvidencia +=
          (detalleEvidencia ? " · " : "") +
          "ΔS-P " +
          diferencia.toFixed(1) +
          " s";
      }
      html +=
        "<tr>" +
        "<td class='text-nowrap fw-semibold'>" +
        escaparSenal(fila.etiqueta) +
        "</td>" +
        "<td class='text-nowrap'" +
        (fila.motivo
          ? " title='" + escaparSenal(fila.motivo) + "'"
          : "") +
        ">" +
        "<span class='badge " +
        claseEstadoSenal(fila.estado) +
        "'>" +
        escaparSenal(fila.estado) +
        "</span>" +
        "</td>" +
        "<td class='text-end text-nowrap'>" +
        escaparSenal(textoDistancia) +
        "</td>" +
        "<td class='text-nowrap'" +
        (origenTitulo
          ? " title='" + escaparSenal(origenTitulo) + "'"
          : "") +
        ">" +
        escaparSenal(origen) +
        "</td>" +
        "<td class='text-nowrap'" +
        (ruidoTitulo
          ? " title='" + escaparSenal(ruidoTitulo) + "'"
          : "") +
        ">" +
        escaparSenal(ruido) +
        "</td>" +
        "<td class='text-nowrap'>" +
        escaparSenal((fila.bandas || []).join(", ")) +
        "</td>" +
        "<td class='text-nowrap'" +
        (detalleEvidencia
          ? " title='" + escaparSenal(detalleEvidencia) + "'"
          : "") +
        ">" +
        escaparSenal(textoEvidencia) +
        "</td>" +
        "</tr>";
    });
    html += "</tbody></table>";
    var leyenda =
      "<div class='small text-secondary mb-1'>" +
      "<span class='badge text-bg-success'>P+S</span> clara · " +
      "<span class='badge text-bg-warning text-dark'>Solo P / Dudosa</span> · " +
      "<span class='badge text-bg-info text-dark'>Solo S</span> · " +
      "<span class='badge text-bg-secondary'>Débil</span>" +
      "</div>" +
      "<div class='small text-secondary mb-1'>" +
      "Origen: tipo de pick cuando no fue usada · " +
      "Ruido: diagnóstico espectral (planitud · entropía)" +
      "</div>";
    html =
      (detalle.s_verificada
        ? "<div class='small text-secondary mb-1'>" +
          "Verificación P+S activa</div>"
        : "<div class='small text-warning mb-1'>" +
          "Verificación S-P no disponible en este resultado</div>") +
      leyenda +
      html;
    if (detalle.referencia) {
      var referencia = etiquetaStream(detalle.referencia);
      var distReferencia = Number(distancias[referencia]);
      var sufijo = Number.isFinite(distReferencia)
        ? " · " + distReferencia.toFixed(1) + " km"
        : "";
      html =
        "<div class='small text-secondary mb-1'>Referencia usada: " +
        escaparSenal(referencia + sufijo) +
        "</div>" +
        html;
    }
    return html;
  }

  function contenidoSenal(elemento) {
    var detalle = detalleSenal(elemento);
    var distancias = Object.assign(
      {},
      distanciasSenal(elemento),
      detalle.distancias || {}
    );
    if (
      detalle.claras ||
      detalle.debiles ||
      detalle.dudosas ||
      detalle.solo_p ||
      detalle.solo_s
    ) {
      var tabla = tablaSenal(detalle, distancias);
      if (tabla) {
        return tabla;
      }
    }
    var texto = elemento.getAttribute("data-senal-estaciones") || "";
    var partes = texto
      .split(";")
      .map(function (parte) {
        return parte.trim();
      })
      .filter(function (parte) {
        return Boolean(parte);
      });
    if (!partes.length) {
      return "Sin detalle disponible";
    }
    partes.sort(function (a, b) {
      var da = Number(distancias[etiquetaSenal(a)]);
      var db = Number(distancias[etiquetaSenal(b)]);
      if (Number.isFinite(da) && Number.isFinite(db) && da !== db) {
        return da - db;
      }
      if (Number.isFinite(da) && !Number.isFinite(db)) {
        return -1;
      }
      if (!Number.isFinite(da) && Number.isFinite(db)) {
        return 1;
      }
      return a.localeCompare(b);
    });
    return (
      "<div class='text-secondary mb-1'>" +
      "Bandas donde se confirmó la señal (Hz)</div>" +
      "<ul class='mb-0 ps-3 rcs-senal-lista'>" +
      partes
        .map(function (parte) {
          var distancia = distancias[etiquetaSenal(parte)];
          var sufijo = "";
          if (distancia !== undefined && distancia !== null) {
            var numero = Number(distancia);
            if (Number.isFinite(numero)) {
              sufijo = " · " + numero.toFixed(1) + " km";
            }
          }
          return "<li>" + escaparSenal(parte) + sufijo + "</li>";
        })
        .join("") +
      "</ul>"
    );
  }

  function listaPermitidaSenal() {
    // Bootstrap no incluye etiquetas de tabla en su allowlist por defecto y
    // elimina la tabla del popover al sanitizar. Se habilitan solo las
    // etiquetas y atributos que genera este archivo.
    var popover = window.bootstrap && window.bootstrap.Popover;
    var base =
      (popover && popover.Default && popover.Default.allowList) || {};
    var comodin = (base["*"] || []).slice();
    if (comodin.indexOf("title") === -1) {
      comodin.push("title");
    }
    return Object.assign({}, base, {
      "*": comodin,
      table: [],
      thead: [],
      tbody: [],
      tr: [],
      th: [],
      td: ["title"],
    });
  }

  function inicializarPopovers(alcance) {
    if (!window.bootstrap || !window.bootstrap.Popover) {
      return;
    }
    var allowList = listaPermitidaSenal();
    (alcance || document)
      .querySelectorAll(".js-senal-detalle")
      .forEach(function (elemento) {
        if (window.bootstrap.Popover.getInstance(elemento)) {
          return;
        }
        new window.bootstrap.Popover(elemento, {
          trigger: "focus",
          placement: "top",
          container: "body",
          html: true,
          sanitize: true,
          allowList: allowList,
          customClass: "rcs-senal-popover",
          content: contenidoSenal(elemento),
        });
      });
  }

  window.RCSSenalPicks = { inicializarPopovers: inicializarPopovers };
  inicializarPopovers(document);

  var raiz = document.getElementById("senal-picks");
  if (!raiz) {
    return;
  }

  var barra = document.getElementById("senal-picks-barra");
  var estado = document.getElementById("senal-picks-estado");
  var botonSeleccionados = document.getElementById("btn-senal-seleccionados");
  var botonRevision = document.getElementById(
    "btn-senal-revision-seleccionados"
  );
  var botonCorrida = document.getElementById("btn-senal-corrida");
  var botonReanalizarSinDatos = document.getElementById(
    "btn-senal-reanalizar-sin-datos"
  );
  var botonReanalizarTodo = document.getElementById(
    "btn-senal-reanalizar-todo"
  );
  var botonPausar = document.getElementById("btn-senal-pausar");
  var botonReanudar = document.getElementById("btn-senal-reanudar");
  var botonCancelar = document.getElementById("btn-senal-cancelar");
  var controles = document.getElementById("senal-run-controles");
  var runResumen = document.getElementById("senal-run-resumen");
  var seleccionarTodos = document.getElementById("senal-seleccionar-todos");
  var temporizador = null;
  var runTimer = null;
  var runActual = "";
  var enCurso = false;
  var SCROLL_KEY = "rcs:senal-scroll";
  var CLAVE_TAREA = "rcs:senal-tarea-lista:";
  var avisoFlotante = null;
  var recargaTimer = null;

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function claveTareaLista() {
    return CLAVE_TAREA + window.location.pathname;
  }

  function guardarTareaLista(taskId) {
    try {
      window.sessionStorage.setItem(claveTareaLista(), String(taskId || ""));
    } catch (error) {
      // Sin almacenamiento la tarea sigue, pero no se retoma al recargar.
    }
  }

  function leerTareaLista() {
    try {
      return window.sessionStorage.getItem(claveTareaLista()) || "";
    } catch (error) {
      return "";
    }
  }

  function borrarTareaLista() {
    try {
      window.sessionStorage.removeItem(claveTareaLista());
    } catch (error) {
      // Sin almacenamiento no hay nada que borrar.
    }
  }

  function texto(mensaje, clase) {
    if (!estado) {
      return;
    }
    estado.className = "small mt-1 " + (clase || "text-secondary");
    estado.textContent = mensaje;
  }

  function claseAviso(clase) {
    if (clase === "text-danger") {
      return "alert-danger";
    }
    if (clase === "text-warning") {
      return "alert-warning";
    }
    if (clase === "text-success") {
      return "alert-success";
    }
    return "alert-info";
  }

  function mostrarAviso(mensaje, clase) {
    if (!mensaje) {
      return;
    }
    var componente = window.RCSSenalProgreso;
    if (componente) {
      if (clase === "alert-danger") {
        componente.error(mensaje);
      } else {
        componente.mensaje(mensaje, clase);
      }
      return;
    }
    if (!avisoFlotante) {
      avisoFlotante = document.createElement("div");
      avisoFlotante.id = "senal-aviso-flotante";
      avisoFlotante.setAttribute("role", "status");
      avisoFlotante.setAttribute("aria-live", "polite");
      avisoFlotante.className =
        "alert shadow position-fixed bottom-0 end-0 m-3 py-2 px-3";
      avisoFlotante.style.zIndex = "1080";
      avisoFlotante.style.maxWidth = "min(32rem, calc(100vw - 2rem))";
      document.body.appendChild(avisoFlotante);
    }
    avisoFlotante.className =
      "alert shadow position-fixed bottom-0 end-0 m-3 py-2 px-3 " +
      (clase || "alert-info");
    avisoFlotante.textContent = mensaje;
  }

  function iniciarAviso(mensaje) {
    texto(mensaje, "text-secondary");
    var componente = window.RCSSenalProgreso;
    if (componente) {
      componente.iniciar(mensaje || "Analizando señal…");
    } else {
      mostrarAviso(mensaje, "alert-info");
    }
  }

  function programarRecarga(mensaje) {
    var componente = window.RCSSenalProgreso;
    if (componente) {
      componente.recargar(
        mensaje || "Análisis de señal completado.",
        { segundos: 3 }
      );
      return;
    }
    if (recargaTimer) {
      window.clearTimeout(recargaTimer);
    }
    recargaTimer = window.setTimeout(function () {
      var guardado = false;
      try {
        window.sessionStorage.setItem(
          SCROLL_KEY,
          String(window.scrollY || 0)
        );
        guardado = true;
      } catch (error) {
        // Sin almacenamiento: se recarga sin conservar la posición.
      }
      if (guardado && "scrollRestoration" in window.history) {
        // Evita que la restauración nativa pise la posición guardada.
        window.history.scrollRestoration = "manual";
      }
      window.location.reload();
    }, 2500);
  }

  function restaurarScroll() {
    var guardado = null;
    try {
      guardado = window.sessionStorage.getItem(SCROLL_KEY);
    } catch (error) {
      return;
    }
    if (guardado === null) {
      return;
    }
    try {
      window.sessionStorage.removeItem(SCROLL_KEY);
    } catch (error) {
      // La clave se ignora si no se puede borrar.
    }
    var posicion = parseInt(guardado, 10);
    if (isNaN(posicion)) {
      return;
    }
    var aplicar = function () {
      try {
        window.scrollTo({ top: posicion, left: 0, behavior: "instant" });
      } catch (error) {
        window.scrollTo(0, posicion);
      }
    };
    aplicar();
    window.setTimeout(aplicar, 0);
    window.addEventListener("load", aplicar, { once: true });
  }

  function progreso(porcentaje, mensaje, clase) {
    if (barra) {
      var valor = Math.max(0, Math.min(100, porcentaje));
      barra.style.width = valor + "%";
      barra.textContent = Math.round(valor) + "%";
    }
    if (mensaje) {
      texto(mensaje, clase || "text-secondary");
      if (enCurso) {
        var componente = window.RCSSenalProgreso;
        if (componente) {
          componente.actualizar(porcentaje, mensaje);
        } else {
          mostrarAviso(mensaje, claseAviso(clase));
        }
      }
    }
  }

  function bloquearBotones(bloqueado) {
    document
      .querySelectorAll(".senal-picks-form button")
      .forEach(function (boton) {
        boton.disabled = bloqueado;
      });
    [botonCorrida, botonReanalizarSinDatos, botonReanalizarTodo].forEach(
      function (boton) {
        if (boton) {
          boton.disabled = bloqueado;
        }
      }
    );
    actualizarBotonSeleccionados();
  }

  function terminar() {
    if (temporizador) {
      window.clearInterval(temporizador);
      temporizador = null;
    }
    if (runTimer) {
      window.clearInterval(runTimer);
      runTimer = null;
    }
    borrarTareaLista();
    enCurso = false;
    bloquearBotones(false);
  }

  function seleccionRevisionPendiente() {
    return Array.prototype.filter.call(
      document.querySelectorAll(".seleccion-revision:checked"),
      function (casilla) {
        return casilla.dataset.senalPendiente === "1" && casilla.dataset.evento;
      }
    );
  }

  function actualizarBotonRevision() {
    if (!botonRevision) {
      return;
    }
    var total = seleccionRevisionPendiente().length;
    botonRevision.disabled = enCurso || total === 0;
    botonRevision.textContent = total
      ? "Analizar señal (" + total + ")"
      : "Analizar señal";
  }

  function actualizarBotonSeleccionados() {
    if (botonSeleccionados) {
      var marcados = document.querySelectorAll(".senal-seleccion:checked");
      botonSeleccionados.disabled = enCurso || marcados.length === 0;
    }
    actualizarBotonRevision();
  }

  function mostrarActualizar() {
    if (!estado) {
      return;
    }
    estado.className = "small mt-1 text-success";
    estado.textContent = estado.textContent.replace(/\s*\[Actualizar lista\]$/, "");
    var enlace = document.createElement("a");
    enlace.href = window.location.href;
    enlace.className = "ms-2";
    enlace.textContent = "[Actualizar lista]";
    estado.appendChild(enlace);
  }

  function resumen(resultado) {
    var eventos = resultado.eventos || 0;
    var conSenal = resultado.con_senal || 0;
    var soloP = resultado.solo_p || 0;
    var debiles = resultado.debiles || 0;
    var sinSenal = resultado.sin_senal || 0;
    var sinDatos = resultado.sin_datos || 0;
    var errores = resultado.errores || 0;
    var partes = [
      "Listo: " + eventos + " eventos",
      conSenal + " con señal",
    ];
    if (soloP) {
      partes.push(soloP + " solo P");
    }
    if (debiles) {
      partes.push(debiles + " débiles");
    }
    partes.push(sinSenal + " sin señal clara", sinDatos + " sin datos");
    if (errores) {
      partes.push(errores + " con error");
    }
    return partes.join(" · ");
  }

  /* ---------- Lote corto ---------- */

  function consultar(url) {
    fetch(url, { headers: { Accept: "application/json" } })
      .then(function (respuesta) {
        return respuesta.json();
      })
      .then(function (datos) {
        if (datos.estado === "ok") {
          var resultado = datos.resultado || {};
          var resumenTexto = resumen(resultado);
          progreso(100, resumenTexto, "text-success");
          mostrarActualizar();
          terminar();
          if (Number(resultado.eventos || 0) > 0) {
            programarRecarga(
              "Análisis de señal completado: " + resumenTexto + "."
            );
          } else if (window.RCSSenalProgreso) {
            window.RCSSenalProgreso.completar(
              "Análisis terminado: no había eventos pendientes."
            );
          } else {
            mostrarAviso(
              "Análisis terminado: no había eventos pendientes.",
              "alert-info"
            );
          }
          return;
        }
        if (datos.estado === "error") {
          var error = datos.mensaje || "No se pudo analizar la señal.";
          texto(error, "text-danger");
          mostrarAviso(error, "alert-danger");
          terminar();
          return;
        }
        var total = datos.total || 0;
        var procesados = datos.procesados || 0;
        var paso = datos.paso || 0;
        var pasoTotal = datos.paso_total || 0;
        if (pasoTotal > 0) {
          progreso(
            (paso / pasoTotal) * 100,
            datos.fase || "Analizando señal…"
          );
        } else if (total > 0) {
          progreso(
            (procesados / total) * 100,
            datos.fase ||
              "Procesando " + procesados + " de " + total +
                (datos.evento ? ": " + datos.evento : "")
          );
        } else {
          var fase = datos.fase || "Analizando señal…";
          progreso(0, fase);
        }
      })
      .catch(function () {
        texto(
          "Sin conexión con el servidor; reintentando el estado…",
          "text-warning"
        );
      });
  }

  function iniciar(url) {
    if (temporizador) {
      window.clearInterval(temporizador);
      temporizador = null;
    }
    progreso(0, "Analizando señal…");
    consultar(url);
    temporizador = window.setInterval(function () {
      consultar(url);
    }, 2000);
  }

  function enviar(datos) {
    if (enCurso) {
      return;
    }
    enCurso = true;
    bloquearBotones(true);
    iniciarAviso("Encolando el análisis…");
    fetch(raiz.dataset.url, {
      method: "POST",
      body: datos,
      headers: { Accept: "application/json" },
    })
      .then(function (respuesta) {
        return respuesta.json().then(function (contenido) {
          return { ok: respuesta.ok, datos: contenido };
        });
      })
      .then(function (resultado) {
        var contenido = resultado.datos || {};
        if (!resultado.ok || contenido.estado === "error") {
          var error =
            contenido.mensaje || "No se pudo encolar el análisis.";
          texto(error, "text-danger");
          mostrarAviso(error, "alert-danger");
          terminar();
          return;
        }
        if (!contenido.task_id) {
          var sinTarea = "El análisis no devolvió una tarea.";
          texto(sinTarea, "text-danger");
          mostrarAviso(sinTarea, "alert-danger");
          terminar();
          return;
        }
        guardarTareaLista(contenido.task_id);
        var plantilla = raiz.dataset.estadoUrl || "";
        iniciar(plantilla.replace("__TASK__", contenido.task_id));
      })
      .catch(function () {
        var error = "No se pudo encolar el análisis.";
        texto(error, "text-danger");
        mostrarAviso(error, "alert-danger");
        terminar();
      });
  }

  /* ---------- Corrida larga ---------- */

  function urlRun(plantilla, runId) {
    return (plantilla || "").replace("__RUN__", runId);
  }

  function resumenCorrida(datos) {
    var partes = [
      "Corrida: " + (datos.procesados || 0) + " de " + (datos.total || 0),
      (datos.con_senal || 0) + " con señal",
      (datos.sin_senal || 0) + " sin señal clara",
      (datos.sin_datos || 0) + " sin datos",
    ];
    if (datos.errores) {
      partes.push(datos.errores + " con error");
    }
    if (datos.pendientes) {
      partes.push(datos.pendientes + " pendientes");
    }
    return partes.join(" · ");
  }

  function mostrarControles(datos) {
    if (!controles) {
      return;
    }
    controles.classList.remove("d-none");
    if (botonPausar) {
      botonPausar.classList.toggle("d-none", !datos.puede_pausar);
    }
    if (botonReanudar) {
      botonReanudar.classList.toggle("d-none", !datos.puede_reanudar);
    }
    if (botonCancelar) {
      botonCancelar.classList.toggle("d-none", !datos.puede_cancelar);
    }
  }

  function ocultarControles() {
    if (controles) {
      controles.classList.add("d-none");
    }
  }

  function finalizarCorrida(datos) {
    if (runTimer) {
      window.clearInterval(runTimer);
      runTimer = null;
    }
    enCurso = false;
    bloquearBotones(false);
    ocultarControles();
    runActual = "";
    if (runResumen && datos) {
      runResumen.textContent = resumenCorrida(datos);
    }
  }

  function pintarCorrida(datos) {
    var total = datos.total || 0;
    var procesados = datos.procesados || 0;
    if (total > 0) {
      progreso(
        (procesados / total) * 100,
        "Corrida " + procesados + " de " + total +
          (datos.evento ? ": " + datos.evento : ""),
        "text-secondary"
      );
    }
    if (runResumen) {
      runResumen.textContent = resumenCorrida(datos);
    }
    mostrarControles(datos);
  }

  function consultarCorrida(runId) {
    fetch(urlRun(raiz.dataset.runEstadoUrl, runId), {
      headers: { Accept: "application/json" },
    })
      .then(function (respuesta) {
        return respuesta.json();
      })
      .then(function (datos) {
        pintarCorrida(datos);
        if (datos.estado === "done") {
          texto("Corrida completada.", "text-success");
          mostrarActualizar();
          finalizarCorrida(datos);
          programarRecarga(
            "Corrida completada: " + resumenCorrida(datos) + "."
          );
          return;
        }
        if (datos.estado === "cancelled") {
          texto("Corrida cancelada.", "text-secondary");
          mostrarAviso(
            "Corrida cancelada. Los resultados parciales se conservan.",
            "alert-warning"
          );
          finalizarCorrida(datos);
          return;
        }
        if (datos.estado === "error") {
          var error = datos.mensaje || "La corrida falló.";
          texto(error, "text-danger");
          mostrarAviso(error, "alert-danger");
          finalizarCorrida(datos);
          return;
        }
        if (datos.estado === "paused") {
          var pausa = datos.mensaje || "Corrida pausada.";
          texto(pausa, "text-warning");
          mostrarAviso(pausa, "alert-warning");
          if (runTimer) {
            window.clearInterval(runTimer);
            runTimer = null;
          }
          enCurso = true;
          bloquearBotones(true);
          mostrarControles(datos);
        }
      })
      .catch(function () {
        var error = "No se pudo consultar el estado de la corrida.";
        texto(error, "text-danger");
        mostrarAviso(error, "alert-danger");
        finalizarCorrida(null);
      });
  }

  function iniciarCorrida(runId) {
    runActual = runId;
    enCurso = true;
    bloquearBotones(true);
    if (runTimer) {
      window.clearInterval(runTimer);
    }
    consultarCorrida(runId);
    runTimer = window.setInterval(function () {
      consultarCorrida(runId);
    }, 2000);
  }

  function crearCorrida(modo) {
    if (enCurso) {
      return;
    }
    enCurso = true;
    bloquearBotones(true);
    iniciarAviso("Creando corrida…");
    var parametros = new URLSearchParams(window.location.search);
    var datos = new FormData();
    datos.append("csrf_token", csrfToken());
    datos.append("fuente", raiz.dataset.fuente || "");
    datos.append("orden", parametros.get("orden") || "recomendado");
    datos.append("modo", modo || "pendientes");
    fetch(raiz.dataset.runUrl, {
      method: "POST",
      body: datos,
      headers: { Accept: "application/json" },
    })
      .then(function (respuesta) {
        return respuesta.json().then(function (contenido) {
          return { ok: respuesta.ok, datos: contenido };
        });
      })
      .then(function (resultado) {
        var contenido = resultado.datos || {};
        if (!resultado.ok || contenido.estado === "error") {
          var error = contenido.mensaje || "No se pudo crear la corrida.";
          texto(error, "text-danger");
          mostrarAviso(error, "alert-danger");
          terminar();
          return;
        }
        if (!contenido.run_id) {
          var sinCorrida = "La corrida no devolvió identificador.";
          texto(sinCorrida, "text-danger");
          mostrarAviso(sinCorrida, "alert-danger");
          terminar();
          return;
        }
        iniciarCorrida(contenido.run_id);
      })
      .catch(function () {
        var error = "No se pudo crear la corrida.";
        texto(error, "text-danger");
        mostrarAviso(error, "alert-danger");
        terminar();
      });
  }

  function accionCorrida(accion) {
    if (!runActual) {
      return;
    }
    var plantillas = {
      pausar: raiz.dataset.runPausarUrl,
      reanudar: raiz.dataset.runReanudarUrl,
      cancelar: raiz.dataset.runCancelarUrl,
    };
    var plantilla = plantillas[accion];
    if (!plantilla) {
      return;
    }
    var datos = new FormData();
    datos.append("csrf_token", csrfToken());
    fetch(urlRun(plantilla, runActual), {
      method: "POST",
      body: datos,
      headers: { Accept: "application/json" },
    })
      .then(function (respuesta) {
        return respuesta.json();
      })
      .then(function (contenido) {
        if (contenido.estado === "error") {
          var error =
            contenido.mensaje || "No se pudo completar la acción.";
          texto(error, "text-danger");
          mostrarAviso(error, "alert-danger");
          return;
        }
        if (accion === "reanudar") {
          iniciarCorrida(runActual);
        } else {
          consultarCorrida(runActual);
        }
      })
      .catch(function () {
        var error = "No se pudo completar la acción.";
        texto(error, "text-danger");
        mostrarAviso(error, "alert-danger");
      });
  }

  /* ---------- Eventos de la interfaz ---------- */

  document.querySelectorAll(".senal-picks-form").forEach(function (formulario) {
    formulario.addEventListener("submit", function (evento) {
      evento.preventDefault();
      enviar(new FormData(formulario));
    });
  });

  if (seleccionarTodos) {
    seleccionarTodos.addEventListener("change", function () {
      document.querySelectorAll(".senal-seleccion").forEach(function (casilla) {
        casilla.checked = seleccionarTodos.checked;
      });
      actualizarBotonSeleccionados();
    });
  }

  document.querySelectorAll(".senal-seleccion").forEach(function (casilla) {
    casilla.addEventListener("change", actualizarBotonSeleccionados);
  });

  document.addEventListener("change", function (evento) {
    var casilla = evento.target;
    if (!casilla || !casilla.classList) {
      return;
    }
    if (
      casilla.classList.contains("seleccion-revision") ||
      casilla.id === "seleccionar-todos-revision"
    ) {
      actualizarBotonRevision();
    }
  });

  if (botonRevision) {
    botonRevision.addEventListener("click", function () {
      var marcados = seleccionRevisionPendiente();
      if (!marcados.length) {
        return;
      }
      var datos = new FormData();
      datos.append("csrf_token", csrfToken());
      datos.append("fuente", raiz.dataset.fuente || "");
      marcados.forEach(function (casilla) {
        datos.append("eventos", casilla.dataset.evento);
      });
      enviar(datos);
    });
  }

  if (botonSeleccionados) {
    botonSeleccionados.addEventListener("click", function () {
      var marcados = Array.prototype.map.call(
        document.querySelectorAll(".senal-seleccion:checked"),
        function (casilla) {
          return casilla.value;
        }
      );
      if (!marcados.length) {
        return;
      }
      var datos = new FormData();
      datos.append("csrf_token", csrfToken());
      datos.append("fuente", raiz.dataset.fuente || "");
      marcados.forEach(function (evento) {
        datos.append("eventos", evento);
      });
      enviar(datos);
    });
  }

  if (botonCorrida) {
    botonCorrida.addEventListener("click", function () {
      crearCorrida("pendientes");
    });
  }
  if (botonReanalizarSinDatos) {
    botonReanalizarSinDatos.addEventListener("click", function () {
      crearCorrida("sin_datos");
    });
  }
  if (botonReanalizarTodo) {
    botonReanalizarTodo.addEventListener("click", function () {
      var textoConfirmacion =
        "Se analizarán de nuevo todos los eventos con cobertura de picks. " +
        "Esto puede tardar mucho. ¿Continuar?";
      if (window.confirm(textoConfirmacion)) {
        crearCorrida("todo");
      }
    });
  }
  if (botonPausar) {
    botonPausar.addEventListener("click", function () {
      accionCorrida("pausar");
    });
  }
  if (botonReanudar) {
    botonReanudar.addEventListener("click", function () {
      accionCorrida("reanudar");
    });
  }
  if (botonCancelar) {
    botonCancelar.addEventListener("click", function () {
      accionCorrida("cancelar");
    });
  }

  restaurarScroll();
  actualizarBotonRevision();
  // La selección de la bandeja se restaura al ejecutarse su propio script.
  window.setTimeout(actualizarBotonRevision, 0);

  var corridaInicial = raiz.dataset.runId || "";
  var tareaGuardada = !corridaInicial ? leerTareaLista() : "";
  var plantillaEstado = raiz.dataset.estadoUrl || "";
  if (corridaInicial) {
    iniciarCorrida(corridaInicial);
  } else if (tareaGuardada && plantillaEstado) {
    enCurso = true;
    bloquearBotones(true);
    iniciarAviso("Recuperando análisis de señal en curso…");
    iniciar(plantillaEstado.replace("__TASK__", tareaGuardada));
  } else {
    actualizarBotonSeleccionados();
  }
})();
