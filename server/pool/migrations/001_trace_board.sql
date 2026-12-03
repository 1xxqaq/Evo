-- 2026-12-02：每份素材记下截图的时刻、属于哪一局（用户定的：都能溯源）；贡献榜只算网站上手动传的（用户定的：Evo 自动传的不算）。
-- schema.sql 里已经写好这几列（新建的数据库直接有）；线上 12-02 先建的库跑一次这个（只能跑一次，列已经有了再跑会报错）：
--   cd server/pool && wrangler d1 execute evo-pool --remote --file migrations/001_trace_board.sql
-- 先跑这个、再部署新的 pool.js（新代码要用这几列）。
ALTER TABLE items ADD COLUMN captured_at INTEGER;
ALTER TABLE items ADD COLUMN match_key TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS items_match ON items (match_key);
ALTER TABLE contributors ADD COLUMN web_items INTEGER NOT NULL DEFAULT 0;
ALTER TABLE contributors ADD COLUMN web_images INTEGER NOT NULL DEFAULT 0;
ALTER TABLE contributors ADD COLUMN web_clips INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS contributors_board ON contributors (banned, web_items DESC, first_at);
-- 已经有的素材按来源补上网站上传的份数
UPDATE contributors SET
  web_items = (SELECT COUNT(*) FROM items WHERE items.account_id = contributors.account_id AND hidden = 0 AND source = 'web'),
  web_images = (SELECT COUNT(*) FROM items WHERE items.account_id = contributors.account_id AND hidden = 0 AND source = 'web' AND kind = 'image'),
  web_clips = (SELECT COUNT(*) FROM items WHERE items.account_id = contributors.account_id AND hidden = 0 AND source = 'web' AND kind = 'clip');
