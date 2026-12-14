import os
import re
import logging
import datetime
import secrets as _secrets
from logging.handlers import RotatingFileHandler

from flask import (
    Flask,
    url_for,
    request,
    session,
    abort,
    render_template,
    jsonify,
    send_from_directory,
)
from flask_compress import Compress
from flask_wtf.csrf import CSRFProtect, generate_csrf, CSRFError
from werkzeug.routing import BuildError

from presets_api import bp_presets
from app import hosting
from app.backup_settings import bind_backup_settings_runtime_app
from app.db import DATABASE, close_db_connection, get_db_connection
from app.oauth_log_filter import install_oauth_query_redaction_filter
from app.presentation import format_semester_label
from app.root_admin import DEFAULT_ROOT_ADMIN_EMAIL
from app.status_presentation import (
    deadline_tone,
    request_status_display,
    status_label,
    status_tone,
)
from app.versioning.request_history import HistoricalRequestAuthorityError
from app.views.aluno import bp_aluno
from app.views.admin import register_legacy_blueprint
from app.views.admin.atividades import bp_admin_atividades
from app.views.admin.configuracoes import bp_admin_configuracoes
from app.views.admin.requisicoes import bp_admin_requisicoes
from app.views.admin.versioning import bp_admin_versioning
from app.views.admin.matrizes import bp_admin_matrizes
from app.views.admin.alunos_turmas_cursos import bp_admin_alunos_turmas_cursos
from app.views.admin.banco_dados import bp_admin_banco_dados
from app.views.admin.acesso import bp_admin_acesso
from app.views.admin.arquivos import bp_admin_arquivos
from app.views.admin.alertas import bp_admin_alertas
from app.views.admin.reportes import bp_admin_reportes
from app.views.admin.dashboard import bp_admin_dashboard
from app.views.admin.meus_dados import bp_admin_meus_dados
from app.views.admin.demo import bp_admin_demo
from app.views import core as core_views
from app.views import passwords as password_views
from app.views.files import uploaded_file
from app.views.comprovantes import bp_comprovantes
from app.views.images import bp_images
from app.session_auth import enforce_session_auth_version


# A hosted process points the one setting `main` reads before the factory runs
# (its log directory) at scratch, so importing the application writes nothing
# else.  No-op unless SGAA_RUNTIME=hosted.
hosting.apply_hosted_defaults()

# Singleton CSRF instance for templates / view exemptions
csrf = CSRFProtect()

# UT-17: dedicated "main"-channel logger for the composition-local health
# check (supervisor-authorized lexical adaptation; no config change).
health_logger = logging.getLogger("main")


