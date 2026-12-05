-- 组队大厅 evo-squad 的表（D1 数据库 evo-squad，说明见 squad.js 开头和 docs/组队大厅.md）。时间都是毫秒（Date.now()）。
-- 第一次：wrangler d1 execute evo-squad --remote --file schema.sql（都是 IF NOT EXISTS，再跑一次不动已有的）
--
-- 玩家键 player：登录的是 "a:" + Evo 账户编号；匿名的是 "d:" + SHA-256(组队钥匙) 的前 32 位。不存邮箱、IP、钥匙原文。

-- 玩家：最后一次联系服务器的时间（车主掉线就取消现在就打的车）、评分和鸽子的汇总（只有登录的才有）、拉黑
CREATE TABLE IF NOT EXISTS players (
  player TEXT PRIMARY KEY,
  nickname TEXT NOT NULL DEFAULT '',     -- 登录的：Evo 账户的昵称（每次请求跟着账户服务器改）；匿名的空着
  name_block TEXT NOT NULL DEFAULT '',   -- 昵称能不能公开：空 = 能（同启动项分享的 nameBlock）
  seen_at INTEGER NOT NULL,
  cars_n INTEGER NOT NULL DEFAULT 0,     -- 参加过的车：发了车的，加上得了鸽子的那几次
  pigeons INTEGER NOT NULL DEFAULT 0,
  rating_sum INTEGER NOT NULL DEFAULT 0, -- 收到的评分（1 白 … 5 红）加起来，"没来"不算
  rating_n INTEGER NOT NULL DEFAULT 0,
  banned INTEGER NOT NULL DEFAULT 0,     -- 后台拉黑：不能建车、上车、申请
  created_at INTEGER NOT NULL
);

-- 车
CREATE TABLE IF NOT EXISTS cars (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner TEXT NOT NULL,
  mode TEXT NOT NULL,                    -- ranked / pubs / duos / wildcard / fun
  servers TEXT NOT NULL,                 -- hk / sg / jp / eu / use / usw，可以多选（逗号隔开，如 "hk,sg"；2026-12-05 用户定的）
  size INTEGER NOT NULL,                 -- 几个人一车（双人赛 2，别的 3）
  join_mode TEXT NOT NULL,               -- open 自由加入 / apply 申请制
  start_at INTEGER,                      -- 预约的开打时间（15 分钟整）；现在就打的是 NULL
  rank_lo INTEGER,                       -- 排位车的段位范围（0 菜鸟 … 7 猎杀者）；别的模式 NULL
  rank_hi INTEGER,
  need TEXT NOT NULL DEFAULT '',         -- 排位车缺的号位，如 "2,3"
  state TEXT NOT NULL DEFAULT 'open',    -- open 等人 / departed 发车了 / cancelled 取消了
  end_reason TEXT,                       -- departed / dissolved 车主解散 / owner_cancel 车主一个人时取消 / not_full 到点人不齐 / owner_offline / expired 挂满 1 小时 / account_deleted
  created_at INTEGER NOT NULL,
  ended_at INTEGER,
  reminded INTEGER NOT NULL DEFAULT 0,   -- 15 分钟提醒发过没有
  settled INTEGER NOT NULL DEFAULT 0     -- 评分截止、"没来"的鸽子结算过没有
);
CREATE INDEX IF NOT EXISTS cars_open ON cars (state, start_at);
CREATE INDEX IF NOT EXISTS cars_ended ON cars (state, ended_at);

-- 车上的人（发车、取消以后还留着：评分要用）。slot 是车里的编号（页面上用它指人，不露出玩家键）
CREATE TABLE IF NOT EXISTS members (
  car_id INTEGER NOT NULL,
  player TEXT NOT NULL,
  slot INTEGER NOT NULL,
  joined_at INTEGER NOT NULL,
  positions TEXT NOT NULL DEFAULT '',    -- 排位车：自己的号位，如 "1,2"
  identities TEXT NOT NULL DEFAULT '',   -- 排位车：身份，如 "lead,gun"
  oopz TEXT NOT NULL,                    -- Oopz ID（纯数字），只给同车的人看
  card TEXT,                             -- 展示的数据（JSON，Evo 算好传上来、这里核对过格式）；不展示是 NULL
  mail INTEGER NOT NULL DEFAULT 0,       -- 也发到邮箱（只有登录的能勾）
  rate_done INTEGER NOT NULL DEFAULT 0,  -- 点了"不评了"
  PRIMARY KEY (car_id, player)
);
CREATE INDEX IF NOT EXISTS members_player ON members (player);

-- 申请制的车：申请（不能留言）
CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  car_id INTEGER NOT NULL,
  player TEXT NOT NULL,
  at INTEGER NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending', -- pending / accepted / rejected / expired / withdrawn / closed（车发了或取消了）
  positions TEXT NOT NULL DEFAULT '',
  identities TEXT NOT NULL DEFAULT '',
  oopz TEXT NOT NULL,
  card TEXT,
  mail INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS applications_car ON applications (car_id, state);
CREATE INDEX IF NOT EXISTS applications_player ON applications (player, state);
CREATE INDEX IF NOT EXISTS applications_pending ON applications (state, at);

-- 不能再上这辆车的人：被拒绝过、申请作废过、被踢过
CREATE TABLE IF NOT EXISTS car_blocks (
  car_id INTEGER NOT NULL,
  player TEXT NOT NULL,
  reason TEXT NOT NULL,                  -- rejected / expired / kicked
  PRIMARY KEY (car_id, player)
);

-- 评分：value 1 白 … 5 红，0 没来。谁评了谁不公开
CREATE TABLE IF NOT EXISTS ratings (
  car_id INTEGER NOT NULL,
  rater TEXT NOT NULL,
  target TEXT NOT NULL,
  value INTEGER NOT NULL,
  at INTEGER NOT NULL,
  PRIMARY KEY (car_id, rater, target)
);
CREATE INDEX IF NOT EXISTS ratings_target ON ratings (target);

-- 给某个玩家的消息（Evo 每 30 秒来取一次新的，取完放进消息中心）。30 天后删
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  player TEXT NOT NULL,
  at INTEGER NOT NULL,
  kind TEXT NOT NULL,
  car_id INTEGER,
  data TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS events_player ON events (player, id);
CREATE INDEX IF NOT EXISTS events_at ON events (at);

-- 发过的邮件（一个人一天最多 MAIL_PER_DAY 封）。一天以后删
CREATE TABLE IF NOT EXISTS mails (
  player TEXT NOT NULL,
  at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS mails_player ON mails (player, at);
