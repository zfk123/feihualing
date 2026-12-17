"""room lifecycle: games.room_name snapshot, drop game_rooms FK, purge closed/finished rooms

Revision ID: c8a1f0d2e3b4
Revises: 4b36355cd1e0
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c8a1f0d2e3b4'
down_revision = '4b36355cd1e0'
branch_labels = None
depends_on = None


def upgrade():
    # 说明：SQLite 迁移连接在 migrations/env.py 中以关闭外键强制的模式建立，
    # 因此重建被 game_moves/mistakes 引用的 games 表、删除被引用的房间行均安全。
    # 对局保存房间名称快照：房间在结束/解散后即删除，历史记录不依赖 game_rooms
    op.add_column(
        "games",
        sa.Column("room_name", sa.String(length=30), nullable=False, server_default=""),
    )
    op.execute(
        "UPDATE games SET room_name = COALESCE("
        "(SELECT room_name FROM game_rooms WHERE game_rooms.id = games.room_id), '') "
        "WHERE room_name = ''"
    )

    # 去掉 games.room_id → game_rooms 外键（改为普通标识列）
    bind = op.get_bind()
    if bind.dialect.name == "mysql":
        # MySQL 未命名外键使用驱动自动命名，需先查询实际约束名
        fk_name = None
        for fk in sa.inspect(bind).get_foreign_keys("games"):
            if fk.get("referred_table") == "game_rooms" and "room_id" in (fk.get("constrained_columns") or []):
                fk_name = fk.get("name")
                break
        if fk_name:
            op.drop_constraint(fk_name, "games", type_="foreignkey")
    else:
        with op.batch_alter_table(
            "games",
            naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"},
        ) as batch_op:
            batch_op.drop_constraint("fk_games_room_id_game_rooms", type_="foreignkey")

    # 清理历史遗留的已结束/已关闭房间：大厅不再展示，也不再留存数据库
    op.execute(
        "DELETE FROM game_players WHERE room_id IN "
        "(SELECT id FROM game_rooms WHERE status IN ('CLOSED', 'FINISHED'))"
    )
    op.execute("DELETE FROM game_rooms WHERE status IN ('CLOSED', 'FINISHED')")


def downgrade():
    # 说明：已清理的已结束/已关闭房间记录与旧外键无法无损恢复（历史对局改用 room_name 快照），
    # 仅回滚新增列；games.room_id 保持为普通整数列。
    op.drop_column("games", "room_name")
