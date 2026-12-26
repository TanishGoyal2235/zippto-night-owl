"""Zippto night delivery dashboard. Run: streamlit run app.py"""
from pathlib import Path
import datetime
import io
import altair as alt
import pandas as pd
import streamlit as st
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Font
import ask

DATA = Path(__file__).parent / "data"
BANDS = {"Night 00-04": range(0, 4), "Morning 06-11": range(6, 11), "Midday 11-15": range(11, 15),
         "Afternoon 15-19": range(15, 19), "Evening 19-24": range(19, 24)}
GROUPS = {"control": "Control", "free_delivery": "Free delivery"}
st.set_page_config(page_title="Zippto night delivery", page_icon="🦉", layout="wide")

@st.cache_data
def load():
    d = pd.read_parquet(DATA / "orders.parquet")
    d["band"] = d.hour.map({h: b for b, hs in BANDS.items() for h in hs})
    return d

def kpis(x):
    n = len(x)
    per_customer = x.customer.value_counts()
    return {"Orders": n, "GMV (₹)": x.gmv.sum(), "AOV (₹)": x.gmv.sum() / n,
            "Margin per order (₹)": (x.before_store.sum() - x.store_cost.sum()) / n,
            "Repeat rate (%)": 100 * (per_customer >= 2).mean(),
            "On time (%)": 100 * x.on_time.mean()}

def breakdown(x, by):
    return pd.DataFrame({k: kpis(g) for k, g in x.groupby(by)}).T

FORMAT = {"Orders": "{:,.0f}", "GMV (₹)": "{:,.0f}", "AOV (₹)": "{:,.2f}",
          "Margin per order (₹)": "{:,.2f}", "Repeat rate (%)": "{:.2f}", "On time (%)": "{:.2f}"}

orders = load()

DAY, NIGHT, BAD, GOOD = "#3B3A8F", "#E8710A", "#C0392B", "#1E8E5A"
st.markdown("""<style>
.block-container{padding-top:3.5rem;max-width:1100px}
.hero{background:linear-gradient(120deg,#14133A,#3B3A8F);border-radius:16px;padding:24px 28px;margin-bottom:14px}
.hero h1{color:#fff;font-size:1.9rem;margin:0;padding:0}
.hero p{color:#E4E4F7;margin:8px 0 0}
.hero b{color:#FFB454}
.finding{border-radius:12px;padding:14px 16px;background:#F4F4FB;color:#1F1E3D;border-left:6px solid;min-height:128px;margin-bottom:10px}
.finding strong{display:block;font-size:1.6rem}
div[data-testid="stMetric"]{background:#F4F4FB;border-radius:12px}
div[data-testid="stMetric"] *{color:#1F1E3D}

.stApp{background:linear-gradient(180deg,#EEF0FF 0,#FFF8F1 45%,#FFFFFF 100%)}
header[data-testid="stHeader"]{background:transparent}
.hero{background:linear-gradient(120deg,#14133A,#3B3A8F,#6A3FA0,#14133A);background-size:300% 300%;
      box-shadow:0 12px 30px rgba(59,58,143,.28);animation:flow 14s ease infinite, rise .6s ease both}
.finding{box-shadow:0 4px 14px rgba(31,30,61,.08);animation:rise .7s ease both;transition:transform .2s, box-shadow .2s}
.finding:hover,div[data-testid="stMetric"]:hover{transform:translateY(-4px);box-shadow:0 12px 24px rgba(31,30,61,.16)}
div[data-testid="stMetric"]{background:#fff;border-top:4px solid #3B3A8F;transition:transform .2s, box-shadow .2s;animation:rise .8s ease both}
div[data-testid="stColumn"]:nth-of-type(2) .finding{animation-delay:.12s}
div[data-testid="stColumn"]:nth-of-type(3) .finding{animation-delay:.24s}
div[data-testid="stColumn"]:nth-of-type(2) div[data-testid="stMetric"]{border-top-color:#E8710A}
div[data-testid="stColumn"]:nth-of-type(3) div[data-testid="stMetric"]{border-top-color:#1E8E5A}
[role="tab"]{padding:8px 14px;border-radius:999px;transition:background .2s}
[role="tab"]:hover{background:#E4E4F7}
[role="tab"][aria-selected="true"]{background:#3B3A8F}
[role="tab"][aria-selected="true"] *{color:#fff}
@keyframes rise{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
@keyframes flow{0%,100%{background-position:0% 50%}50%{background-position:100% 50%}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>""", unsafe_allow_html=True)

