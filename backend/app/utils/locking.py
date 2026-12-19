"""分段锁：按房间/对局 ID 串行化同资源的并发动作（减少竞争）。

正确性的最终保障是数据库事务内的条件 UPDATE（CAS）；此锁仅用于进程内串行化，
gevent monkey patch 后 threading.Lock 为协程安全锁。单进程假设见 ARCHITECTURE.md §9。
"""
import threading
from contextlib import contextmanager
from typing import Iterator

_LOCK_COUNT = 64
# 可重入锁：同一协程/线程内允许嵌套获取（如 submit 持有对局锁后再调用结算）
_LOCKS = [threading.RLock() for _ in range(_LOCK_COUNT)]


@contextmanager
def striped_lock(key: str) -> Iterator[None]:
    lock = _LOCKS[hash(key) % _LOCK_COUNT]
    lock.acquire()
    try:
        yield
    finally:
        lock.release()


def room_lock(room_id: int):
    return striped_lock(f"room:{room_id}")


def game_lock(game_id: int):
    return striped_lock(f"game:{game_id}")


def poem_catalog_lock():
    """诗词投稿/修改/删除串行化：保证关键词索引计数（line_count/is_playable）更新不丢失。"""
    return striped_lock("poem:catalog")


def bot_pool_lock():
    """机器人账号池串行化：分配/复用/清理机器人账号时避免同一账号重复入座。"""
    return striped_lock("bot:pool")


def room_alloc_lock():
    """房间号分配串行化：复用已释放的最小房间号时避免并发创建撞号。"""
    return striped_lock("room:alloc")
