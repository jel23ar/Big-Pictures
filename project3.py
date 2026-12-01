import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(page_title="Data 1", layout="wide")

# [수정] calendar 모듈 대신 직접 월 이름 목록 사용 (month_abb 오타 에러 해결)
MONTH_ABB = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
             "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt(x):
    return f"{int(round(x)):,}"


# ============================================================
# 데이터 읽기 (한 번만 읽도록 캐시)
# ============================================================
@st.cache_data
def load_data():
    try:
        raw = pd.read_csv("outbound_monthly.csv", encoding="utf-8-sig")
    except UnicodeDecodeError:
        raw = pd.read_csv("outbound_monthly.csv", encoding="cp949")
    df = raw.rename(columns={"자치구": "district", "품목": "item",
                             "월": "date", "물동량": "volume"})
    df = df[["district", "item", "date", "volume"]].copy()
    df["date"] = pd.to_datetime(df["date"])
    df["year"] = df["date"].dt.year
    df["month_no"] = df["date"].dt.month
    return df


D1 = load_data()


# 구 x 월 표 + spike 판정 (R의 d1_gm 과 같은 규칙)
@st.cache_data
def make_gm(item, y_from, y_to):
    d = D1[(D1["year"] >= y_from) & (D1["year"] <= y_to)]
    if item != "All":
        d = d[d["item"] == item]
    if d.empty:
        return d
    d = (d.groupby(["district", "year", "date", "month_no"], as_index=False)["volume"]
          .sum().rename(columns={"volume": "v"}))
    g = d.groupby(["district", "year"])["v"]
    d["q1"] = g.transform(lambda s: s.quantile(0.25))
    d["q3"] = g.transform(lambda s: s.quantile(0.75))
    d["spike"] = d["v"] > d["q3"] + 1.5 * (d["q3"] - d["q1"])
    d["rel"] = d["v"] / g.transform("median")          # 연 중앙값 = 1
    d["type"] = d["spike"].map({True: "Spike", False: "Normal"})
    d["ym"] = d["date"].dt.strftime("%Y-%m")
    return d


# 박스플롯 + 점(Normal: 연한 회색, Spike: 빨강)
COLS = {"Normal": "grey", "Spike": "red"}


def box_with_dots(d, x, y, orient, orders, hover, labels, facet=None, wrap=None):
    kw = dict(category_orders=orders, orientation=orient, labels=labels)
    if facet:
        kw.update(facet_col=facet, facet_col_wrap=wrap, facet_row_spacing=0.08)
    fig = px.box(d, x=x, y=y, points=False, **kw)
    fig.update_traces(line_color="#333333", fillcolor="rgba(255,255,255,0)")
    dots = px.strip(d, x=x, y=y, color="type", color_discrete_map=COLS,
                    hover_name="district", hover_data=hover, **kw)
    for t in dots.data:
        if t.name == "Normal":
            t.update(marker=dict(color="grey", size=4, opacity=0.3))
        else:
            t.update(marker=dict(color="red", size=6, opacity=0.9))
        t.update(jitter=0.6, pointpos=0)
    fig.add_traces(dots.data)
    fig.update_layout(boxmode="overlay", legend_title_text=None)
    return fig


# ============================================================
# 사이드바 (Shiny 의 sidebar)
# ============================================================
st.sidebar.header("Data 1")
item = st.sidebar.selectbox("Item", ["All"] + sorted(D1["item"].unique().tolist()))
years = st.sidebar.slider("Year range", int(D1["year"].min()), int(D1["year"].max()),
                          (int(D1["year"].min()), int(D1["year"].max())), step=1)
view = st.sidebar.radio("View", ["By district", "Yearly volume change", "By calendar month"])

sort_by = "Monthly median"
by_year = False
if view == "By district":
    sort_by = st.sidebar.radio("Sort districts by", ["Monthly median", "Spike months"])
if view == "By calendar month":
    by_year = st.sidebar.checkbox("Split by year", value=False)

gm = make_gm(item, years[0], years[1])
if gm.empty:
    st.warning("No data for this selection.")
    st.stop()

