"""Bonus analyses from data/orders.parquet: python bonus.py. Writes data/day_orders.csv, forecast.csv, backtest.csv."""
from pathlib import Path
import numpy as np, pandas as pd

DATA = Path(__file__).parent / "data"
o = pd.read_parquet(DATA / "orders.parquet")
o["date"] = pd.to_datetime(o.date)

# A. Do night users order more in the day? Night user = a night order since launch.
night_users = set(o[(o.hour < 4) & (o.week >= 9)].customer)
day = o[o.hour >= 4]
n = day.assign(p=np.where(day.week < 9, "before", "after")).groupby(["customer", "p"]).size().unstack(fill_value=0)
# All 42,000 assigned customers, including those who never had a delivered order
ASSIGNED = 42_000
everyone = np.arange(1, ASSIGNED + 1)                 # customer numbers in the extract run from 1
u = n.reindex(everyone, fill_value=0)
u["night"] = u.index.isin(night_users)
u["change"] = u.after - u.before

def row(label, x):
    a, b = x[x.night], x[~x.night]
    r = dict(comparison=label, night_users=len(a), other_users=len(b))
    for c in ["before", "after", "change"]:
        d = a[c].mean() - b[c].mean()
        se = np.sqrt(a[c].var() / len(a) + b[c].var() / len(b))
        r.update({f"{c}_night": a[c].mean(), f"{c}_other": b[c].mean(), f"{c}_diff": d,
                  f"{c}_low": d - 1.96 * se, f"{c}_high": d + 1.96 * se})
    return r

rows = [row("All customers", u)]
# Like with like: same number of day orders before launch
matched, weight = [], []
for _, g in u.groupby(u.before.clip(upper=12)):
    if g.night.nunique() == 2 and g.night.value_counts().min() >= 2:
        a, b = g[g.night].after, g[~g.night].after
        matched.append(a.mean() - b.mean()); weight.append(len(a))
        rows.append(dict(comparison=f"Pre-launch day orders = {int(g.before.clip(upper=12).iloc[0])}",
                         night_users=len(a), other_users=len(b), after_night=a.mean(),
                         after_other=b.mean(), after_diff=a.mean() - b.mean()))
rows.insert(1, dict(comparison="Matched on pre-launch day orders", after_diff=np.average(matched, weights=weight)))
pd.DataFrame(rows).to_csv(DATA / "day_orders.csv", index=False)
print(pd.DataFrame(rows).round(3).to_string())

# B. Four-week forecast of night orders by city
s = o[(o.hour < 4) & (o.week >= 9)].groupby(["date", "city"]).size().unstack()
total = s.sum(axis=1)

def forecast(train, horizon, method):
    days = pd.date_range(train.index[-1] + pd.Timedelta("1D"), periods=horizon)
    if method == "Same as last week":
        return pd.Series(np.resize(train.iloc[-7:].to_numpy(), horizon), index=days)
    recent = train.iloc[-28:]
    factor = recent.groupby(recent.index.dayofweek).mean() / recent.mean()
    if method == "Last 4 weeks average, by weekday":
        level = np.full(horizon, recent.mean())
    else:  # straight-line trend over all weeks
        x = np.arange(len(train))
        slope, icept = np.polyfit(x, train.to_numpy(), 1)
        level = icept + slope * np.arange(len(train), len(train) + horizon)
    return pd.Series(level * factor.reindex(days.dayofweek).to_numpy(), index=days)

methods = ["Same as last week", "Last 4 weeks average, by weekday", "Linear trend, by weekday"]
bt = []
for m in methods:
    daily_err, weekly_err = [], []
    for cut in (35, 42):                      # train on 5 or 6 weeks, test on the next 2
        f, a = forecast(total.iloc[:cut], 14, m), total.iloc[cut:cut + 14]
        daily_err += list((f - a).abs() / a)
        weekly_err += list((f.to_numpy().reshape(2, 7).sum(1) - a.to_numpy().reshape(2, 7).sum(1))
                           / a.to_numpy().reshape(2, 7).sum(1))
    bt.append(dict(method=m, daily_mape_pct=100 * np.mean(daily_err),
                   worst_weekly_error_pct=100 * np.max(np.abs(weekly_err))))
bt = pd.DataFrame(bt); bt.to_csv(DATA / "backtest.csv", index=False)
best = bt.sort_values("daily_mape_pct").method.iloc[0]
print(bt.round(2).to_string()); print("best", best)

# Range: 90th percentile of backtest daily errors (approximate 80% to 90% band)
errs = []
for cut in (35, 42):
    f, a = forecast(total.iloc[:cut], 14, best), total.iloc[cut:cut + 14]
    errs += list((f - a).abs() / a)
band = np.quantile(errs, 0.9)
out = pd.DataFrame({c: forecast(s[c], 28, best) for c in s.columns})
out["Total"] = out.sum(axis=1)
out["low"], out["high"] = out.Total * (1 - band), out.Total * (1 + band)
out.rename_axis("date").to_csv(DATA / "forecast.csv")
w = out.groupby(np.arange(28) // 7)[list(s.columns) + ["Total"]].sum()
print("band", band); print(w.round(0).to_string()); print(out.index[0], out.index[-1])
