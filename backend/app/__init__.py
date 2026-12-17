import logging
import os

from flask import Flask

from app.config import Config, engine_options_for_uri
from app.errors.handlers import register_error_handlers
from app.extensions import cors, db, jwt, migrate, socketio
from app.jwt_callbacks import register_jwt_callbacks


def create_app(config_object=None, config_overrides=None) -> Flask:
    application = Flask(__name__)
    application.config.from_object(Config)
    if config_object is not None:
        application.config.from_object(config_object)
    if config_overrides:
        application.config.update(config_overrides)
    # 数据库连接参数按最终 URI 方言生成（测试/迁移可覆盖为 SQLite，默认 MySQL）
    if not (config_overrides and "SQLALCHEMY_ENGINE_OPTIONS" in config_overrides):
        application.config["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options_for_uri(
            application.config["SQLALCHEMY_DATABASE_URI"]
        )

    application.json.ensure_ascii = False
    application.json.sort_keys = False

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    db.init_app(application)
    migrate.init_app(application, db)
    cors.init_app(application, resources={r"/api/*": {"origins": application.config["CORS_ORIGINS"]}})
    jwt.init_app(application)
    socketio.init_app(
        application,
        async_mode=application.config["SOCKETIO_ASYNC_MODE"],
        cors_allowed_origins=application.config["CORS_ORIGINS"],
    )

    register_jwt_callbacks(jwt)
    register_error_handlers(application)

    # 确保所有模型在 metadata 中注册（供 Flask-Migrate 识别）
    from app import models  # noqa: F401

    from app.routes.auth import auth_bp
    from app.routes.games import games_bp
    from app.routes.mistakes import mistakes_bp
    from app.routes.poems import poems_bp
    from app.routes.rooms import rooms_bp
    from app.routes.users import users_bp

    application.register_blueprint(auth_bp)
    application.register_blueprint(poems_bp)
    application.register_blueprint(rooms_bp)
    application.register_blueprint(games_bp)
    application.register_blueprint(mistakes_bp)
    application.register_blueprint(users_bp)

    from app.socket_events import register_socket_events
    register_socket_events()

    from app.sweeper import start_sweeper
    start_sweeper(application)

    return application
