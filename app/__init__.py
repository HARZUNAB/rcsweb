"""Fábrica de la aplicación Flask."""

from __future__ import annotations

import os

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import current_user, logout_user

from .config import Config
from .domain.catalogs.manifest import ManifestError
from .domain.catalogs.manifest import validar as validar_manifiesto
from .extensions import csrf, db, login_manager, migrate
from .security import (
    etiqueta_rol,
    etiqueta_roles,
    etiquetas_usuario,
    roles_de_usuario,
    tiene_permiso,
)
from .services import glossary


def create_app(config_object: type | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object or Config)

    cartopy_data = os.environ.get("CARTOPY_DATA_DIR")
    if cartopy_data:
        try:
            import cartopy

            cartopy.config["data_dir"] = cartopy_data
        except Exception:
            app.logger.warning(
                "No se pudo configurar CARTOPY_DATA_DIR", exc_info=True
            )

    try:
        validar_manifiesto()
    except ManifestError as exc:
        app.logger.error("Manifiesto de fuentes inválido: %s", exc)
        raise

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Importar los modelos antes de crear tablas (registra los mapeos).
    from . import models  # noqa: F401
    from .blueprints.admin import admin_bp
    from .blueprints.agencies import agencies_bp
    from .blueprints.auth import auth_bp
    from .blueprints.ayuda import ayuda_bp
    from .blueprints.dashboard import dashboard_bp
    from .blueprints.health import health_bp
    from .blueprints.jobs import jobs_bp
    from .blueprints.panels import panels_bp
    from .blueprints.results import results_bp
    from .blueprints.revisiones import revisiones_bp
    from .blueprints.solicitudes import solicitudes_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(ayuda_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(health_bp)
    app.register_blueprint(jobs_bp)
    app.register_blueprint(panels_bp)
    app.register_blueprint(results_bp)
    app.register_blueprint(revisiones_bp)
    app.register_blueprint(solicitudes_bp)
    app.register_blueprint(agencies_bp)
    app.register_blueprint(admin_bp)

    from .cli import register_cli

    register_cli(app)

    @app.context_processor
    def _contexto_permisos():
        from .services import review

        alertas_revision = (
            review.alertas_perfil(current_user)
            if current_user.is_authenticated
            else []
        )
        return {
            "puede": lambda permiso: tiene_permiso(current_user, permiso),
            "etiqueta_rol": etiqueta_rol,
            "etiqueta_roles": etiqueta_roles,
            "etiquetas_usuario": etiquetas_usuario,
            "roles_usuario": roles_de_usuario,
            "definicion_glosario": glossary.definicion,
            "alertas_revision_global": alertas_revision,
        }

    @app.before_request
    def _sesion_activa():
        """Cierra la sesión si la cuenta fue desactivada."""
        if request.endpoint == "static" or request.path.startswith("/static/"):
            return None
        if current_user.is_authenticated and not current_user.active:
            logout_user()
            flash(
                "Su cuenta fue desactivada. Contacte al administrador.",
                "warning",
            )
            return redirect(url_for("auth.login"))
        return None

    from .services import formatting
    from .services.links import url_catalogo_dia

    app.jinja_env.globals["url_catalogo_dia"] = url_catalogo_dia
    app.jinja_env.filters["patron_texto"] = formatting.patron_texto
    app.jinja_env.filters["patron_corto"] = formatting.patron_corto
    app.jinja_env.filters["patron_descripcion"] = formatting.descripcion_patron
    app.jinja_env.filters["tipo_indicio_texto"] = formatting.tipo_indicio_texto
    app.jinja_env.filters["tipos_indicio_texto"] = formatting.tipos_indicio_texto

    @app.errorhandler(404)
    def no_encontrado(error):  # pragma: no cover - plantilla simple
        return render_template("errors/404.html"), 404

    @app.errorhandler(403)
    def acceso_denegado(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(500)
    def error_interno(error):  # pragma: no cover
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.errorhandler(413)
    def archivo_demasiado_grande(error):
        return render_template("errors/413.html"), 413

    return app
