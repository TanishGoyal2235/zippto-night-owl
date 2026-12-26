-- Zippto Night Owl (DuckDB). Run from the dataset folder:  duckdb < zippto_night_owl.sql
-- CLEANING
CREATE OR REPLACE TABLE typed AS
SELECT order_id, customer_id, store_id, status, gmv, discount, delivery_fee, promo_code,
       promised_minutes, delivered_minutes, is_test, created_at AS raw_ts,
       -- 'Z' suffix = UTC, shift to IST; everything else is already IST
       CASE WHEN created_at LIKE '%Z'
            THEN strptime(created_at, '%Y-%m-%dT%H:%M:%SZ') + INTERVAL '330 minutes'
            ELSE strptime(created_at, '%Y-%m-%d %H:%M:%S') END AS ts,
       CASE lower(trim(city))
            WHEN 'mumbai' THEN 'Mumbai'       WHEN 'bombay' THEN 'Mumbai'
            WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
            WHEN 'gurugram' THEN 'Gurugram'   WHEN 'gurgaon' THEN 'Gurugram'
            WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd' THEN 'Hyderabad' END AS city
FROM read_csv('orders.csv', header=true, types={'created_at':'VARCHAR'});

-- One row per order_id (copies were checked to agree on every field after normalising)
CREATE OR REPLACE TABLE dedup AS
SELECT * FROM typed
QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY raw_ts) = 1;

CREATE OR REPLACE TABLE refunds AS
SELECT regexp_replace(order_id, '-R$', '') AS order_id, -sum(gmv) AS refund
FROM dedup WHERE status = 'REFUNDED' AND NOT is_test GROUP BY 1;

-- Delivered, non-test orders. A refund takes its parent order's time, city and night/day flag.
CREATE OR REPLACE TABLE orders_clean AS
SELECT d.*, coalesce(r.refund, 0) AS refund,
       CASE WHEN hour(ts) < 4 THEN 'night' ELSE 'day' END AS period,
       ts >= TIMESTAMP '2026-09-28 00:00:00' AS since_launch
FROM dedup d LEFT JOIN refunds r USING (order_id)
WHERE d.status = 'DELIVERED' AND NOT d.is_test;

CREATE OR REPLACE TABLE rider AS SELECT * FROM read_csv('cost_rider_by_hour.csv', header=true);
CREATE OR REPLACE TABLE cost  AS SELECT * FROM read_json_auto('cost_sheet.json');
CREATE OR REPLACE TABLE stores AS SELECT * FROM read_csv('stores.csv', header=true);
CREATE OR REPLACE TABLE assign AS SELECT * FROM read_csv('experiment_assignment.csv', header=true);

-- Night store cost: every night-enabled store x every night since launch, orders or not
CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, n.night
FROM stores s CROSS JOIN (
  SELECT unnest(generate_series(DATE '2026-09-28',
         (SELECT max(ts)::DATE FROM orders_clean), INTERVAL 1 DAY))::DATE AS night) n
WHERE s.night_enabled;

-- Contribution by city and period since launch
CREATE OR REPLACE TABLE contribution AS
WITH v AS (
  SELECT o.city, o.period, count(*) AS orders,
         sum(c.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
             - r.rider_cost_per_order - c.packaging_cost_per_order) AS before_store_cost,
         sum(o.refund) AS refund
  FROM orders_clean o
  JOIN rider r ON r.hour = hour(o.ts)
  CROSS JOIN cost c
  WHERE o.since_launch GROUP BY 1, 2),
f AS (
  SELECT city, 'night' AS period,
         count(*) * any_value(c.night_store_cost_per_store_per_night_inr) AS store_cost
  FROM store_nights CROSS JOIN cost c GROUP BY city)
SELECT v.*, coalesce(f.store_cost, 0) AS store_cost,
       before_store_cost - coalesce(f.store_cost, 0) AS cm
FROM v LEFT JOIN f USING (city, period);

-- Q1. Delivered orders after cleaning (all 16 weeks)
SELECT count(*) AS delivered_orders FROM orders_clean;

-- Q2. Net GMV by city since launch, ranked (INR)
SELECT rank() OVER (ORDER BY sum(gmv - refund) DESC) AS rnk, city,
       round(sum(gmv - refund), 2) AS net_gmv
FROM orders_clean WHERE since_launch GROUP BY city ORDER BY rnk;

