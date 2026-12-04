-- 启动项方案分享（server/community，2026-12-02 用户定的，见 community.js 开头）的 D1 数据库 evo-community。
-- 新建的库执行一次：wrangler d1 execute evo-community --remote --file schema.sql

-- 玩家分享的启动项方案。items 是按白名单整理过的 JSON：[{id, values, args}]（args 是填好数字的参数，清单以后改了也照样显示）；
-- command 是拼好的一整行。name 是玩家写的方案名（可以空），先审后发：name_state 是 none（没写）/ pending（等后台审）/
-- approved（通过，公开显示）/ rejected（没通过，照样显示自动起的名字）。signed：署名（显示昵称）还是匿名。
-- up / down 是赞、踩的人数（每次投票按 votes 重新数）。hidden：后台藏的；shown：后台放出来的（踩比赞多 HIDE_MARGIN 个也不自动藏）
CREATE TABLE IF NOT EXISTS presets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id TEXT NOT NULL,
  signed INTEGER NOT NULL DEFAULT 0,
  name TEXT NOT NULL DEFAULT '',
  name_state TEXT NOT NULL DEFAULT 'none',
  items TEXT NOT NULL,
  command TEXT NOT NULL,
  up INTEGER NOT NULL DEFAULT 0,
  down INTEGER NOT NULL DEFAULT 0,
  hidden INTEGER NOT NULL DEFAULT 0,
  shown INTEGER NOT NULL DEFAULT 0,
  evo_version TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS presets_account ON presets (account_id);
CREATE INDEX IF NOT EXISTS presets_created ON presets (created_at);
CREATE INDEX IF NOT EXISTS presets_name_state ON presets (name_state);

-- 赞（1）、踩（-1）：一个账户对一份方案只有一行，改了就换掉，取消就删掉。只在服务器上，不公开谁投了什么
CREATE TABLE IF NOT EXISTS votes (
  preset_id INTEGER NOT NULL,
  account_id TEXT NOT NULL,
  value INTEGER NOT NULL,
  at INTEGER NOT NULL,
  PRIMARY KEY (preset_id, account_id)
);
CREATE INDEX IF NOT EXISTS votes_account ON votes (account_id);

-- 分享过方案的人：昵称（每次分享、打开"我的"时跟着账户服务器更新；不存邮箱）、昵称能不能公开（name_block，空 = 能），
-- 后台的拉黑（banned：不能再分享，分享过的都不显示）、藏昵称（name_hidden：署名的也显示成匿名）
CREATE TABLE IF NOT EXISTS authors (
  account_id TEXT PRIMARY KEY,
  nickname TEXT NOT NULL DEFAULT '',
  name_block TEXT NOT NULL DEFAULT '',
  banned INTEGER NOT NULL DEFAULT 0,
  name_hidden INTEGER NOT NULL DEFAULT 0,
  first_at INTEGER NOT NULL,
  last_at INTEGER NOT NULL
);

-- 非官方（网友启动项，2026-12-04 用户定的）：启动项页「非官方」栏里网友投稿的启动项。args 是启动项（只有英文字母、数字和 + - _ . =），
-- effect 是投稿的人写的效果说明。先审后发：review 是 pending（等后台审）/ approved（公开，大家投票）/ rejected（没通过）/
-- promoted（转正了：开发者核实过、加进了正式清单，非官方栏里收起来、不再投票）。不署名，公开的列表里没有作者。
-- account_id 是投稿的人；开发者放进去的（反馈版 #94 那几条）是 'evo'。up / down、hidden、shown 同 presets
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

-- 网友启动项的赞（1）、踩（-1）：同 votes
CREATE TABLE IF NOT EXISTS tip_votes (
  tip_id INTEGER NOT NULL,
  account_id TEXT NOT NULL,
  value INTEGER NOT NULL,
  at INTEGER NOT NULL,
  PRIMARY KEY (tip_id, account_id)
);
CREATE INDEX IF NOT EXISTS tip_votes_account ON tip_votes (account_id);
