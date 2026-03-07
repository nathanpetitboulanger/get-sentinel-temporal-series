from pathlib import Path
from typing import Any, Dict, List, Optional

import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import pystac_client
import rioxarray
import stackstac
import xarray as xr
from dask.distributed import Client
from pyproj import CRS


class SentinelProcessor:
    """
    Core engine for Sentinel-2 time series processing.
    Handles STAC connection, cloud filtering (SCL), BOA offset correction, and indices.
    """

    def __init__(self, config: Dict[str, Any]):
        """Initializes the processor with configuration and internal Dask client."""
        self.config = config
        self.indices = config["indices"]
        self.stac_url = config["stac_api_url"]
        self.collection = config["collection"]
        self.catalog = pystac_client.Client.open(self.stac_url)

        self.client = Client(
            n_workers=config["dask"]["n_workers"],
            threads_per_worker=config["dask"]["threads_per_worker"],
        )

    def _calculate_indices(self, ds: xr.DataArray) -> xr.Dataset:
        """Calculates NDVI/NDWI indices with robustness and CRS propagation."""
        res = {}
        available_bands = ds.band.values.tolist()

        if "NDVI" in self.indices and "nir" in available_bands and "red" in available_bands:
            nir = ds.sel(band="nir")
            red = ds.sel(band="red")
            denom = nir + red
            res["NDVI"] = xr.where(denom > 1e-6, (nir - red) / denom, np.nan)

        indices_ds = xr.Dataset(res)
        if ds.rio.crs:
            indices_ds = indices_ds.rio.write_crs(ds.rio.crs)
        return indices_ds

    def _get_usable_timestamps(
        self,
        items: pystac.ItemCollection,
        bbox: List[float],
        geometry: Any,
        crs: CRS,
        threshold: float = 0.5,
    ) -> pd.DatetimeIndex:
        """Analyzes SCL layer to find usable (cloud-free) dates for the parcel."""
        scl_stack = stackstac.stack(
            items, bounds=bbox, assets=["scl"], epsg=crs.to_epsg(),
            resolution=20, dtype="uint8", fill_value=0, chunksize=1024,
        )
        valid_scl = [4, 5, 6, 7]
        clipped_scl = scl_stack.rio.clip([geometry], crs)
        is_valid_pixel = clipped_scl.sel(band="scl").isin(valid_scl)
        valid_ratio = is_valid_pixel.mean(dim=["x", "y"]).compute()
        return pd.to_datetime(valid_ratio.time[valid_ratio > threshold].values)

    def _get_processed_stack(
        self,
        items: pystac.ItemCollection,
        bbox_utm: List[float],
        crs: CRS,
        filter_scl: bool = True,
        geometry: Optional[Any] = None
    ) -> Optional[xr.Dataset]:
        """Core logic: Deduplication -> SCL Filter -> Stacking -> BOA Correction -> Indices."""
        # 1. Deduplication
        dedup_dict = {}
        for item in items:
            key = f"{item.datetime.strftime('%Y-%m-%dT%H:%M:%S')}_{item.properties.get('s2:mgrs_tile')}"
            is_boa = item.properties.get("earthsearch:boa_offset_applied", False)
            if key not in dedup_dict or (is_boa and not dedup_dict[key].properties.get("earthsearch:boa_offset_applied")):
                dedup_dict[key] = item
        
        filtered_items = list(dedup_dict.values())

        # 2. SCL Filter
        if filter_scl and geometry is not None:
            keep_times = self._get_usable_timestamps(pystac.ItemCollection(filtered_items), bbox_utm, geometry, crs)
            if len(keep_times) == 0: return None
            filtered_items = [i for i in filtered_items if pd.Timestamp(i.datetime).replace(tzinfo=None) in keep_times.replace(tzinfo=None)]

        if not filtered_items: return None

        # 3. Stacking
        stack = stackstac.stack(
            filtered_items, bounds=bbox_utm, assets=["green", "red", "nir"],
            epsg=crs.to_epsg(), resolution=10, dtype="float32", fill_value=np.float32(np.nan), chunksize=1024,
        ).rio.write_crs(crs)

        # 4. BOA Offset correction (Reverse the -0.1 shift)
        if "earthsearch:boa_offset_applied" in stack.coords:
            offset_corr = xr.where(stack.coords["earthsearch:boa_offset_applied"], 0.1, 0.0)
            stack = stack + offset_corr
            
        stack = stack.where(stack >= 0, 0)
        return self._calculate_indices(stack)

    def process_parcel(
        self,
        items: pystac.ItemCollection,
        row: pd.Series,
        bbox_utm: List[float],
        crs: CRS,
        meta: Dict[str, str],
        filter_scl: bool = True
    ) -> Optional[pd.DataFrame]:
        """Processes a single parcel and returns a cleaned DataFrame."""
        indices_ds = self._get_processed_stack(items, bbox_utm, crs, filter_scl=filter_scl, geometry=row.geometry)
        if indices_ds is None: return None

        mean_ts = indices_ds.rio.clip([row.geometry], crs).mean(dim=["x", "y"]).compute()
        df = mean_ts.to_dataframe().reset_index()
        
        df["parcel_id"] = row.get("id")
        df["source_file"] = meta["source_file"]
        df["date_range"] = meta["date_range"]

        cols = ["time"] + self.indices + ["parcel_id", "source_file", "date_range"]
        return df[[c for c in cols if c in df.columns]]

    def close(self):
        """Cleanly closes the Dask client."""
        self.client.close()
