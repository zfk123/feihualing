"""个人统计服务：口径见 docs/DATABASE.md §3。"""
from sqlalchemy import func

from app.extensions import db
from app.models import Game, GameMove, Mistake, User
from app.models.enums import GameStatus


def get_statistics(user: User) -> dict:
    finished = GameStatus.FINISHED.value
    wins = db.session.query(func.count(Game.id)).filter(
        Game.status == finished, Game.winner_id == user.id).scalar() or 0
    losses = db.session.query(func.count(Game.id)).filter(
        Game.status == finished, Game.loser_id == user.id).scalar() or 0
    total = int(wins) + int(losses)
    win_rate = round(wins / total, 4) if total else 0.0
    valid_submissions = db.session.query(func.count(GameMove.id)).filter(
        GameMove.player_id == user.id, GameMove.is_valid.is_(True)).scalar() or 0
    mistake_count = db.session.query(func.count(Mistake.id)).filter(
        Mistake.user_id == user.id).scalar() or 0
    return {
        "total_games": total,
        "wins": int(wins),
        "losses": int(losses),
        "win_rate": win_rate,
        "valid_submissions": int(valid_submissions),
        "mistake_count": int(mistake_count),
    }
