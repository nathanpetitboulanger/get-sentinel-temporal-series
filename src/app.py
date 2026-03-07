import streamlit as st
import sys
from pathlib import Path

# Fix to allow imports from project root
root_path = str(Path(__file__).parent.parent)
if root_path not in sys.path:
    sys.path.append(root_path)

import folium
from streamlit_folium import st_folium
from folium.plugins import Draw
import pandas as pd
import xarray as xr
import plotly.express as px
import plotly.graph_objects as go
import geopandas as gpd
from shapely.geometry import shape
import numpy as np
from src.config import load_config
from src.processor import SentinelProcessor
from src.visualization import Visualizer

# Page configuration
st.set_page_config(page_title="Sat-Sentinel Interactive", layout="wide")


@st.cache_resource
def get_processor():
    config = load_config()
    return SentinelProcessor(config)


def app():
    st.title("🛰️ Sat-Sentinel Interactive")
    st.markdown(
        "Draw your parcel on the map, choose your dates, and retrieve Sentinel-2 time series."
    )

    # --- DASHBOARD CONFIGURATION (VISIBLE DIRECTLY) ---
    with st.expander("📅 Analysis Configuration", expanded=True):
        c1, c2, c3 = st.columns([1, 1, 1])

        with c1:
            year = st.selectbox("Year", [2024, 2023, 2022, 2021, 2020, 2019], index=0)
        with c2:
            start_date = st.date_input("Start Date", pd.to_datetime(f"{year}-01-01"))
        with c3:
            end_date = st.date_input("End Date", pd.to_datetime(f"{year}-12-31"))

        c1, c2 = st.columns([2, 1])
        with c1:
            cloud_threshold = st.slider("Max Cloud Cover Allowed (%)", 0, 100, 90)
        with c2:
            st.info("💡 Draw on the map to unlock processing.")

    # Main area: Map and Results
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("1. Draw your parcel")
        # Map centered on France by default
        m = folium.Map(location=[46.6, 2.2], zoom_start=6)
        folium.TileLayer(
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            attr="Esri",
            name="Esri Satellite",
        ).add_to(m)

        draw = Draw(
            export=False,
            position="topleft",
            draw_options={
                "polyline": False,
                "rectangle": True,
                "circle": False,
                "marker": False,
                "polygon": True,
            },
        )
        draw.add_to(m)

        output = st_folium(m, width=700, height=500, key="map")

    # Geometry detection
    drawn_geom = None
    if output and output.get("all_drawings"):
        last_draw = output["all_drawings"][-1]
        drawn_geom = shape(last_draw["geometry"])
        st.success("✅ Geometry detected!")

    # Column 2: Processing and Quick Results
    with col2:
        st.subheader("2. Processing")

        process_btn = st.button("🚀 Run Processing", disabled=(drawn_geom is None))

        if process_btn and drawn_geom:
            with st.spinner("Fetching Sentinel-2 data..."):
                try:
                    processor = get_processor()
                    date_range = f"{start_date}_{end_date}"

                    catalog = processor.catalog
                    bbox = list(drawn_geom.bounds)

                    # Project for stackstac (Automatic UTM)
                    gdf_temp = gpd.GeoDataFrame(
                        [{"geometry": drawn_geom}], crs="EPSG:4326"
                    )
                    utm_crs = gdf_temp.estimate_utm_crs()
                    gdf_utm = gdf_temp.to_crs(utm_crs)

                    search = catalog.search(
                        collections=[processor.collection],
                        bbox=bbox,
                        datetime=f"{start_date}/{end_date}",
                        query={"eo:cloud_cover": {"lt": cloud_threshold}},
                    )
                    items = search.item_collection()

                    if not items:
                        st.error("No Sentinel-2 images found for this area and dates.")
                    else:
                        st.info(f"{len(items)} images found. Calculating NDVI...")

                        # Processing (SCL filtering forced to False as requested)
                        df = processor.process_parcel(
                            items,
                            gdf_utm.iloc[0],
                            gdf_utm.total_bounds.tolist(),
                            utm_crs,
                            {"source_file": "memory", "date_range": date_range},
                            filter_scl=False,
                        )

                        if df is not None and not df.empty:
                            st.session_state["results"] = df
                            st.success(
                                f"Processing complete! {len(df)} dates retrieved."
                            )
                        else:
                            st.warning("No data found after processing.")

                except Exception as e:
                    st.error(f"Processing error: {e}")

    # Results display
    if "results" in st.session_state:
        df = st.session_state["results"]
        st.divider()
        st.subheader("3. Results and Analysis")

        tab1, tab2 = st.tabs(["📈 Interactive Chart", "📋 Data Table"])

        with tab1:
            df["time"] = pd.to_datetime(df["time"])
            df = df.sort_values("time")

            fig = go.Figure()

            # 1. Raw points
            fig.add_trace(
                go.Scatter(
                    x=df["time"],
                    y=df["NDVI"],
                    mode="markers",
                    name="NDVI (Raw)",
                    marker=dict(color="gray", size=5, opacity=0.4),
                    showlegend=True,
                )
            )

            # 2. Smoothing
            try:
                temp_da = xr.DataArray(
                    df["NDVI"].values, coords={"time": df["time"].values}, dims=["time"]
                )
                smoothed_da = Visualizer.smooth_series(temp_da)

                fig.add_trace(
                    go.Scatter(
                        x=smoothed_da.time.values,
                        y=smoothed_da.values,
                        mode="lines",
                        name="NDVI (Smoothed)",
                        line=dict(width=3, color="#2ecc71"),
                        fill="tozeroy",
                        fillcolor="rgba(46, 204, 113, 0.1)",
                    )
                )
            except Exception as e:
                st.warning(f"Could not smooth NDVI: {e}")

            fig.update_layout(
                title="Sentinel-2 NDVI Time Series",
                xaxis_title="Date",
                yaxis_title="NDVI Value",
                template="plotly_white",
                hovermode="x unified",
                yaxis=dict(range=[0, 1]),
            )

            st.plotly_chart(fig, use_container_width=True)

            # Download button
            csv = df.to_csv(index=False).encode("utf-8")
            st.download_button(
                "📥 Download Data (CSV)",
                csv,
                "sentinel_results.csv",
                "text/csv",
                key="download-csv",
            )

        with tab2:
            st.dataframe(df, use_container_width=True)


if __name__ == "__main__":
    app()
