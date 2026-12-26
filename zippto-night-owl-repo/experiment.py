"""Experiment readout: python experiment.py <dataset_folder>. Writes data/exp_*.csv."""
import os, sys, duckdb, numpy as np, pandas as pd
from scipy import stats

root = os.path.dirname(os.path.abspath(__file__))
sql = open(os.path.join(root, "sql", "zippto_night_owl.sql"), encoding="utf-8").read().split("\n-- Q1.")[0]
os.chdir(sys.argv[1])
db = duckdb.connect()
db.execute(sql)
o = db.execute("""SELECT o.customer_id, o.period, o.since_launch, o.gmv, o.refund,
    date_diff('day', DATE '2026-09-28', o.ts::DATE) // 7 + 1 AS week,
    c.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
      - r.rider_cost_per_order - c.packaging_cost_per_order AS cm
    FROM orders_clean o JOIN rider r ON r.hour = hour(o.ts) CROSS JOIN cost c""").df()
a = pd.read_csv("assignment.csv" if os.path.exists("assignment.csv") else "experiment_assignment.csv")
cu = pd.read_csv("customers.csv")
u = a.merge(cu, on="customer_id").set_index("customer_id")
t = u.experiment_group == "free_delivery"

def per_user(mask, col=None):
    g = o[mask].groupby("customer_id")
    s = g.size() if col is None else g[col].sum()
    return s.reindex(u.index, fill_value=0).astype(float)

def compare(name, y):
    """Difference in user means, free minus control, Welch test."""
    x, c = y[t], y[~t]
    d = x.mean() - c.mean()
    se = np.sqrt(x.var() / len(x) + c.var() / len(c))
    return dict(metric=name, control=c.mean(), free=x.mean(), diff=d, low=d - 1.96 * se,
                high=d + 1.96 * se, lift_pct=100 * d / c.mean(), p=stats.ttest_ind(x, c, equal_var=False).pvalue)

def ratio(name, num, den):
    """Per-order metric (ratio of sums); delta-method interval, users are the unit."""
    r, v = [], []
    for m in (~t, t):
        n, k = num[m], den[m]
        est = n.sum() / k.sum()
        r.append(est)
        v.append((n - est * k).var() / (len(n) * k.mean() ** 2))
    d, se = r[1] - r[0], np.sqrt(sum(v))
    return dict(metric=name, control=r[0], free=r[1], diff=d, low=d - 1.96 * se, high=d + 1.96 * se,
                lift_pct=100 * d / r[0], p=2 * stats.norm.sf(abs(d / se)))

# 1. Randomisation
pre = ~o.since_launch
n_pre = per_user(pre)
u["tenure"] = (pd.Timestamp("2026-09-28") - pd.to_datetime(u.signup_date)).dt.days
bal = [compare("Signup age at launch (days)", u.tenure),
       compare("Pre-launch orders per user", n_pre),
       compare("Pre-launch ordered at least once", (n_pre > 0).astype(float)),
       compare("Pre-launch GMV per user", per_user(pre, "gmv")),
       compare("Pre-launch contribution per user", per_user(pre, "cm")),
       ratio("Pre-launch AOV", per_user(pre, "gmv"), n_pre)]
bal += [compare(f"Share in {c}", (u.city == c).astype(float)) for c in sorted(u.city.unique())]
srm = stats.chisquare([t.sum(), (~t).sum()]).pvalue
city_p = stats.chi2_contingency(pd.crosstab(u.city, u.experiment_group))[1]

# 2. Effects
night = o.since_launch & (o.period == "night")
day = o.since_launch & (o.period == "day")
k = per_user(night)
eff = [compare("Night conversion (share with a night order)", (k > 0).astype(float)),
       compare("Night orders per assigned user", k),
       ratio("Night orders per night customer", k, (k > 0).astype(float)),
       compare("Night repeat (share with 2+ night orders)", (k >= 2).astype(float)),
       ratio("Night AOV", per_user(night, "gmv"), k),
       ratio("Night contribution per order, before store cost", per_user(night, "cm"), k),
       compare("Night contribution per user, before store cost", per_user(night, "cm")),
       compare("Night contribution per user, after refunds", per_user(night, "cm") - per_user(night, "refund")),
       compare("Day orders per user", per_user(day)),
       compare("Overall conversion (any order)", (per_user(o.since_launch) > 0).astype(float)),
       compare("All-day contribution per user, before store cost", per_user(o.since_launch, "cm"))]

# 3. Novelty: weekly lift, and difference in each user's weekly trend
wk = [per_user(night & (o.week == w)) for w in range(1, 9)]
weekly = pd.DataFrame([dict(week=w, **compare("orders", y)) for w, y in enumerate(wk, 1)]).drop(columns="metric")
x = np.arange(1, 9) - 4.5
slope = sum(xi * y for xi, y in zip(x, wk)) / (x ** 2).sum()
trend = compare("Weekly trend in night orders per user", slope)
late = compare("Night orders per user, weeks 5-8", sum(wk[4:]))
early = compare("Night orders per user, weeks 1-4", sum(wk[:4]))

out = os.path.join(root, "data")
pd.DataFrame(bal).to_csv(f"{out}/exp_balance.csv", index=False)
pd.DataFrame(eff + [early, late, trend]).to_csv(f"{out}/exp_effects.csv", index=False)
weekly.to_csv(f"{out}/exp_weekly.csv", index=False)
pd.options.display.width = 250
print("SRM p", srm, "city p", city_p)
for f in ["balance", "effects", "weekly"]:
    print(pd.read_csv(f"{out}/exp_{f}.csv").round(4).to_string())

# 4. Sensitivity: same effects after regression adjustment for pre-launch differences
X = np.column_stack([np.ones(len(u)), t.astype(float), n_pre, (n_pre > 0).astype(float), u.tenure,
                     pd.get_dummies(u.city, drop_first=True).to_numpy(float)])
def adjusted(name, y):
    y = y.to_numpy(float)
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    res = y - X @ b
    inv = np.linalg.inv(X.T @ X)
    se = np.sqrt((inv @ (X.T * res ** 2) @ X @ inv)[1, 1])
    return dict(metric=name, diff=b[1], low=b[1] - 1.96 * se, high=b[1] + 1.96 * se,
                p=2 * stats.norm.sf(abs(b[1] / se)))
adj = pd.DataFrame([adjusted("Night conversion", (k > 0).astype(float)),
                    adjusted("Night orders per user", k),
                    adjusted("Night contribution per user", per_user(night, "cm")),
                    adjusted("Day orders per user", per_user(day))]
                   + [adjusted(f"Night orders, week {w}", y) for w, y in enumerate(wk, 1)])
adj.to_csv(f"{out}/exp_adjusted.csv", index=False)
print("adjusted"); print(adj.round(4).to_string())
