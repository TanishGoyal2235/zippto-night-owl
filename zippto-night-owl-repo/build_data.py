"""Rebuild the dashboard extract: python build_data.py <dataset_folder>"""
import os, sys, duckdb

root = os.path.dirname(os.path.abspath(__file__))
sql = open(os.path.join(root, "sql", "zippto_night_owl.sql"), encoding="utf-8").read().split("\n-- Q1.")[0]
os.chdir(sys.argv[1])
db = duckdb.connect()
db.execute(sql)
out = os.path.join(root, "data", "orders.parquet").replace("\\", "/")
# Customer IDs become arbitrary numbers. Each store-night's fixed cost is shared by its night orders,
# so margin stays additive under any filter (every store-night in this data has at least one order).
db.execute(f"""COPY (
  SELECT dense_rank() OVER (ORDER BY hash(o.customer_id), o.customer_id)::INTEGER AS customer,
         o.city, o.store_id, o.ts::DATE AS date,
         (date_diff('day', DATE '2026-08-03', o.ts::DATE) // 7 + 1)::TINYINT AS week,
         hour(o.ts)::TINYINT AS hour, a.experiment_group AS grp,
         o.gmv, o.refund::FLOAT AS refund,
         (o.delivered_minutes <= o.promised_minutes) AS on_time,
         (c.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
           - r.rider_cost_per_order - c.packaging_cost_per_order)::FLOAT AS before_store,
         (CASE WHEN o.period = 'night' AND o.since_launch THEN
            c.night_store_cost_per_store_per_night_inr
            / count(*) OVER (PARTITION BY o.store_id, o.ts::DATE, o.period) ELSE 0 END)::FLOAT AS store_cost
  FROM orders_clean o JOIN rider r ON r.hour = hour(o.ts) CROSS JOIN cost c
  JOIN assign a USING (customer_id)
  ORDER BY date, city, store_id, hour
) TO '{out}' (FORMAT parquet, COMPRESSION zstd)""")