# ---- 공통 계산 ----
summ = (gm.groupby("district")
          .agg(mean=("v", "mean"), median=("v", "median"), spikes=("spike", "sum"))
          .reset_index())
summ.columns = ["District", "Monthly mean", "Monthly median", "Spike months"]
summ["Spike months"] = summ["Spike months"].astype(int)
summ = summ.sort_values([sort_by, "Monthly median"], ascending=False).reset_index(drop=True)

yr = (gm.groupby(["district", "year"], as_index=False)["v"].median()
        .rename(columns={"v": "med"}))                 # 구 x 연도: 월 물동량의 중앙값

# ============================================================
# 본문 (위에서 아래로 = 코드 순서)
# ============================================================
st.title("Data 1")

with st.container(border=True):
    st.subheader("Analytical Objectives")
    st.write("To propose optimal locations for new delivery support centers in Seoul, "
             "we identify which districts and months stand out in monthly outbound delivery volume.")

with st.container(border=True):
    st.subheader("Approach")
    st.markdown("""
- Persistent: districts with high volume
    - Rank districts by median monthly volume
- Temporary: districts with frequent spikes
    - Spike = a month above Q3 + 1.5 x IQR of the same district's months in the same year (the same rule as a boxplot outlier).
""")

# ---- Result ----
with st.container(border=True):
    st.subheader("Result")
    top3 = summ.sort_values("Monthly median", ascending=False).head(3)["District"]
    st.write("Districts with the highest median monthly volume: " + "; ".join(top3))

    max_sp = summ["Spike months"].max()
    if max_sp > 0:
        sp_all = gm[gm["spike"]]
        parts = []
        for dn in summ[summ["Spike months"] == max_sp]["District"]:
            yms = sorted(sp_all.loc[sp_all["district"] == dn, "ym"])
            parts.append(f"{dn} ({len(yms)} spike months: {', '.join(yms)})")
        st.write("Districts with the most spike months: " + "; ".join(parts))
    else:
        st.write("No spike months in this selection.")

# ---- 그래프(왼쪽) + 표(오른쪽) ----
left, right = st.columns([8, 4])

with left:
    with st.container(border=True):
        st.subheader("Plot")

        if view == "By district":
            st.write("Each box shows a district's monthly volume (actual values, not normalized).")
            st.write("Red dots = spike months, judged within each district-year.")
            # [수정] 표 순서(큰 구 먼저) 그대로 넣고, Y축을 위->아래로 읽도록 지정
            order = summ["District"].tolist()
            fig = box_with_dots(
                gm, x="v", y="district", orient="h",
                orders={"district": order, "type": ["Normal", "Spike"]},
                hover={"ym": True, "v": ":,.0f", "rel": ":.2f", "type": True, "district": False},
                labels={"v": "Monthly volume", "ym": "Year-Month",
                        "rel": "Ratio to yearly median", "type": "Type"})
            fig.update_yaxes(title_text=None, categoryorder="array",
                             categoryarray=order, autorange="reversed")
            fig.update_layout(title="Monthly volume by district (red = spike month)", height=680)

        elif view == "Yearly volume change":
            st.write("Each panel shows one district's yearly median of monthly volume (actual values, not normalized).")
            st.write("All panels share the same y-axis starting at 0, so bigger districts sit higher "
                     "and a steeper slope means a bigger increase. Districts are sorted by volume size.")
            if gm["year"].nunique() < 2:
                st.warning("Select at least 2 years.")
                st.stop()
            ord_d = gm.groupby("district")["v"].median().sort_values(ascending=False).index.tolist()
            fig = px.line(yr, x="year", y="med", facet_col="district", facet_col_wrap=5,
                          category_orders={"district": ord_d}, markers=True,
                          facet_row_spacing=0.05,
                          labels={"med": "Monthly median", "year": "Year"},
                          hover_data={"med": ":,.0f", "year": True})
            fig.update_traces(line_color="steelblue", marker_color="steelblue")
            fig.update_xaxes(tickmode="array", tickvals=[int(yr["year"].min()), int(yr["year"].max())],
                             title_text=None)
            fig.update_yaxes(rangemode="tozero", tickformat=".2s", title_text=None)
            fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1]))
            fig.update_layout(title="Yearly volume change by district (same y-axis in every panel)",
                              height=900)

        else:  # By calendar month
            st.write("We normalized each month's volume by the district's yearly median, "
                     "so districts of different sizes can be compared.")
            st.write("Box = A spike is judged within each district-year.")
            d = gm.copy()
            # [수정] calendar 대신 직접 만든 목록 사용
            if by_year:
                mon_labels = [str(i) for i in range(1, 13)]
            else:
                mon_labels = MONTH_ABB
            d["mon"] = d["month_no"].map(lambda m: mon_labels[m - 1])
            n_yr = d["year"].nunique()
            wrap = n_yr if n_yr <= 3 else (3 if n_yr % 3 == 0 else 2)
            fig = box_with_dots(
                d, x="mon", y="rel", orient="v",
                orders={"mon": mon_labels, "type": ["Normal", "Spike"]},
                hover={"ym": True, "v": ":,.0f", "rel": ":.2f", "type": True, "mon": False},
                labels={"rel": "Volume / yearly median", "mon": "Month", "v": "Monthly volume",
                        "ym": "Year-Month", "type": "Type"},
                facet="year" if by_year else None, wrap=wrap if by_year else None)
            fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1]))
            # [수정] x축을 범주(category)로 고정 + 1~12 전부 표시 (모든 패널에 표시)
            fig.update_xaxes(type="category", categoryorder="array", categoryarray=mon_labels,
                             tickmode="array", tickvals=mon_labels, ticktext=mon_labels,
                             showticklabels=True, tickfont=dict(size=10))
            if not by_year:
                fig.update_xaxes(title_text=None)
            fig.update_layout(title="Monthly pattern, size-adjusted (red = spike month)",
                              height=780 if by_year else 560)

        st.plotly_chart(fig, use_container_width=True)

