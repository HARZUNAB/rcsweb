// Catálogos: normaliza las fechas del panel de filtros a AAAA-MM-DD HH:MM:SS.
(function () {
  "use strict";

  const RE_FECHA_HORA = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/;
  const RE_FECHA = /^\d{4}-\d{2}-\d{2}$/;
  const RE_FECHA_HORA_CORTA = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/;
  const MENSAJE = "Use el formato AAAA-MM-DD HH:MM:SS.";

  function normalizar(valor, fin) {
    const texto = String(valor || "").trim().replace("T", " ");
    if (RE_FECHA.test(texto)) {
      return texto + (fin ? " 23:59:59" : " 00:00:00");
    }
    if (RE_FECHA_HORA_CORTA.test(texto)) {
      return texto + ":00";
    }
    return texto;
  }

  document.querySelectorAll("[data-fecha-filtro]").forEach(function (campo) {
    const fin = campo.dataset.fechaFin === "1";

    function aplicar() {
      const normalizado = normalizar(campo.value, fin);
      if (normalizado !== campo.value) {
        campo.value = normalizado;
      }
      const minimo = campo.dataset.fechaMin || "";
      const maximo = campo.dataset.fechaMax || "";
      let mensaje = "";
      if (campo.value && !RE_FECHA_HORA.test(campo.value)) {
        mensaje = MENSAJE;
      } else if (campo.value && minimo && campo.value < minimo) {
        mensaje = "La fecha no puede ser anterior a " + minimo + ".";
      } else if (campo.value && maximo && campo.value > maximo) {
        mensaje = "La fecha no puede ser posterior a " + maximo + ".";
      }
      campo.setCustomValidity(mensaje);
    }

    campo.addEventListener("blur", aplicar);
    campo.addEventListener("change", aplicar);

    const formulario = campo.form;
    if (formulario) {
      formulario.addEventListener("submit", function (evento) {
        aplicar();
        if (!formulario.checkValidity()) {
          evento.preventDefault();
          formulario.reportValidity();
        }
      });
    }
  });
})();
