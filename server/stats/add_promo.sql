-- 给已有的 daily 表加赞助位的计数（2026-12-03，Evo 的赞助位，见 worker.js"每天的电脑和使用情况"、code/promo_data.py）。
-- 只运行一次，**要在部署新的 worker.js 之前**（新代码往 promo 这一列写，没有这一列的话带使用情况的请求整份 500，同一批战绩也传不上）：
--   cd server/stats
--   wrangler d1 execute evo-stats --remote --file add_promo.sql
-- 运行完、核对过（SELECT promo FROM daily LIMIT 1 不报错）就把这个文件删掉（schema.sql 里已经写了这一列，新建的库不用它）
ALTER TABLE daily ADD COLUMN promo TEXT;
