-- 2026-12-02：征集清单、成果展示按"语言 × 画面比例 × 事件"三维显示（用户定的），覆盖表、征集清单的第四维从"画面"换成"事件"。
-- schema.sql 里已经是新的样子（新建的库直接有）；线上 12-02 先建的库跑一次这个（只能跑一次）：
--   cd server/pool && wrangler d1 execute evo-pool --remote --file migrations/002_event_dimension.sql
-- 先跑这个、再部署新的 pool.js。事件的算法和 pool.js 的 eventOf 一样
ALTER TABLE coverage RENAME COLUMN screen TO event;
ALTER TABLE campaigns RENAME COLUMN screen TO event;
UPDATE items SET event = CASE
  WHEN event IN ('summary', 'xp', 'lobby', 'match_start', 'hud_top', 'knock', 'kill', 'eliminated', 'champion', 'spectate', 'in_match') THEN event
  WHEN screen = 'in_match' AND reason IN ('knock', 'assist_knock') THEN 'knock'
  WHEN screen = 'in_match' AND reason = 'kill_change' THEN 'kill'
  WHEN screen = 'in_match' THEN 'in_match'
  WHEN screen IN ('summary', 'xp', 'lobby', 'match_start', 'hud_top', 'knock', 'kill', 'eliminated', 'champion', 'spectate', 'in_match') THEN screen
  ELSE '' END;
UPDATE campaigns SET event = '' WHERE event NOT IN ('summary', 'xp', 'lobby', 'match_start', 'hud_top', 'knock', 'kill', 'eliminated', 'champion', 'spectate', 'in_match');
DELETE FROM coverage;
INSERT INTO coverage (kind, aspect, lang, event, n)
  SELECT kind, aspect, lang, event, COUNT(*) FROM items WHERE hidden = 0 GROUP BY kind, aspect, lang, event;
