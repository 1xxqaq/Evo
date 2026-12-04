-- 2026-12-04：线上已有的 evo-community 加「非官方」（网友启动项）的两张表，再放进反馈版 #94 提的、核实下来游戏里搜不到的 4 条
-- （用户定的：真的进正式清单，假的放进非官方栏让大家投票）。能重复执行（表已有不重建，那 4 条已有不再放）。
-- 执行一次：cd server/community && wrangler d1 execute evo-community --remote --file migrate_tips.sql
-- 表的说明见 schema.sql（新建的库直接执行 schema.sql 就有这两张表，不用执行这个）

CREATE TABLE IF NOT EXISTS tips (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id TEXT NOT NULL,
  args TEXT NOT NULL,
  effect TEXT NOT NULL,
  review TEXT NOT NULL DEFAULT 'pending',
  up INTEGER NOT NULL DEFAULT 0,
  down INTEGER NOT NULL DEFAULT 0,
  hidden INTEGER NOT NULL DEFAULT 0,
  shown INTEGER NOT NULL DEFAULT 0,
  evo_version TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS tips_account ON tips (account_id);
CREATE INDEX IF NOT EXISTS tips_review ON tips (review);

CREATE TABLE IF NOT EXISTS tip_votes (
  tip_id INTEGER NOT NULL,
  account_id TEXT NOT NULL,
  value INTEGER NOT NULL,
  at INTEGER NOT NULL,
  PRIMARY KEY (tip_id, account_id)
);
CREATE INDEX IF NOT EXISTS tip_votes_account ON tip_votes (account_id);

-- 反馈版 #94（0.8.1，2026-12-03）的 4 条，效果说明照他写的（只整理了标点）。时间写 2026-12-04 00:00 北京时间
INSERT INTO tips (account_id, args, effect, review, evo_version, created_at, updated_at)
  SELECT 'evo', '-threads 12', '多线程优化（16 核 CPU 推荐 12~16）', 'approved', '0.8.1', 1796313600000, 1796313600000
  WHERE NOT EXISTS (SELECT 1 FROM tips WHERE args = '-threads 12');
INSERT INTO tips (account_id, args, effect, review, evo_version, created_at, updated_at)
  SELECT 'evo', '-preload', '预加载资源，减少卡顿', 'approved', '0.8.1', 1796313600000, 1796313600000
  WHERE NOT EXISTS (SELECT 1 FROM tips WHERE args = '-preload');
INSERT INTO tips (account_id, args, effect, review, evo_version, created_at, updated_at)
  SELECT 'evo', '-maxthreads 6', '防止 CPU 满载卡屏', 'approved', '0.8.1', 1796313600000, 1796313600000
  WHERE NOT EXISTS (SELECT 1 FROM tips WHERE args = '-maxthreads 6');
INSERT INTO tips (account_id, args, effect, review, evo_version, created_at, updated_at)
  SELECT 'evo', '+m_rawinput 1', '鼠标原始输入，降低延迟', 'approved', '0.8.1', 1796313600000, 1796313600000
  WHERE NOT EXISTS (SELECT 1 FROM tips WHERE args = '+m_rawinput 1');
