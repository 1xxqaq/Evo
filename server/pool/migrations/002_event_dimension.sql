-- 2026-12-02：征集清单、成果展示按"语言 × 画面比例 × 事件"三维显示（用户定的），覆盖表、征集清单的第四维从"画面"换成"事件"，
-- 4:3 分成拉伸（4:3-stretch）和带黑边（4:3-bars）。
-- schema.sql 里已经是新的样子（新建的库直接有）；线上 12-02 先建的库跑一次这个（只能跑一次）：
--   cd server/pool && wrangler d1 execute evo-pool --remote --file migrations/002_event_dimension.sql
-- 先跑这个、再部署新的 pool.js。事件的算法和 pool.js 的 eventOf 一样
ALTER TABLE coverage RENAME COLUMN screen TO event;
ALTER TABLE campaigns RENAME COLUMN screen TO event;
UPDATE items SET event = CASE
  WHEN event IN ('summary', 'xp', 'lobby', 'match_start', 'hud_top', 'knock', 'assist_knock', 'kill', 'eliminated', 'champion', 'spectate', 'pack_open', 'pack_multi', 'in_match') THEN event
  WHEN screen = 'in_match' AND reason = 'knock' THEN 'knock'
  WHEN screen = 'in_match' AND reason = 'assist_knock' THEN 'assist_knock'
  WHEN screen = 'in_match' AND reason = 'kill_change' THEN 'kill'
  WHEN screen = 'in_match' THEN 'in_match'
  WHEN screen IN ('summary', 'xp', 'lobby', 'match_start', 'hud_top', 'knock', 'assist_knock', 'kill', 'eliminated', 'champion', 'spectate', 'pack_open', 'pack_multi', 'in_match') THEN screen
  ELSE '' END;
-- 画面比例：4:3 分拉伸和带黑边（用户 12-02 定的；Evo 传的 meta 里有黑边 bars），和 pool.js 的 aspectOf 一样
UPDATE items SET aspect = CASE WHEN json_extract(meta, '$.bars') IS NOT NULL THEN '4:3-bars' ELSE '4:3-stretch' END WHERE aspect = '4:3';
UPDATE campaigns SET aspect = '4:3-stretch' WHERE aspect = '4:3';
UPDATE campaigns SET event = '' WHERE event NOT IN ('summary', 'xp', 'lobby', 'match_start', 'hud_top', 'knock', 'assist_knock', 'kill', 'eliminated', 'champion', 'spectate', 'pack_open', 'pack_multi', 'in_match');
DELETE FROM coverage;
INSERT INTO coverage (kind, aspect, lang, event, n)
  SELECT kind, aspect, lang, event, COUNT(*) FROM items WHERE hidden = 0 GROUP BY kind, aspect, lang, event;