def _is_truthy(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _resolve_app_env() -> str:
    raw = (
        os.getenv("APP_ENV")
        or os.getenv("FLASK_ENV")
        or "development"
    ).strip().lower()
    if raw in {"prod", "production"}:
        return "production"
    if raw in {"test", "testing"}:
        return "testing"
    return "development"


def _resolve_secret_key(env: str) -> str:
    raw = os.getenv("APP_SECRET_KEY") or os.getenv("FLASK_SECRET_KEY")
    forbidden = {"ej_atividades_complementares_2025", "change-me", "secret", "test"}
    if raw and raw.strip() and raw.strip() not in forbidden and len(raw.strip()) >= 24:
        return raw.strip()
    if env == "production":
        raise RuntimeError(
            "APP_SECRET_KEY ausente, fraca ou usando o valor padrão público. "
            "Defina uma chave aleatória de pelo menos 32 caracteres antes de subir em produção. "
            "Sugestão: python -c \"import secrets;print(secrets.token_urlsafe(48))\""
        )
    # dev/testing: gera chave efêmera (sessões não persistem entre reinícios)
    return _secrets.token_urlsafe(48)


def _validate_production_runtime_settings(*, hosted: bool = False) -> None:
    debug_requested = _is_truthy(os.getenv("FLASK_DEBUG", "0")) or _is_truthy(
        os.getenv("DEBUG", "0")
    )
    if debug_requested:
        raise RuntimeError(
            "APP_ENV=production exige DEBUG=False e FLASK_DEBUG=0."
        )

    from app.services.token_encryption import (
        TokenEncryptionConfigError,
        validate_token_encryption_configuration,
    )
    from services.oauth_config import OAuthConfigError, get_public_base_url

    try:
        get_public_base_url()
    except OAuthConfigError as exc:
        if hosted:
            # `from None`: the chained error quotes the configured address, userinfo and all.
            raise hosting.single(hosting.HOSTED_PUBLIC_URL_INVALID, "APP_PUBLIC_BASE_URL") from None
        raise RuntimeError(str(exc)) from exc

    try:
        validate_token_encryption_configuration(env="production")
    except TokenEncryptionConfigError as exc:
        if hosted:
            raise hosting.single(hosting.HOSTED_TOKEN_KEY_REQUIRED, "TOKEN_ENCRYPTION_KEY") from None
        raise RuntimeError(str(exc)) from exc


def create_app(
    *,
    register_presets_blueprint: bool = True,
    register_aluno_blueprint: bool = True,
    register_admin_atividades_blueprint: bool = True,
    register_admin_configuracoes_blueprint: bool = True,
    register_admin_versioning_blueprint: bool = True,
    register_admin_requisicoes_blueprint: bool = True,
    register_admin_matrizes_blueprint: bool = True,
    register_admin_alunos_turmas_cursos_blueprint: bool = True,
    register_admin_banco_dados_blueprint: bool = True,
    register_admin_acesso_blueprint: bool = True,
    register_admin_arquivos_blueprint: bool = True,
    register_admin_alertas_blueprint: bool = True,
    register_admin_reportes_blueprint: bool = True,
    register_admin_dashboard_blueprint: bool = True,
    register_admin_meus_dados_blueprint: bool = True,
    register_admin_demo_blueprint: bool = True,
) -> Flask:
    """Cria a app Flask com bootstrap canônico e configurações de segurança.

    Em produção, APP_SECRET_KEY é obrigatório, cookies são marcados como Secure
    por padrão e cabeçalhos de segurança (CSP, HSTS, etc.) são ativados.
    """
    env = _resolve_app_env()
    is_production = env == "production"
    # Hosted contract (app.hosting): declared, never inferred; refuses before
    # anything is built, so a misconfigured host fails at start, not at request.
    hosted = hosting.require_declared_runtime()
    if hosted:
        hosting.require_ready(production=is_production)

    app_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(app_dir)
    templates_dir = os.path.join(project_root, "templates")
    static_dir = os.path.join(project_root, "static")

    app = Flask(__name__, template_folder=templates_dir, static_folder=static_dir)
    app.config["APP_ENV"] = env
    app.config["IS_PRODUCTION"] = is_production
    if hosted:
        # The pre-opening admission gate is the FIRST before_request: while admission is
        # ``operator`` nothing else -- CSRF, session hooks, views, the database -- runs for
        # a request without the operator credential (app.web.admission_gate).
        from app.web import admission_gate

        admission_gate.install(app)

    # ----- Segurança / sessão -----
    # A hosted process has many instances: an ephemeral per-instance key would
    # invalidate every session on the next cold start, so it is as strict as production.
    try:
        app.secret_key = _resolve_secret_key("production" if hosted else env)
    except RuntimeError as exc:
        if hosted:
            raise hosting.single(hosting.HOSTED_SECRET_KEY_REQUIRED, "APP_SECRET_KEY") from None
        raise
    app.config["SECRET_KEY"] = app.secret_key
    if is_production:
        _validate_production_runtime_settings(hosted=hosted)

    # Hosted: the only writable place is scratch, created by whoever writes first.
    local_root = hosting.scratch_root() if hosted else project_root
    documentos_alunos_folder = (os.getenv("APP_DOCUMENTOS_ALUNOS_FOLDER") or "").strip()
    if not documentos_alunos_folder:
        documentos_alunos_folder = os.path.join(local_root, "documentos_alunos")

    upload_folder = (os.getenv("APP_UPLOAD_FOLDER") or "").strip()
    if not upload_folder:
        upload_folder = os.path.join(local_root, "uploads")
    app.config["UPLOAD_FOLDER"] = upload_folder
    app.config["DOCUMENTOS_ALUNOS_FOLDER"] = os.path.abspath(documentos_alunos_folder)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB
    app.config["BACKUP_RESTORE_MAX_CONTENT_LENGTH"] = int(
        os.getenv("APP_BACKUP_RESTORE_MAX_CONTENT_LENGTH", str(128 * 1024 * 1024))
    )

    # Caminho robusto do banco, resolvido canonicamente por app.db, e
    # diretórios/config de backup local/nuvem (UT-2: dono único).
    app.config["DATABASE_PATH"] = DATABASE
    app.config["LOCAL_BACKUP_DIR"] = os.getenv(
        "APP_LOCAL_BACKUP_DIR",
        os.path.join(project_root, "backups", "local"),
    )
    app.config["CLOUD_BACKUP_DIR"] = os.getenv(
        "APP_CLOUD_BACKUP_DIR",
        os.path.join(project_root, "backups", "cloud_sync"),
    )
    app.config["CLOUD_SYNC_INTERVAL_SECONDS"] = int(
        os.getenv("APP_CLOUD_SYNC_INTERVAL_SECONDS", "600")
    )
    app.config["EXTERNAL_BACKUP_URL"] = os.getenv("APP_EXTERNAL_BACKUP_URL", "")
    app.config["EXTERNAL_BACKUP_TOKEN"] = os.getenv("APP_EXTERNAL_BACKUP_TOKEN", "")
    app.config["EXTERNAL_BACKUP_ENABLED"] = os.getenv(
        "APP_EXTERNAL_BACKUP_ENABLED", "0"
    ) in ("1", "true", "True")
    bind_backup_settings_runtime_app(app)

    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = os.getenv("SESSION_SAMESITE", "Lax")
    # Cookie Secure: forçado True em produção; configurável fora de produção
    secure_env = os.getenv("SESSION_COOKIE_SECURE")
    if is_production:
        app.config["SESSION_COOKIE_SECURE"] = True
    else:
        app.config["SESSION_COOKIE_SECURE"] = _is_truthy(secure_env)

    # Sessão padrão mais curta em produção (8h). Lembrar-me persiste por mais tempo.
    default_lifetime_hours = 8 if is_production else 24
    lifetime_hours = int(os.getenv("SESSION_LIFETIME_HOURS", str(default_lifetime_hours)))
    app.config["PERMANENT_SESSION_LIFETIME"] = datetime.timedelta(hours=max(1, lifetime_hours))

    # Confiar em cabeçalho X-Forwarded-For somente quando explícito (atrás de proxy reverso)
    app.config["TRUST_PROXY_XFF"] = _is_truthy(os.getenv(hosting.PROXY_TRUST_ENV, "0"))

    # Rate limit de login
    app.config["LOGIN_MAX_ATTEMPTS"] = int(os.getenv("LOGIN_MAX_ATTEMPTS", "10"))
    app.config["LOGIN_WINDOW_SECONDS"] = int(os.getenv("LOGIN_WINDOW_SECONDS", "600"))
    app.config["LOGIN_ACCOUNT_MAX_ATTEMPTS"] = int(os.getenv("LOGIN_ACCOUNT_MAX_ATTEMPTS", "8"))
    app.config["PASSWORD_RESET_MAX_ATTEMPTS"] = int(
        os.getenv("PASSWORD_RESET_MAX_ATTEMPTS", "10")
    )
    app.config["PASSWORD_RESET_WINDOW_SECONDS"] = int(
        os.getenv("PASSWORD_RESET_WINDOW_SECONDS", "600")
    )
    app.config["PASSWORD_RESET_ACCOUNT_MAX_ATTEMPTS"] = int(
        os.getenv("PASSWORD_RESET_ACCOUNT_MAX_ATTEMPTS", "5")
    )

    # Bootstrap do admin padrão somente quando o ambiente permitir.
    # Em produção, exige APP_BOOTSTRAP_ADMIN_PASSWORD definido (ou recusa-se a semear).
    bootstrap_default_admin = os.getenv("APP_BOOTSTRAP_DEFAULT_ADMIN")
    if bootstrap_default_admin is None:
        app.config["BOOTSTRAP_DEFAULT_ADMIN"] = not is_production
    else:
        app.config["BOOTSTRAP_DEFAULT_ADMIN"] = _is_truthy(bootstrap_default_admin)
    # Uma instalacao nova nunca mais cria o endereco placeholder historico: o
    # padrao e o endereco real do administrador raiz (app/root_admin.py), que e
    # tambem a identidade usada pela via de recuperacao.
    app.config["BOOTSTRAP_ADMIN_EMAIL"] = (
        os.getenv("APP_BOOTSTRAP_ADMIN_EMAIL", DEFAULT_ROOT_ADMIN_EMAIL).strip().lower()
    )
    app.config["BOOTSTRAP_ADMIN_PASSWORD"] = os.getenv(
        "APP_BOOTSTRAP_ADMIN_PASSWORD", "" if is_production else "admin123"
    )

    if not hosted:
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
        os.makedirs(app.config["DOCUMENTOS_ALUNOS_FOLDER"], exist_ok=True)

    # Compressão HTTP
    Compress(app)

    # ----- CSRF -----
    # Em testes, o CSRF é desabilitado para preservar a infra existente.
    app.config["WTF_CSRF_ENABLED"] = env != "testing" and not _is_truthy(
        os.getenv("DISABLE_CSRF", "0")
    )
    # Mantém o token CSRF valido enquanto a sessao estiver viva. Anteriormente
    # WTF_CSRF_TIME_LIMIT era 7200s (2h) - menor que PERMANENT_SESSION_LIFETIME
    # (8h em producao, 24h fora). Isso fazia tokens expirarem antes da sessao e
    # gerava 400 "A pagina ficou desatualizada" quando o usuario deixava a tela
    # aberta. O default agora acompanha a vida da sessao; CSRF_TIME_LIMIT no env
    # continua sobrescrevendo se um operador quiser endurecer.
    _default_csrf_time_limit = int(
        app.config["PERMANENT_SESSION_LIFETIME"].total_seconds()
    )
    app.config["WTF_CSRF_TIME_LIMIT"] = int(
        os.getenv("CSRF_TIME_LIMIT", str(_default_csrf_time_limit))
    )
    app.config["WTF_CSRF_SSL_STRICT"] = is_production
    csrf.init_app(app)

    # ----- Templates -----
    app.config["TEMPLATES_AUTO_RELOAD"] = not is_production
    try:
        app.jinja_env.auto_reload = not is_production
    except Exception:
        pass
    try:
        app.jinja_loader.searchpath = [templates_dir]
    except Exception:
        pass

    # Disponibiliza csrf_token() globalmente nos templates
    app.jinja_env.globals["csrf_token"] = generate_csrf

    def route_url(*endpoints, **values):
        last_error = None
        for endpoint in endpoints:
            if not endpoint:
                continue
            try:
                return url_for(endpoint, **values)
            except BuildError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        raise RuntimeError("route_url requires at least one endpoint name")

    app.add_template_global(route_url, name="route_url")

    # Mapeamento autoritativo status de dominio -> tom semantico do Design
    # System. Owner unico: app/status_presentation.py. Templates nao devem
    # reimplementar a escada de status localmente.
    app.add_template_global(status_tone, name="status_tone")
    app.add_template_global(status_label, name="status_label")
    app.add_template_global(request_status_display, name="request_status_display")
    app.add_template_global(deadline_tone, name="deadline_tone")
    app.add_template_filter(format_semester_label, name="semestre_label")

    # ----- Blueprints / rotas core -----
    if register_presets_blueprint:
        app.register_blueprint(bp_presets)
    if register_aluno_blueprint:
        app.register_blueprint(bp_aluno)
    app.register_blueprint(bp_comprovantes)
    app.register_blueprint(bp_images)
    core_specs = [
        ("/", "index", core_views.index, ["GET"]),
        ("/login", "login", core_views.login, ["GET", "POST"]),
        ("/logout", "logout", core_views.logout, ["GET", "POST"]),
        (
            "/esqueci-minha-senha",
            "forgot_password",
            password_views.forgot_password,
            ["GET", "POST"],
        ),
        (
            "/redefinir-senha",
            "reset_password",
            password_views.reset_password,
            ["GET", "POST"],
        ),
        (
            "/primeiro-acesso",
            "first_access",
            password_views.first_access,
            ["GET", "POST"],
        ),
    ]
    for rule, endpoint, view_func, methods in core_specs:
        if endpoint in app.view_functions:
            continue
        app.add_url_rule(rule, endpoint=endpoint, view_func=view_func, methods=methods)
    if register_admin_atividades_blueprint:
        register_legacy_blueprint(app, bp_admin_atividades)
    if register_admin_configuracoes_blueprint:
        register_legacy_blueprint(app, bp_admin_configuracoes)
    if register_admin_versioning_blueprint:
        register_legacy_blueprint(app, bp_admin_versioning)
    if register_admin_requisicoes_blueprint:
        register_legacy_blueprint(app, bp_admin_requisicoes)
    if register_admin_matrizes_blueprint:
        register_legacy_blueprint(app, bp_admin_matrizes)
    if register_admin_alunos_turmas_cursos_blueprint:
        register_legacy_blueprint(app, bp_admin_alunos_turmas_cursos)
    if register_admin_banco_dados_blueprint:
        register_legacy_blueprint(app, bp_admin_banco_dados)
    if register_admin_acesso_blueprint:
        register_legacy_blueprint(app, bp_admin_acesso)
    if register_admin_arquivos_blueprint:
        register_legacy_blueprint(app, bp_admin_arquivos)
    if register_admin_alertas_blueprint:
        register_legacy_blueprint(app, bp_admin_alertas)
    if register_admin_reportes_blueprint:
        register_legacy_blueprint(app, bp_admin_reportes)
    if register_admin_dashboard_blueprint:
        register_legacy_blueprint(app, bp_admin_dashboard)
    if register_admin_meus_dados_blueprint:
        register_legacy_blueprint(app, bp_admin_meus_dados)
    if register_admin_demo_blueprint:
        register_legacy_blueprint(app, bp_admin_demo)

    # Login é o único POST público; usa rate limiting próprio. Exempta CSRF
    # (sessão ainda não está estabelecida no primeiro POST de novo usuário).
    try:
        csrf.exempt(core_views.login)
    except Exception:
        pass

    # Endpoint somente-leitura para refrescar o token CSRF a partir do JS sem
    # recarregar a pagina. Usado pelo csrf-shim.js para evitar tokens stale
    # (causa do 400 "A pagina ficou desatualizada"). Requer sessao autenticada
    # para nao expor tokens a anonimos. Como e GET puro, dispensa CSRF.
    def _csrf_token_endpoint():
        if not session.get("user_id"):
            return jsonify({"error": "unauthorized"}), 401
        token = generate_csrf()
        response = jsonify({"csrf_token": token})
        # Tokens nao devem ser cacheados; cada chamada deve ir ao servidor.
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
        return response

    if "csrf_token_refresh" not in app.view_functions:
        app.add_url_rule(
            "/csrf-token",
            endpoint="csrf_token_refresh",
            view_func=_csrf_token_endpoint,
            methods=["GET"],
        )

    # ----- Infra routes (UT-17: composition-local, like /csrf-token) -----
    def health():
        try:
            conn = get_db_connection()
            conn.execute("SELECT 1")
            if hosted:
                # Version skew between this code and the provisioned schema is a
                # deployment fault; surface it here, not as random query errors.
                from app.db_maintenance import get_schema_status

                get_schema_status(conn)
            return jsonify({"status": "ok"})
        except Exception:
            # Evita vazar detalhes internos (paths/driver) no payload público
            health_logger.exception("healthcheck falhou")
            return jsonify({"status": "error"}), 500

    if "health" not in app.view_functions:
        app.add_url_rule("/health", endpoint="health", view_func=health, methods=["GET"])

    def favicon():
        static_dir = os.path.join(app.root_path, "static")
        fav_path = os.path.join(static_dir, "favicon.ico")
        if os.path.exists(fav_path):
            return send_from_directory(static_dir, "favicon.ico")
        # evita quebrar se não existir
        return ("", 204)

    if "favicon" not in app.view_functions:
        app.add_url_rule(
            "/favicon.ico",
            endpoint="favicon",
            view_func=favicon,
            methods=["GET"],
        )

    if "uploaded_file" not in app.view_functions:
        app.add_url_rule(
            "/uploads/<path:filename>",
            endpoint="uploaded_file",
            view_func=uploaded_file,
            methods=["GET"],
        )

    app.before_request(enforce_session_auth_version)

    # ----- Logging -----
    install_oauth_query_redaction_filter()
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.INFO)
    log_fmt = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    def _attach_stream_handler(target=logger, *, platform_stream=False):
        # A file handler is a StreamHandler too.  Hosted, the console stream is
        # what the platform captures, so only a non-file handler counts there;
        # locally the historical rule (any stream handler) is kept.
        if not any(
            isinstance(handler, logging.StreamHandler)
            and not (platform_stream and isinstance(handler, logging.FileHandler))
            for handler in target.handlers
        ):
            sh = logging.StreamHandler()
            sh.setFormatter(log_fmt)
            target.addHandler(sh)

    if hosted:
        # Hosted logs go to the platform's stream capture, never only to a disk:
        # the "app" channel here and the "main" channel most modules log on.
        _attach_stream_handler(platform_stream=True)
        _attach_stream_handler(logging.getLogger("main"), platform_stream=True)
    else:
        try:
            logs_dir = (os.getenv("APP_LOG_DIR") or "").strip() or os.path.join(project_root, "logs")
            os.makedirs(logs_dir, exist_ok=True)
            log_path = os.path.join(logs_dir, "app.log")
            if not any(isinstance(handler, RotatingFileHandler) for handler in logger.handlers):
                rfh = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
                rfh.setFormatter(log_fmt)
                logger.addHandler(rfh)
        except Exception:
            _attach_stream_handler()

    try:
        app.teardown_appcontext(close_db_connection)
    except Exception:
        pass

    # ----- Cabeçalhos de segurança -----
    #
    # UI-B15 — this policy is deliberately narrow, and two console messages the
    # user reported are it working, not it failing:
    #
    #   * use.typekit.net fonts refused by font-src. SGAA references Adobe /
    #     Typekit nowhere -- no @font-face, no @import, no <link>, no library.
    #     The only font origins the app asks for are fonts.googleapis.com (the
    #     stylesheet) and fonts.gstatic.com (the files), both already allowed.
    #     The request therefore originates outside the application, and the
    #     directive is correctly refusing it. Do not add typekit here.
    #
    #   * https://unpkg.com/lucide.min.js.map refused by connect-src. That was
    #     DevTools following the sourceMappingURL comment at the end of the CDN
    #     Lucide bundle. Fixed at the source instead: the bundle is now served
    #     from 'self' without that comment, so the request no longer happens
    #     and https://unpkg.com could be dropped from script-src below. A
    #     source map is never a runtime dependency and never a reason to widen
    #     connect-src.
    # STORAGE S3-A: request documents upload from the browser straight to the
    # project's direct Storage origin (signed TUS).  It joins connect-src ONLY
    # when SUPABASE_URL is configured -- exactly that origin, never a wildcard.
    from app.storage.supabase_store import configured_storage_origin

    storage_origin = configured_storage_origin()
    storage_connect_src = f" {storage_origin}" if storage_origin else ""
    csp_default = (
        "default-src 'self'; "
        "img-src 'self' data: blob:; "
        "font-src 'self' data: https://fonts.gstatic.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "script-src 'self' 'unsafe-inline' https://apis.google.com https://accounts.google.com; "
        "frame-src 'self' https://accounts.google.com https://picker.googleapis.com https://docs.google.com; "
        "connect-src 'self' https://www.googleapis.com https://oauth2.googleapis.com https://accounts.google.com"
        f"{storage_connect_src}; "
        "frame-ancestors 'self'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )
    app.config["CONTENT_SECURITY_POLICY"] = os.getenv("CONTENT_SECURITY_POLICY", csp_default)

    _form_open_re = re.compile(rb"<form\b[^>]*\bmethod\s*=\s*[\"']?post[\"']?[^>]*>", re.IGNORECASE)
    _csrf_input_re = re.compile(rb"name\s*=\s*[\"']?csrf_token[\"']?", re.IGNORECASE)

    def _inject_csrf_into_html(body: bytes, token: str) -> bytes:
        token_bytes = token.encode("utf-8")
        injection = b'<input type="hidden" name="csrf_token" value="' + token_bytes + b'">'

        def _replace(match: "re.Match[bytes]") -> bytes:
            tag = match.group(0)
            # se a tag (ou alguma posição imediatamente após) já tem csrf, deixa
            # a verificação fina será feita por form completo abaixo via bypass.
            return tag + injection

        # Varredura em duas passadas: encontra <form>...</form> e só injeta se ausente
        out = bytearray()
        pos = 0
        # localiza pares <form> ... </form>
        open_iter = list(_form_open_re.finditer(body))
        if not open_iter:
            return body
        # mapeia cada <form ...> para próximo </form>
        cursor = 0
        idx = 0
        while idx < len(open_iter):
            m = open_iter[idx]
            start_open = m.start()
            end_open = m.end()
            # próximo </form>
            end_close = body.find(b"</form>", end_open)
            if end_close == -1:
                # form sem fechamento — copia restante
                out.extend(body[cursor:])
                cursor = len(body)
                break
            block = body[start_open:end_close]
            out.extend(body[cursor:start_open])
            if _csrf_input_re.search(block):
                out.extend(block)
            else:
                out.extend(body[start_open:end_open])
                out.extend(injection)
                out.extend(body[end_open:end_close])
            cursor = end_close
            idx += 1
        out.extend(body[cursor:])
        return bytes(out)

    @app.after_request
    def _apply_security_headers(response):
        # Cabeçalhos básicos
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "geolocation=(), microphone=(), camera=(), payment=(), usb=()",
        )
        if is_production:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        # CSP
        if app.config.get("CONTENT_SECURITY_POLICY"):
            response.headers.setdefault(
                "Content-Security-Policy", app.config["CONTENT_SECURITY_POLICY"]
            )
        # Para conteúdo HTML autenticado, evita cache em dispositivos compartilhados
        try:
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "text/html" in content_type and session.get("user_id"):
                response.headers.setdefault(
                    "Cache-Control", "no-store, no-cache, must-revalidate, private"
                )
                response.headers.setdefault("Pragma", "no-cache")
        except Exception:
            pass
        # Auto-injeta csrf_token em todo <form method="post"> em respostas HTML
        try:
            content_type = (response.headers.get("Content-Type") or "").lower()
            if (
                app.config.get("WTF_CSRF_ENABLED")
                and "text/html" in content_type
                and not response.direct_passthrough
                and response.status_code < 400
            ):
                body = response.get_data()
                if body and b"<form" in body.lower():
                    token = generate_csrf()
                    new_body = _inject_csrf_into_html(body, token)
                    if new_body is not body:
                        response.set_data(new_body)
                    # Também expõe token via meta para chamadas AJAX
                    if b"<meta name=\"csrf-token\"" not in body and b"<head" in body.lower():
                        head_idx_lower = body.lower().find(b"<head")
                        head_close = body.find(b">", head_idx_lower)
                        if head_close != -1:
                            updated = response.get_data()
                            insert_at = head_close + 1
                            meta = (
                                b'<meta name="csrf-token" content="'
                                + token.encode("utf-8")
                                + b'">'
                            )
                            response.set_data(updated[:insert_at] + meta + updated[insert_at:])
        except Exception:
            # Nunca falhar o request por causa do enriquecimento de cabeçalhos
            pass
        return response

    @app.errorhandler(HistoricalRequestAuthorityError)
    def _handle_historical_request_authority_error(error):
        logger.error(
            "Historical request authority unavailable request_id=%s reason=%s",
            error.request_id,
            error.reason,
        )
        return "Registro da solicitação presente, mas leitura indisponível.", 409

    @app.errorhandler(CSRFError)
    def _handle_csrf_error(error):
        # Loga com diagnostico detalhado: motivo do CSRFError (token missing,
        # invalid, expired, session mismatch), path, metodo, referrer e quem
        # estava logado. Sem esses campos, diagnosticar 400 em producao e
        # adivinhacao. NUNCA loga o token em si.
        try:
            logger.warning(
                "CSRFError method=%s path=%s description=%r referrer=%r "
                "user_id=%r user_type=%r ua=%r",
                request.method,
                request.path,
                getattr(error, "description", None),
                request.referrer,
                session.get("user_id"),
                session.get("user_type"),
                (request.headers.get("User-Agent") or "")[:160],
            )
        except Exception:
            pass
        try:
            return render_template(
                "400.html",
                mensagem=(
                    "A página ficou desatualizada ou sua sessão expirou. "
                    "Volte para a tela anterior, recarregue a página e tente novamente."
                ),
            ), 400
        except Exception:
            return ("Sessão CSRF inválida. Recarregue a página.", 400)

    return app
