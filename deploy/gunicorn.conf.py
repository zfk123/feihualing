# Gunicorn 配置：Flask-SocketIO + gevent 单进程部署
# 启动（在 backend 目录）：
#   gunicorn -c ../deploy/gunicorn.conf.py run:app
#
# 注意：必须使用 gevent worker（Flask-SocketIO 的异步模式 SOCKETIO_ASYNC_MODE=gevent），
# 且 workers 保持 1（user_sids、分段锁、sweeper 均为单进程假设，SQLite 亦为单写者）。
# 多进程时需要 Redis message_queue 等改造，详见 docs/DEPLOYMENT.md / docs/ARCHITECTURE.md §9。

import os

bind = os.environ.get("GUNICORN_BIND", "127.0.0.1:5000")
workers = 1
worker_class = "gevent"
worker_connections = 1000
timeout = 120
graceful_timeout = 30
keepalive = 5

accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info").lower()
capture_output = True
