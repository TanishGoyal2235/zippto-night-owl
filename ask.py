"""'Ask the data': Claude writes one SELECT, DuckDB runs it on a locked-down in-memory copy."""
import threading
from pathlib import Path
import duckdb

DATA = Path(__file__).parent / "data"
MODEL = "claude-haiku-5-5"

SYSTEM = """You turn a question about Zippto, a quick-commerce delivery company in India, into one DuckDB SELECT.

Table orders, one row per delivered order (cleaned, test orders removed), times in IST:
customer INTEGER (anonymous), city VARCHAR ('Bengaluru','Gurugram','Hyderabad','Mumbai'), store_id VARCHAR,
date DATE (2026-08-03 to 2026-11-22), week 1..16, hour 0..23, grp VARCHAR ('control','free_delivery'),
gmv INR, refund INR refunded on that order, on_time BOOLEAN,
before_store INR contribution before night store cost, store_cost INR share of night store cost (0 by day).
Table groups(grp, users): assigned users per experiment group.

Definitions: night = hour < 4, day = the rest. Since launch = date >= DATE '2026-09-28' (week >= 9).
GMV = sum(gmv). Net GMV = sum(gmv - refund). AOV = avg(gmv).
Margin (contribution) per order = sum(before_store - store_cost) / count(*).
On-time % = 100 * avg(on_time::INT). Repeat rate = share of customers with 2 or more orders in the selection.
Per-user experiment metrics divide by groups.users, not by customers who ordered.

Reply with only the SQL, no code fence. If the table cannot answer the question, reply CANNOT: and one short reason."""

EXAMPLES = {
    "Which city loses the most per night order since launch?":
        "SELECT city, round(sum(before_store - store_cost) / count(*), 2) AS margin_per_order "
        "FROM orders WHERE hour < 4 AND week >= 9 GROUP BY city ORDER BY margin_per_order",
    "Night orders per assigned user by group":
        "SELECT grp, round(count(*) / any_value(users), 4) AS night_orders_per_user "
        "FROM orders JOIN groups USING (grp) WHERE hour < 4 AND week >= 9 GROUP BY grp",
    "Weekly night orders and on-time %":
        "SELECT week, count(*) AS orders, round(100 * avg(on_time::INT), 2) AS on_time_pct "
        "FROM orders WHERE hour < 4 AND week >= 9 GROUP BY week ORDER BY week",
}

def write_sql(client, question):
    reply = client.messages.create(model=MODEL, max_tokens=1000, system=SYSTEM,
                                   thinking={"type": "disabled"},
                                   messages=[{"role": "user", "content": question[:500]}])
    text = "".join(b.text for b in reply.content if b.type == "text").strip()
    return text.removeprefix("```sql").removeprefix("```").removesuffix("```").strip()

def connect():
    con = duckdb.connect(config={"memory_limit": "512MB", "threads": 2})
    con.execute(f"CREATE TABLE orders AS SELECT * FROM read_parquet('{(DATA / 'orders.parquet').as_posix()}')")
    con.execute("CREATE TABLE groups AS SELECT * FROM (VALUES ('control', 20902), ('free_delivery', 21098)) t(grp, users)")
    # From here the connection cannot touch files or the network, and SQL cannot undo that
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con

def run_sql(sql, seconds=10, max_rows=200):
    con = connect()
    statements = con.extract_statements(sql)
    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
        raise ValueError("Only a single SELECT query is allowed.")
    timer = threading.Timer(seconds, con.interrupt)
    timer.start()
    try:
        cur = con.execute(statements[0])
        columns = [c[0] for c in cur.description]
        return columns, cur.fetchmany(max_rows)
    finally:
        timer.cancel()
        con.close()
