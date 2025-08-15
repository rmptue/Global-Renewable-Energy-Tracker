import streamlit as st
import pandas as pd
import plotly.express as px
import requests
from io import StringIO

st.set_page_config(page_title="Global Renewable Energy Tracker", layout="wide")

OWID_URL = "https://nyc3.digitaloceanspaces.com/owid-public/data/energy/owid-energy-data.csv"

@st.cache_data(ttl=24*3600)
def load_owid():
    # Fetch CSV
    r = requests.get(OWID_URL, timeout=60)
    r.raise_for_status()
    df = pd.read_csv(StringIO(r.text))
    # Keep country-level rows (exclude aggregates like "World", regions)
    iso_ok = df["iso_code"].str.len() == 3
    df = df[iso_ok].copy()

    # Columns we may use (dataset provides many; these are commonly present)
    # Fallback-safe: compute share if missing
    if "renewables_electricity" in df.columns and "electricity_generation" in df.columns:
        df["share_electricity_renewables_calc"] = (
            100 * df["renewables_electricity"] / df["electricity_generation"]
        )
    else:
        df["share_electricity_renewables_calc"] = pd.NA

    # Prefer provided share if available
    share_cols = [c for c in df.columns if "share_electricity_renewables" in c]
    if len(share_cols) > 0:
        df["share_elec_ren"] = df[share_cols[0]]
    else:
        df["share_elec_ren"] = df["share_electricity_renewables_calc"]

    # Per-source generation (TWh)—present in OWID energy dataset
    # These column names are stable; if any is missing, fill with 0
    for col in ["solar_electricity", "wind_electricity", "hydro_electricity",
                "biofuel_electricity", "other_renewables_electricity",
                "renewables_electricity", "electricity_generation"]:
        if col not in df.columns:
            df[col] = 0.0

    return df

df = load_owid()

# ---- PRECOMPUTE METRICS ON THE FULL DF (before filtering by year) ----
df = df.sort_values(["country", "year"])
# YoY from the full panel so it exists even when you view a single year
df["YoY_Renewables_TWh"] = (
    df.groupby("country")["renewables_electricity"].diff()
)

# If share isn't there, we built share_elec_ren in load_owid(); ensure numeric
df["share_elec_ren"] = pd.to_numeric(df["share_elec_ren"], errors="coerce")

# --- Sidebar controls ---
st.sidebar.header("Filters")
year_min, year_max = int(df["year"].min()), int(df["year"].max())
year = st.sidebar.slider(
    "Year (map & leaderboard)", min_value=year_min, max_value=year_max, value=year_max
)
default_countries = ["Philippines", "Indonesia", "Vietnam", "India", "China", "United States"]
countries = st.sidebar.multiselect(
    "Compare countries (time-series & area chart)",
    options=sorted(df["country"].unique().tolist()),
    default=[c for c in default_countries if c in df["country"].unique()],
)

metric = st.sidebar.selectbox(
    "Leaderboard metric",
    [
        "Share of electricity from renewables (%)",
        "Renewable electricity (TWh)",
        "YoY change in renewable electricity (TWh)",
    ],
)

st.sidebar.caption("Source: Our World in Data – Energy dataset (Ember + EI, etc.)")

# --- Header / KPIs ---
st.title("Global Renewable Energy Tracker")
st.write("Explore the share and growth of renewables in national electricity mixes.")

df_year = df[df["year"] == year].copy()

# KPI: average of available shares
valid_share = df_year["share_elec_ren"].dropna()
world_avg = float(valid_share.mean()) if not valid_share.empty else float("nan")
st.metric("Avg. country renewable share (electricity, %)",
          "—" if pd.isna(world_avg) else f"{world_avg:,.1f}")

# KPI: leader by share (guard when all NA)
if not valid_share.empty:
    top_idx = valid_share.idxmax()
    top_row = df_year.loc[top_idx]
    st.metric("Leader (by share)",
              f"{top_row['country']}: {top_row['share_elec_ren']:.1f}%")
else:
    st.metric("Leader (by share)", "—")

# --- Choropleth map (use ISO-3 for reliability) ---
st.subheader(f"Map: Share of electricity from renewables (%) in {year}")
map_fig = px.choropleth(
    df_year,
    locations="iso_code",
    locationmode="ISO-3",
    color="share_elec_ren",
    hover_name="country",
    color_continuous_scale="Viridis",
    range_color=(0, 100),
    labels={"share_elec_ren": "% renewables"},
)
map_fig.update_layout(height=520, margin=dict(l=0, r=0, t=0, b=0))
st.plotly_chart(map_fig, use_container_width=True)

# --- Time series line chart ---
if countries:
    st.subheader("Time series: % of electricity from renewables")
    dfts = df[df["country"].isin(countries)][["country", "year", "share_elec_ren"]].dropna()
    line_fig = px.line(
        dfts, x="year", y="share_elec_ren", color="country",
        labels={"share_elec_ren": "% renewables", "year": "Year"}
    )
    line_fig.update_layout(height=420, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(line_fig, use_container_width=True)

# --- Stacked area (TWh) ---
if countries:
    st.subheader("Renewable generation by source (TWh) — stacked")
    df_area = df[df["country"].isin(countries)][
        ["country","year","solar_electricity","wind_electricity","hydro_electricity",
         "biofuel_electricity","other_renewables_electricity"]
    ].fillna(0)
    df_area = df_area.melt(id_vars=["country","year"], var_name="source", value_name="twh")
    area_fig = px.area(
        df_area, x="year", y="twh", color="source", facet_row="country",
        category_orders={"source": ["hydro_electricity","wind_electricity","solar_electricity",
                                    "biofuel_electricity","other_renewables_electricity"]},
    )
    area_fig.update_layout(height=700, margin=dict(l=0, r=0, t=20, b=0))
    st.plotly_chart(area_fig, use_container_width=True)

# --- Leaderboard (YoY already exists) ---
st.subheader("Leaderboard")
df_lb = df_year.copy()

if metric == "Share of electricity from renewables (%)":
    df_lb["_sort"] = df_lb["share_elec_ren"]
    show_cols = ["country", "share_elec_ren", "renewables_electricity", "electricity_generation"]
elif metric == "Renewable electricity (TWh)":
    df_lb["_sort"] = df_lb["renewables_electricity"]
    show_cols = ["country", "renewables_electricity", "share_elec_ren", "electricity_generation"]
else:
    df_lb["_sort"] = df_lb["YoY_Renewables_TWh"]
    show_cols = ["country", "YoY_Renewables_TWh", "renewables_electricity", "share_elec_ren"]

df_lb = df_lb.sort_values("_sort", ascending=False)[show_cols].reset_index(drop=True)
st.dataframe(df_lb, use_container_width=True)

st.download_button(
    "Download leaderboard CSV",
    data=df_lb.to_csv(index=False).encode("utf-8"),
    file_name=f"renewables_leaderboard_{year}.csv",
    mime="text/csv",
)

st.caption("Data: Our World in Data – Energy dataset (see README for sources & citations).")
