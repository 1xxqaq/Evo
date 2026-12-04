-- 2026-12-04 安全修复：线上已经有的数据库 evo-account 要加的（新建的直接用 schema.sql，里面已经有了）。
-- 只加表、加索引，不动已有的数据；跑两次也没事（IF NOT EXISTS）。要在部署新的 worker.js 之前跑：
--   cd server/account && wrangler d1 execute evo-account --remote --file migrations/001_security.sql

-- 输错验证码的记录：一个邮箱 24 小时里一共输错 20 次就先锁着（worker.js 的 FAILS_PER_DAY、lockedUntil）
CREATE TABLE IF NOT EXISTS code_fails (
  email TEXT NOT NULL,
  at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS code_fails_email ON code_fails (email, at);

-- 所有邮箱加起来 1 小时、一天发了几封（worker.js 的 GLOBAL_PER_HOUR、GLOBAL_PER_DAY）
CREATE INDEX IF NOT EXISTS code_sends_at ON code_sends (at);
