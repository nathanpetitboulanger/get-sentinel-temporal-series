import xarray as xr
import matplotlib.pyplot as plt
import pandas as pd
from pathlib import Path
from scipy.signal import savgol_filter
from typing import Optional

class Visualizer:
    """
    Gère le lissage et la visualisation des séries temporelles NDVI.
    """
    
    @staticmethod
    def smooth_series(da: xr.DataArray, window: int = 11) -> xr.DataArray:
        """
        Version robuste du nettoyage :
        1. Tri et nettoyage des doublons temporels.
        2. Rolling Median pour supprimer les pics aberrants isolés (spikes).
        3. Resampling Quantile (90%) au lieu du Max pour être moins sensible aux erreurs hautes.
        4. Interpolation et lissage Savitzky-Golay.
        """
        # 0. Tri et fusion des doublons (arrondi à la seconde)
        da = da.sortby("time")
        da.coords["time"] = da.time.dt.round("1s")
        da = da.groupby("time").max()
        
        # 1. Filtre Médian Mobile (Fenêtre de 3 points)
        # Supprime les "pics" de bruit qui ne durent qu'une date
        da_clean = da.rolling(time=3, center=True, min_periods=1).median()
        
        # 2. Resampling à 15 jours via Quantile (90%)
        # Moins brutal que le MAX, il ignore le point le plus extrême
        resampled = da_clean.resample(time="15D").quantile(0.9)
        
        # 3. Interpolation pour boucher les trous
        interpolated = resampled.interpolate_na(dim="time", method="linear").dropna(dim="time")
        
        # 4. Savitzky-Golay avec une fenêtre plus large pour plus de douceur
        if len(interpolated) > window:
            smoothed = savgol_filter(interpolated.values, window_length=window, polyorder=2)
            interpolated.values = smoothed
            
        return interpolated

    @classmethod
    def plot_ndvi(cls, zarr_path: str, output_img: str, title: str = "Historique NDVI"):
        """Génère un graphique propre à partir d'un cube Zarr."""
        if not Path(zarr_path).exists(): return
        
        ds = xr.open_zarr(zarr_path)
        raw_ts = ds.NDVI.mean(dim=["x", "y"]).compute()
        clean_ts = cls.smooth_series(raw_ts)
        
        plt.figure(figsize=(15, 7))
        plt.scatter(raw_ts.time, raw_ts.values, color='gray', s=10, alpha=0.3, label="Brut")
        plt.plot(clean_ts.time, clean_ts.values, 'b-', linewidth=2, label="Lissé")
        plt.fill_between(clean_ts.time, 0, clean_ts.values, color='green', alpha=0.05)
        
        plt.title(title)
        plt.ylim(0, 1); plt.grid(True, alpha=0.2); plt.legend()
        plt.savefig(output_img)
        print(f"Graphique sauvegardé : {output_img}")
