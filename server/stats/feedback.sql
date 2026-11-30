-- 反馈版（2026-11-30 用户决定）的三张表：在匿名统计的同一个数据库 evo-stats 里，和匿名统计的表无关（feedback.js 写，
-- Evo 后台 team.evotracker.cn 的「反馈」页回复、改状态、删帖，server/team/feedback.js）。
-- 不存 IP；author、voter、reporter 是 Evo 里随机生成的"反馈编号"的 SHA-256（不是匿名统计的编号），对不上是谁。
-- 建表：wrangler d1 execute evo-stats --remote --file feedback.sql（已经有的表不动）。加列的办法同 schema.sql 开头

-- 每条反馈一行。id 就是页面上显示的编号（#12）
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT,  -- 删掉的编号不再用
  kind TEXT NOT NULL,  -- bug（问题）/ idea（想要的功能）/ other（其他）
  title TEXT NOT NULL,  -- 4–40 个字
  body TEXT NOT NULL DEFAULT '',  -- 最多 1000 个字，可以是空的
  version TEXT,  -- 发的时候的 Evo 版本号
  author TEXT NOT NULL,  -- 发帖人的反馈编号的 SHA-256（自己删帖时核对、一天最多发几条）
  created_at TEXT NOT NULL,  -- UTC
  status TEXT NOT NULL DEFAULT 'open',  -- open 待处理 / doing 处理中 / done 已解决 / wontfix 不做了 / duplicate 重复
  dup_of INTEGER,  -- status = duplicate 时：和第几条重复
  votes INTEGER NOT NULL DEFAULT 0,  -- 顶的人数（= feedback_votes 里这一条的行数，发帖人自己算一票）
  reply TEXT,  -- 开发者的回复（最多 1000 个字）
  reply_by TEXT,  -- 回复的人在后台里的名字
  replied_at TEXT,  -- UTC
  updated_at TEXT,  -- 后台最后一次改状态、回复的时间（UTC）
  log_code TEXT,  -- 发 bug 时附的日志的短码（R2 存储桶 evo-logs 里的 短码.zip，30 天自动删除）。不公开，只有后台看得到
  contact TEXT,  -- 玩家选填的 QQ 号（5–12 位数字，2026-11-30 用户要的），开发者要问细节时加他。不公开，只有后台的管理员和编辑看得到
  reports INTEGER NOT NULL DEFAULT 0,  -- 举报的人数
  hidden INTEGER NOT NULL DEFAULT 0,  -- 1 = 藏起来了（举报到 3 人自动藏、或者后台藏的）：Evo 里看不到，后台看得到
  kept INTEGER NOT NULL DEFAULT 0  -- 1 = 后台看过、点了"没问题"：再有人举报也不自动藏
);

-- 顶：一台电脑一条一票（再点一次是取消）
CREATE TABLE IF NOT EXISTS feedback_votes (
  post INTEGER NOT NULL,
  voter TEXT NOT NULL,  -- 反馈编号的 SHA-256
  created_at TEXT NOT NULL,
  PRIMARY KEY (post, voter)
);

-- 举报：一台电脑一条只算一次
CREATE TABLE IF NOT EXISTS feedback_reports (
  post INTEGER NOT NULL,
  reporter TEXT NOT NULL,  -- 反馈编号的 SHA-256
  created_at TEXT NOT NULL,
  PRIMARY KEY (post, reporter)
);

CREATE INDEX IF NOT EXISTS feedback_list ON feedback (hidden, status, id);  -- Evo 里的列表：没藏的，没解决的和最近解决的
CREATE INDEX IF NOT EXISTS feedback_author ON feedback (author, created_at);  -- 一台电脑一天最多发几条
CREATE INDEX IF NOT EXISTS feedback_created ON feedback (created_at);  -- 一天总共最多收几条
