-- 2026-12-05 组队大厅：线上已经有的数据库 evo-account 要加的（新建的直接用 schema.sql，里面已经有了）。
-- 只加表，不动已有的数据；跑两次也没事（IF NOT EXISTS）。要在部署新的 worker.js 之前跑：
--   cd server/account && wrangler d1 execute evo-account --remote --file migrations/002_nickname.sql

-- 上次改昵称的时刻：昵称 30 天只能改一次（worker.js 的 NICK_WAIT_MS、changeNickname）
CREATE TABLE IF NOT EXISTS nick_changes (
  account_id TEXT PRIMARY KEY,
  at INTEGER NOT NULL
);
