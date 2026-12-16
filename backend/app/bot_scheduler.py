"""机器人落子调度：延时后在后台执行（gevent/线程皆可；测试可关闭 BOT_AUTO_MOVE_ENABLED）。"""
import logging
import random
import threading

logger = logging.getLogger(__name__)


def schedule_bot_move(app, game_id: int, delay: float = None) -> None:
    if not app.config.get("BOT_AUTO_MOVE_ENABLED", True):
        return
    if delay is None:
        low, high = app.config.get("BOT_MOVE_DELAY_RANGE", (1.5, 4.0))
        delay = random.uniform(low, high)

    def run() -> None:
        from app.extensions import db
        from app.services import bot_service

        with app.app_context():
            try:
                bot_service.perform_bot_move(game_id)
            except Exception:  # noqa: BLE001
                logger.exception("机器人落子任务异常 game_id=%s", game_id)
            finally:
                db.session.remove()

    timer = threading.Timer(delay, run)
    timer.daemon = True
    timer.start()
