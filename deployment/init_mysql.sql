-- 飞花令 MySQL 初始化脚本（MySQL 8.0+）
-- 用法（使用具有建库/授权权限的账号，如 root）：
--   mysql -u root -p < deployment/init_mysql.sql
--
-- 生产环境请先修改下面的数据库名、账号与密码，并与 backend/.env 中的 DATABASE_URL 保持一致。

CREATE DATABASE IF NOT EXISTS `feihualing`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

-- 同时授权 localhost 与 127.0.0.1，兼容本机 TCP/IP 连接
CREATE USER IF NOT EXISTS 'feihualing'@'localhost' IDENTIFIED BY 'feihualing';
CREATE USER IF NOT EXISTS 'feihualing'@'127.0.0.1' IDENTIFIED BY 'feihualing';

GRANT ALL PRIVILEGES ON `feihualing`.* TO 'feihualing'@'localhost';
GRANT ALL PRIVILEGES ON `feihualing`.* TO 'feihualing'@'127.0.0.1';

FLUSH PRIVILEGES;