def bars(frame, value, label, color):
    return alt.Chart(frame).mark_bar(cornerRadiusEnd=5).encode(
        x=alt.X(f"{value}:Q", title=value), y=alt.Y(f"{label}:N", sort="-x", title=None),
        color=color, tooltip=[label, alt.Tooltip(f"{value}:Q", format=",.2f")])
st.markdown("""<div class="hero"><h1>🦉 Is Zippto’s night delivery paying for itself?</h1>
<p><b>Not yet.</b> Restore the delivery fee, and test fewer night stores in Gurugram and Hyderabad.</p></div>""",
            unsafe_allow_html=True)
for col, (color, big, text) in zip(st.columns(3), [
        (BAD, "−₹21.52", "lost on each night order since launch. A day order earns ₹97.17."),
        (NIGHT, "37% → 0%", "lift in night orders from free delivery, week 1 to week 8."),
        (DAY, "84%", "of the night loss comes from Gurugram and Hyderabad.")]):
    col.markdown(f'<div class="finding" style="border-color:{color}"><strong>{big}</strong>{text}</div>',
                 unsafe_allow_html=True)
st.caption("Cleaned, delivered orders, times in IST. The three findings cover all data since launch; "
           "the cards below follow your filters.")

with st.container(border=True):
    left, middle, right = st.columns(3)
    cities = left.multiselect("City", sorted(orders.city.unique()), placeholder="All cities")
    bands = middle.multiselect("Hour band", list(BANDS), placeholder="All hours")
    groups = right.multiselect("Experiment group", list(GROUPS), format_func=GROUPS.get,
                               placeholder="Both groups")
    first, last = st.slider("Weeks (night delivery starts in week 9)", 1, 16, (9, 16))

d = orders[orders.week.between(first, last)]
if cities:
    d = d[d.city.isin(cities)]
if bands:
    d = d[d.band.isin(bands)]
if groups:
    d = d[d.grp.isin(groups)]
if d.empty:
    st.info("No orders match these filters. Night orders start in week 9. "
            "The tabs below that ignore the filters still work.")
else:
    values = kpis(d)
    cards = st.columns(3) + st.columns(3)
    for col, (name, value) in zip(cards, values.items()):
        text = f"₹{value / 1e7:,.2f} Cr" if name == "GMV (₹)" else FORMAT[name].format(value)
        col.metric(name, text, border=True)

def add_dashboard(book):
    """A first sheet of native Excel charts drawn from the summary sheets."""
    page = book.create_sheet("Dashboard", 0)
    book.active = 0
    page.sheet_properties.pageSetUpPr.fitToPage = True
    page.page_setup.fitToHeight = 0
    page["A1"] = "Zippto night delivery: charts for the selected filters"
    page["A1"].font = Font(bold=True, size=16, color="3B3A8F")
    charts = [("by_city", "GMV (₹)", "GMV by city", BarChart), ("by_city", "Margin per order (₹)", "Margin per order by city", BarChart),
              ("by_week", "Orders", "Orders by week", LineChart), ("by_week", "Margin per order (₹)", "Margin per order by week", LineChart),
              ("by_hour_band", "Orders", "Orders by hour band", BarChart), ("by_hour_band", "Margin per order (₹)", "Margin per order by hour band", BarChart),
              ("by_week", "On time (%)", "On time % by week", LineChart), ("by_week", "AOV (₹)", "AOV by week", LineChart)]
    for i, (name, measure, title, kind) in enumerate(charts):
        sheet = book[name]
        column = [c.value for c in sheet[1]].index(measure) + 1
        chart = kind()
        chart.title, chart.width, chart.height, chart.legend = title, 16, 7.5, None
        chart.add_data(Reference(sheet, min_col=column, min_row=1, max_row=sheet.max_row), titles_from_data=True)
        chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=sheet.max_row))
        chart.x_axis.delete = chart.y_axis.delete = False
        chart.x_axis.tickLblPos = "low"  # keep labels below negative bars
        series = chart.series[0]
        series.graphicalProperties.line.solidFill = "3B3A8F"
        if kind is LineChart:
            series.smooth = False
            series.graphicalProperties.line.width = 32000
        else:
            series.graphicalProperties.solidFill = "3B3A8F"
        # start at zero unless there are losses, so small changes are not exaggerated
        values = [sheet.cell(r, column).value for r in range(2, sheet.max_row + 1)]
        if min(values) >= 0:
            chart.y_axis.scaling.min = 0
        page.add_chart(chart, f"{'A' if i % 2 == 0 else 'K'}{3 + (i // 2) * 16}")

