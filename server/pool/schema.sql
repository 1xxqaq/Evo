-- 素材池（server/pool）的表，D1 数据库 evo-pool。只加表、加索引，已有的表不动（IF NOT EXISTS）。
-- 建表：cd server/pool && wrangler d1 execute evo-pool --remote --file schema.sql

-- 每一份素材（一张截图或一段录像片段）。文件在 R2 存储桶 evo-pool，键是 r2_key
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,               -- 时间在前的编号（36 进制毫秒 + 8 位十六进制），按它排序就是按上传时间
  account_id TEXT NOT NULL,          -- Evo 账户的编号（account.evotracker.cn 的 accounts.id）
  kind TEXT NOT NULL,                -- image 截图 / clip 录像片段
  source TEXT NOT NULL,              -- evo Evo 自动传的 / web 网站上手动传的
  content_type TEXT NOT NULL,        -- image/jpeg、image/png、image/webp、video/mp4
  bytes INTEGER NOT NULL,
  sha256 TEXT NOT NULL,              -- 文件的 SHA-256（同一个账户传同一个文件只算一次）
  r2_key TEXT NOT NULL,
  screen TEXT NOT NULL DEFAULT '',   -- 哪种画面（summary、xp、lobby、in_match……，Evo 认不出的是 unknown），不知道是空
  aspect TEXT NOT NULL DEFAULT '',   -- 游戏画面比例（16:9、16:10、4:3、5:4、21:9……），不知道是空
  lang TEXT NOT NULL DEFAULT '',     -- 游戏语言（zh-CN、zh-TW、en……），不知道是空
  reason TEXT NOT NULL DEFAULT '',   -- Evo 为什么挑它（unknown_screen、mismatch、pending、corrected、new_aspect、event……）
  event TEXT NOT NULL DEFAULT '',    -- 算哪种事件（pool.js 的 EVENTS：summary、knock、kill、in_match……；网站上选的，或按画面和原因算的，见 eventOf），不知道是空
  width INTEGER,                     -- 截图（片段是画面）的宽、高
  height INTEGER,
  evo_version TEXT NOT NULL DEFAULT '',
  meta TEXT NOT NULL DEFAULT '{}',   -- 传上来的全部信息（JSON）：视频设置、黑边、这一局的答案、网站上玩家写的说明……
  hidden INTEGER NOT NULL DEFAULT 0, -- 1 = 后台藏起来了（垃圾、拉黑的人传的），不算数、不进榜
  created_at INTEGER NOT NULL,       -- 传上来的时刻（毫秒，服务器的时钟）
  captured_at INTEGER,               -- 截图的时刻（毫秒，玩家电脑的时钟；Evo 传的才有，网站上传的是空）。2026-12-02 加的，见 migrations/001
  match_key TEXT NOT NULL DEFAULT '' -- 属于哪一局：Evo 每局随便起的 16 位十六进制（同一局的截图串得起来；不是本机数据库的编号），不知道是空
);
CREATE UNIQUE INDEX IF NOT EXISTS items_account_sha ON items (account_id, sha256);
CREATE INDEX IF NOT EXISTS items_account ON items (account_id, id);
CREATE INDEX IF NOT EXISTS items_match ON items (match_key);

-- 每个贡献者一行（第一次传东西时建）：榜单用的数、昵称、上不上榜
CREATE TABLE IF NOT EXISTS contributors (
  account_id TEXT PRIMARY KEY,
  nickname TEXT NOT NULL DEFAULT '',  -- Evo 账户的昵称（每次认人时跟着更新；不存邮箱）
  name_block TEXT NOT NULL DEFAULT '', -- 昵称能不能公开：空 = 能；email_prefix 就是邮箱 @ 前面那段（QQ 号）；words / link / contact 过不了词表
  show_name INTEGER NOT NULL DEFAULT 0,  -- 玩家自己选的：1 = 榜上显示昵称，0 = 匿名（默认）
  name_hidden INTEGER NOT NULL DEFAULT 0, -- 1 = 后台把昵称藏起来了（照样上榜，显示成匿名）
  banned INTEGER NOT NULL DEFAULT 0,  -- 1 = 拉黑：不收他传的、不上榜，他传过的都藏起来
  items INTEGER NOT NULL DEFAULT 0,   -- 算数的（没藏起来的）一共几份、其中截图几张、片段几段、多大
  images INTEGER NOT NULL DEFAULT 0,
  clips INTEGER NOT NULL DEFAULT 0,
  bytes INTEGER NOT NULL DEFAULT 0,
  first_at INTEGER NOT NULL,          -- 第一次传的时间（同样多时先来的排前面）
  last_at INTEGER NOT NULL,
  -- 其中网站上手动传的（没藏起来的）几份、几张、几段：贡献榜只按这个排（2026-12-02 用户定的：Evo 自动传的不算）。见 migrations/001
  web_items INTEGER NOT NULL DEFAULT 0,
  web_images INTEGER NOT NULL DEFAULT 0,
  web_clips INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS contributors_rank ON contributors (banned, items DESC, first_at);
CREATE INDEX IF NOT EXISTS contributors_board ON contributors (banned, web_items DESC, first_at);

-- 覆盖表：每种（类型 × 比例 × 语言 × 事件）累计几份（没藏起来的）。征集清单、成果展示、后台都从这里数，不扫 items
-- （2026-12-02 以前第四维是画面 screen，见 migrations/002）
CREATE TABLE IF NOT EXISTS coverage (
  kind TEXT NOT NULL,
  aspect TEXT NOT NULL,
  lang TEXT NOT NULL,
  event TEXT NOT NULL,
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (kind, aspect, lang, event)
);

-- 征集清单：后台写的"现在缺什么"，每条按条件从覆盖表数"已有累计几份"（空 = 不限）。不设上限，网站上传的收够了也照收
-- （Evo 自动传的一格满 500 份就不收了，2026-12-05 起，见 pool.js 的 ENOUGH）
CREATE TABLE IF NOT EXISTS campaigns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT '',
  aspect TEXT NOT NULL DEFAULT '',
  lang TEXT NOT NULL DEFAULT '',
  event TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1,
  sort INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);

-- 网站的登录（素材池自己的，和 Evo 账户的登录钥匙分开：账户的钥匙不进浏览器）。只存 Cookie 里那串的 SHA-256
CREATE TABLE IF NOT EXISTS web_sessions (
  h TEXT PRIMARY KEY,
  account_id TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  seen_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS web_sessions_account ON web_sessions (account_id);

-- 注销了的账户（Evo 账户服务器注销时通知过来）：之后同一个编号传上来的一律不收（防止注销那一刻正好在传）
CREATE TABLE IF NOT EXISTS gone (
  account_id TEXT PRIMARY KEY,
  at INTEGER NOT NULL
);
