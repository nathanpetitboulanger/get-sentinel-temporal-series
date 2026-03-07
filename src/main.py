import argparse
from pathlib import Path
from src.config import load_config
from src.processor import SentinelProcessor
from src.data_manager import DataManager
from src.visualization import Visualizer
from src.interactive_map import MapDrawer

def main():
    parser = argparse.ArgumentParser(description="Sat-Sentinel : Pipeline de traitement Sentinel-2")
    parser.add_argument("action", choices=["fetch", "draw", "app", "process", "plot", "full"], help="Action à réaliser")
    parser.add_argument("--place", default="Beauvais, France", help="Lieu pour fetch OSM ou centrer la carte")
    parser.add_argument("--dates", default="2023-01-01_2023-12-31", help="Plage de dates YYYY-MM-DD_YYYY-MM-DD")
    parser.add_argument("--zarr", default="output/cube.zarr", help="Chemin du cube Zarr")
    parser.add_argument("--file", help="Chemin vers le fichier GeoJSON à importer (ex: ~/Downloads/ma_parcelle_perso.geojson)")
    
    args = parser.parse_args()
    config = load_config()
    
    if args.action == "fetch":
        DataManager.fetch_osm_parcels(args.place, args.dates)
        
    elif args.action == "draw":
        drawer = MapDrawer(args.dates)
        drawer.run()
        
    elif args.action == "app":
        import os
        import sys
        print("Lancement de l'interface Streamlit...")
        # On remplace le processus actuel par streamlit pour éviter les conflits de contexte
        cmd = ["streamlit", "run", "src/app.py"]
        os.execvp("streamlit", cmd)
        
    elif args.action == "process":
        processor = SentinelProcessor(config)
        folder = Path(f"input/{args.dates}")
        if Path(args.zarr).suffix == ".zarr":
            processor.process_to_zarr(folder, Path(args.zarr))
        else:
            # Mode Parquet par défaut si pas suffixe .zarr
            processor.process_date_folder(folder)
        processor.close()
        
    elif args.action == "plot":
        output_img = Path(args.zarr).with_suffix(".png")
        # Titre dynamique : soit le lieu précisé, soit le nom du fichier
        title = args.place if args.place != "Beauvais, France" else f"Analyse : {Path(args.zarr).stem}"
        Visualizer.plot_ndvi(args.zarr, str(output_img), title)

    elif args.action == "full":
        # Enchaînement complet
        DataManager.fetch_osm_parcels(args.place, args.dates)
        processor = SentinelProcessor(config)
        processor.process_to_zarr(Path(f"input/{args.dates}"), Path(args.zarr))
        processor.close()
        Visualizer.plot_ndvi(args.zarr, str(Path(args.zarr).with_suffix(".png")))

if __name__ == "__main__":
    main()