with right:
    with st.container(border=True):
        tab1, tab2, tab3 = st.tabs(["District summary", "Volume increase", "Spikes by district"])

        # ---- 탭1: District summary ----
        with tab1:
            t1 = summ.copy()
            t1["Monthly mean"] = t1["Monthly mean"].map(fmt)
            t1["Monthly median"] = t1["Monthly median"].map(fmt)
            st.dataframe(t1, hide_index=True, height=600, use_container_width=True)

        # ---- 탭2: Volume increase (첫해 -> 끝해 중앙값 증가, 전체 구) ----
        with tab2:
            y1, y2 = int(gm["year"].min()), int(gm["year"].max())
            if y1 == y2:
                st.info("Select at least 2 years.")
            else:
                p = yr.pivot(index="district", columns="year", values="med")
                inc = pd.DataFrame({"first": p[y1], "last": p[y2]}).dropna()
                inc["change"] = inc["last"] - inc["first"]
                inc["pct"] = inc["change"] / inc["first"] * 100
                inc = inc.sort_values("change", ascending=False).reset_index()
                out = pd.DataFrame({
                    "Rank": range(1, len(inc) + 1),
                    "District": inc["district"],
                    f"Median ({y2})": inc["last"].map(fmt),
                    f"Increase ({y2}-{y1})": inc["change"].map(
                        lambda x: ("+" if x >= 0 else "") + fmt(x)),
                    "Growth (%)": inc["pct"].map(lambda x: f"{x:+.1f}%"),
                })
                st.dataframe(out, hide_index=True, height=600, use_container_width=True)

        # ---- 탭3: Spikes by district ----
        with tab3:
            sp = gm[gm["spike"]]
            if sp.empty:
                st.info("No spike months in this selection.")
            else:
                t3 = (sp.groupby("district")
                        .agg(**{"Spike months": ("ym", "count"),
                                "Year-Month": ("ym", lambda s: ", ".join(sorted(s)))})
                        .reset_index()
                        .rename(columns={"district": "District"})
                        .sort_values(["Spike months", "District"], ascending=[False, True]))
                with st.container(height=600):
                    st.table(t3.set_index("District"))   # st.table 은 긴 월 목록이 줄바꿈됨

with st.container(border=True):
    st.subheader("Analysis Results or Conclusion")
    st.write("적는중...")