def excel_pack(x):
    """Summary tables for the current selection, one flat table per sheet, ready for Power BI."""
    buffer = io.BytesIO()
    detail = (x.assign(margin=x.before_store - x.store_cost)
              .groupby(["week", "city", "store_id", "band", "grp"], as_index=False)
              .agg(orders=("gmv", "size"), gmv=("gmv", "sum"), refund=("refund", "sum"),
                   margin=("margin", "sum"), on_time_orders=("on_time", "sum")))
    with pd.ExcelWriter(buffer, engine="openpyxl") as book:
        detail.to_excel(book, sheet_name="data", index=False)
        for name, column in [("by_city", "city"), ("by_week", "week"), ("by_hour_band", "band")]:
            breakdown(x, column).rename_axis(column).reset_index().to_excel(book, sheet_name=name, index=False)
        add_dashboard(book.book)
    return buffer.getvalue()

left, right = st.columns(2)
report = Path(__file__).parent / "report" / "Zippto_Night_Owl_report.pdf"
if report.exists():
    left.download_button("📄 Download full report (PDF)", report.read_bytes(), report.name,
                         "application/pdf", width="stretch")
if not d.empty:
    right.download_button("📊 Download Excel with charts", lambda: excel_pack(d),
                          "zippto_night_delivery.xlsx",
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                          width="stretch")

overview, drill, test, daytime, ahead, chat = st.tabs(
    ["Trends", "Drill down", "Free delivery test", "Night users by day", "Forecast", "Ask the data"])

with overview:
    if not d.empty:
        metric = st.selectbox("Measure by week", list(FORMAT), index=3)
        d2 = d.assign(night=d.hour.lt(4).map({True: "Night", False: "Day"}))
        trend = pd.DataFrame([{"Week": w, "Part of day": p, metric: kpis(g)[metric]}
                              for (w, p), g in d2.groupby(["week", "night"])])
        lines = alt.Chart(trend).mark_line(point=True, strokeWidth=3).encode(
            x=alt.X("Week:O", axis=alt.Axis(labelAngle=0)),
            y=alt.Y(f"{metric}:Q", title=metric),
            color=alt.Color("Part of day:N", title=None,
                            scale=alt.Scale(domain=["Day", "Night"], range=["#3B3A8F", "#E8710A"]),
                            legend=alt.Legend(orient="top")),
            tooltip=["Week", "Part of day", alt.Tooltip(f"{metric}:Q", format=",.2f")])
        st.altair_chart(lines.properties(height=340), width="stretch")
        st.caption("Repeat rate is the share of customers with 2 or more orders inside the current selection.")
        st.subheader("By hour band")
        st.dataframe(breakdown(d, "band").style.format(FORMAT))

with drill:
    if not d.empty:
        st.write("Start with cities, then choose a city, a store and an hour to reach single orders.")
        city = st.selectbox("City to open", ["All"] + sorted(d.city.unique()))
        if city == "All":
            table = breakdown(d, "city")
            st.caption("Green bars earn money and red bars lose it. Choose the Night 00-04 hour band above to see night only.")
            st.altair_chart(bars(table.rename_axis("City").reset_index(), "GMV (₹)", "City",
                                 alt.value(DAY)), width="stretch")
            st.altair_chart(bars(table.rename_axis("City").reset_index(), "Margin per order (₹)", "City",
                                 alt.condition("datum['Margin per order (₹)'] < 0",
                                               alt.value(BAD), alt.value(GOOD))), width="stretch")
            st.dataframe(table.style.format(FORMAT))
        else:
            c = d[d.city == city]
            store = st.selectbox("Store to open", ["All"] + sorted(c.store_id.unique()))
            if store == "All":
                st.dataframe(breakdown(c, "store_id").style.format(FORMAT))
            else:
                s = c[c.store_id == store]
                hour = st.selectbox("Hour to open", ["All"] + sorted(s.hour.unique().tolist()))
                if hour == "All":
                    st.dataframe(breakdown(s, "hour").style.format(FORMAT))
                else:
                    h = s[s.hour == hour]
                    st.caption(f"Showing up to 500 of {len(h):,} orders.")
                    st.dataframe(h.head(500)[["date", "hour", "grp", "gmv", "refund", "on_time",
                                              "before_store", "store_cost"]], hide_index=True)

