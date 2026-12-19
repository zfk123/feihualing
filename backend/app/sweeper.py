"""后台超时扫描器（sweeper）：每 ~0.5s 结算到期对局并广播，
并按配置周期清理长时间不活跃且无关联记录的机器人账号。

只是体验优化：正确性由每个游戏动作的惰性超时检查保证（定时器延迟也不影响判定）。
在应用工厂末尾按 SWEEPER_ENABLED 启动，因此 gunicorn 导入 WSGI app 时同样生效。
"""
import logging
import threading
import time

logger = logging.getLogger(__name__)

_started_apps = set()


def start_sweeper(application) -> None:
    if not application.config.get("SWEEPER_ENABLED", True):
        return
    key = id(application)
    if key in _started_apps:
        return
    _started_apps.add(key)

    interval = float(application.config.get("SWEEPER_INTERVAL_SECONDS", 0.5))
    bot_cleanup_enabled = bool(application.config.get("BOT_CLEANUP_ENABLED", True))
    bot_cleanup_interval = max(
        1.0, float(application.config.get("BOT_CLEANUP_INTERVAL_SECONDS", 3600))
    )

    def loop() -> None:
        from app.extensions import db
        from app.services import bot_service, game_service

        last_bot_cleanup = None
        with application.app_context():
            while True:
                try:
                    settled = game_service.sweep_expired()
                    if settled:
                        logger.info("sweeper 结算超时对局 %s 局", settled)
                except Exception:  # noqa: BLE001
                    logger.exception("sweeper tick 失败")
                try:
                    if bot_cleanup_enabled:
                        now = time.monotonic()
                        if (last_bot_cleanup is None
                                or now - last_bot_cleanup >= bot_cleanup_interval):
                            last_bot_cleanup = now
                            removed = bot_service.cleanup_inactive_bots()
                            if removed:
                                logger.info("已清理不活跃机器人账号 %s 个", removed)
                except Exception:  # noqa: BLE001
                    logger.exception("机器人账号清理失败")
                finally:
                    db.session.remove()
                threading.Event().wait(interval)

    thread = threading.Thread(target=loop, name="game-sweeper", daemon=True)
    thread.start()
    logger.info(
        "超时扫描器已启动（间隔 %.2fs，机器人清理间隔 %.0fs）",
        interval, bot_cleanup_interval if bot_cleanup_enabled else 0,
    )