-- Q3. Night share of orders since launch (%)
SELECT round(100.0 * count(*) FILTER (period='night') / count(*), 2) AS night_share_pct
FROM orders_clean WHERE since_launch;

-- Q4. AOV (GMV per order) since launch, INR
SELECT period, round(avg(gmv), 2) AS aov
FROM orders_clean WHERE since_launch GROUP BY period ORDER BY period DESC;

-- Q5. On-time % since launch
SELECT period, round(100.0 * avg((delivered_minutes <= promised_minutes)::INT), 2) AS on_time_pct
FROM orders_clean WHERE since_launch GROUP BY period ORDER BY period DESC;

-- Q6. Contribution margin per order since launch, INR
SELECT period, round(sum(cm) / sum(orders), 2) AS cm_per_order
FROM contribution GROUP BY period ORDER BY period DESC;

-- Q7. City with the most negative CM per night order
SELECT city, round(cm / orders, 2) AS cm_per_night_order
FROM contribution WHERE period='night' ORDER BY cm_per_night_order;

-- Q8. Night repeat rate since launch (%)
WITH c AS (SELECT customer_id, count(*) AS n FROM orders_clean
           WHERE since_launch AND period='night' GROUP BY 1)
SELECT round(100.0 * count(*) FILTER (n >= 2) / count(*), 2) AS repeat_pct,
       count(*) FILTER (n >= 2) AS repeaters, count(*) AS night_customers FROM c;

-- Q9. Refund rate since launch (% of GMV)
SELECT period, round(100.0 * sum(refund) / sum(gmv), 2) AS refund_rate_pct
FROM orders_clean WHERE since_launch GROUP BY period ORDER BY period DESC;

-- Q10. Duplicate order rows removed
SELECT (SELECT count(*) FROM typed) - (SELECT count(*) FROM dedup) AS duplicate_rows;

-- Q11. Raw rows with UTC timestamps
SELECT count(*) AS utc_rows FROM typed WHERE raw_ts LIKE '%Z';

-- Q12. Night orders per assigned user since launch, and % lift
WITH n AS (SELECT customer_id, count(*) AS k FROM orders_clean
           WHERE since_launch AND period='night' GROUP BY 1),
g AS (SELECT experiment_group, count(*) AS users, sum(coalesce(k,0)) AS night_orders,
             sum(coalesce(k,0)) / count(*) AS per_user
      FROM assign LEFT JOIN n USING (customer_id) GROUP BY 1)
SELECT experiment_group, users, night_orders, round(per_user, 4) AS per_user,
       round(100 * (per_user / max(per_user) FILTER (experiment_group='control') OVER () - 1), 2) AS lift_pct
FROM g ORDER BY experiment_group DESC;

-- M1. Row counts at each cleaning stage
SELECT (SELECT count(*) FROM typed) AS raw_rows,
       (SELECT count(*) FROM typed) - (SELECT count(*) FROM dedup) AS duplicates,
       count(*) FILTER (is_test) AS test_orders,
       count(*) FILTER (NOT is_test AND status = 'REFUNDED') AS refund_rows,
       count(*) FILTER (NOT is_test AND status = 'CANCELLED') AS cancelled,
       count(*) FILTER (NOT is_test AND status = 'DELIVERED') AS delivered
FROM dedup;

-- M2. Contribution per order by hour band and city since launch
-- (night store cost is spread over that city's night orders)
WITH b AS (
  SELECT o.city, CASE WHEN hour(ts) < 4 THEN '00-04' WHEN hour(ts) < 11 THEN '06-11'
         WHEN hour(ts) < 15 THEN '11-15' WHEN hour(ts) < 19 THEN '15-19' ELSE '19-24' END AS band,
         c.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
           - r.rider_cost_per_order - c.packaging_cost_per_order AS cm
  FROM orders_clean o JOIN rider r ON r.hour = hour(o.ts) CROSS JOIN cost c WHERE since_launch),
s AS (SELECT city, count(*) * 2300 AS store_cost FROM store_nights GROUP BY city)
SELECT b.city, b.band, count(*) AS orders, round(avg(cm), 2) AS before_store_cost,
       round(avg(cm) - CASE WHEN band = '00-04' THEN any_value(store_cost) / count(*) ELSE 0 END, 2) AS contribution
FROM b JOIN s USING (city) GROUP BY b.city, b.band ORDER BY b.band, b.city;