with test:
    st.write("All assigned users since launch. The sidebar filters do not apply to this tab.")
    weekly = pd.read_csv(DATA / "exp_weekly.csv").set_index("week")
    st.subheader("Night orders per user, by week since launch")
    long = (weekly[["control", "free"]].rename(columns={"control": "Control", "free": "Free delivery"})
            .reset_index().melt("week", var_name="Group", value_name="Night orders per user"))
    st.altair_chart(alt.Chart(long).mark_line(point=True, strokeWidth=3).encode(
        x=alt.X("week:O", title="Week since launch", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Night orders per user:Q", scale=alt.Scale(zero=False)),
        color=alt.Color("Group:N", title=None, legend=alt.Legend(orient="top"),
                        scale=alt.Scale(domain=["Control", "Free delivery"], range=[DAY, NIGHT])),
        tooltip=["week", "Group", alt.Tooltip("Night orders per user:Q", format=".4f")]), width="stretch")
    st.caption("The extra orders from free delivery fade to nothing by week 8.")
    st.subheader("Effect of free delivery, with 95% intervals")
    cols = ["metric", "control", "free", "diff", "low", "high", "p"]
    st.dataframe(pd.read_csv(DATA / "exp_effects.csv")[cols], hide_index=True)
    st.subheader("Was the split fair before launch?")
    st.dataframe(pd.read_csv(DATA / "exp_balance.csv")[cols], hide_index=True)

with daytime:
    st.write("Do people who order at night also order more in the day? All 42,000 customers; "
             "day orders in the 8 weeks before and after launch. Sidebar filters do not apply.")
    r = pd.read_csv(DATA / "day_orders.csv").set_index("comparison")
    a_ = r.loc["All customers"]
    st.table(pd.DataFrame({
        "Night users": [a_.before_night, a_.after_night],
        "Other customers": [a_.before_other, a_.after_other]},
        index=["Day orders per user before launch", "Day orders per user since launch"]).style.format("{:.3f}"))
    st.write("No. Night users and other customers place about the same number of day orders. "
             "In the experiment, free delivery raised night orders without a clear change in day orders.")

with ahead:
    st.write("Night orders for the 4 weeks after the data ends (23 November to 20 December 2026), "
             "using the last 4 weeks' average by weekday. Sidebar filters do not apply.")
    f = pd.read_csv(DATA / "forecast.csv", parse_dates=["date"]).set_index("date")
    base = alt.Chart(f.reset_index()).encode(x=alt.X("date:T", title=None))
    area = base.mark_area(opacity=0.25, color=NIGHT).encode(
        y=alt.Y("low:Q", title="Night orders per day", scale=alt.Scale(zero=False)), y2="high:Q")
    line = base.mark_line(color=NIGHT, strokeWidth=3).encode(
        y="Total:Q", tooltip=["date:T", alt.Tooltip("Total:Q", format=",.0f")])
    st.altair_chart(area + line, width="stretch")
    st.dataframe(f.groupby((f.index - f.index[0]).days // 7 + 1)[
        ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai", "Total"]].sum().rename_axis("Week ahead").style.format("{:,.0f}"))
    st.subheader("How the method was chosen")
    st.dataframe(pd.read_csv(DATA / "backtest.csv"), hide_index=True)
    st.caption("Tested on two 2-week holdouts. The range is a rough guide from those errors; it does not "
               "cover holidays, price changes or store closures.")

@st.cache_resource
def usage():
    return {"date": None, "count": 0}

def show(sql):
    st.code(sql, language="sql")
    try:
        columns, rows = ask.run_sql(sql)
        st.dataframe(pd.DataFrame(rows, columns=columns), hide_index=True)
    except Exception as error:
        st.warning(f"That query could not run. Try rewording the question. ({error})")

with chat:
    st.write("Ask about the cleaned orders. Each answer shows its SQL so you can check it.")
    example = st.selectbox("Ready-made questions", list(ask.EXAMPLES), index=None, placeholder="Choose one")
    if example:
        show(ask.EXAMPLES[example])
    try:
        key = st.secrets["ANTHROPIC_API_KEY"]
    except Exception:
        key = None
    if not key:
        st.info("Typing your own question needs ANTHROPIC_API_KEY in the app's secrets.")
    elif question := st.chat_input("For example: AOV by city for night orders"):
        used = usage()
        today = datetime.date.today()
        if used["date"] != today:
            used.update(date=today, count=0)
        st.chat_message("user").write(question)
        if used["count"] >= 100:
            st.warning("Today's question limit is used up. The ready-made questions still work.")
        else:
            used["count"] += 1
            try:
                import anthropic
                sql = ask.write_sql(anthropic.Anthropic(api_key=key, timeout=30), question)
            except Exception:
                st.warning("The chat service did not respond. Try again shortly.")
            else:
                if sql.startswith("CANNOT"):
                    st.chat_message("assistant").write(sql.removeprefix("CANNOT:").strip())
                else:
                    with st.chat_message("assistant"):
                        show(sql)
