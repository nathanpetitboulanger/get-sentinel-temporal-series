import osmnx as ox
import geopandas as gpd
import pyogrio
from pathlib import Path
from typing import Optional

class DataManager:
    """
    Gère la récupération des géométries (OSM, RPG) et l'organisation des dossiers input.
    """
    
    @staticmethod
    def fetch_osm_parcels(place_name: str, date_range: str, count: int = 5) -> Path:
        """Récupère des parcelles agricoles réelles via OpenStreetMap."""
        print(f"--- Récupération OSM pour : {place_name} ---")
        tags = {"landuse": "farmland"}
        gdf = ox.features_from_place(place_name, tags)
        gdf = gdf[gdf.geometry.type.isin(['Polygon', 'MultiPolygon'])].copy()
        
        # Aire et tri
        gdf_proj = gdf.to_crs("EPSG:3857")
        gdf['area'] = gdf_proj.geometry.area
        gdf = gdf.sort_values('area', ascending=False).head(count)
        
        # Nettoyage index et ID
        gdf = gdf.reset_index(drop=True)
        if 'id' in gdf.columns: gdf = gdf.drop(columns=['id'])
        gdf['id'] = [f"osm_{i}" for i in range(len(gdf))]
        
        output_folder = Path(f"input/{date_range}")
        output_folder.mkdir(parents=True, exist_ok=True)
        output_path = output_folder / f"osm_{place_name.split(',')[0].lower()}.gpkg"
        gdf[['id', 'geometry']].to_file(output_path, driver="GPKG")
        
        print(f"Succès : {output_path}")
        return output_folder

    @staticmethod
    def extract_rpg_sample(gpkg_path: str, date_range: str, culture_code: str = 'BTH', count: int = 10) -> Optional[Path]:
        """Extrait un échantillon du RPG officiel local."""
        print(f"--- Extraction RPG ({culture_code}) ---")
        try:
            gdf = pyogrio.read_dataframe(
                gpkg_path,
                layer='RPG_Parcelles',
                where=f"code_cultu = '{culture_code}' AND surf_parc >= 1 AND surf_parc <= 4",
                max_features=count
            )
            if gdf.empty: return None

            gdf = gdf.rename(columns={'id_parcel': 'id'}).to_crs("EPSG:4326")
            
            output_folder = Path(f"input/{date_range}")
            output_folder.mkdir(parents=True, exist_ok=True)
            output_path = output_folder / f"rpg_sample_{culture_code.lower()}.gpkg"
            gdf[['id', 'geometry']].to_file(output_path, driver="GPKG")
            
            print(f"Succès : {output_path}")
            return output_folder
        except Exception as e:
            print(f"Erreur extraction RPG : {e}")
            return None

    @staticmethod
    def import_geojson(geojson_path: str, date_range: str, parcel_name: str = "perso_1") -> Optional[Path]:
        """Importe un GeoJSON (dessiné par l'utilisateur) et le convertit en GPKG."""
        print(f"--- Importation de la parcelle dessinée : {geojson_path} ---")
        try:
            gdf = gpd.read_file(geojson_path)
            
            if gdf.empty:
                print("Le fichier GeoJSON est vide.")
                return None
                
            # Nettoyage et formatage
            gdf = gdf[gdf.geometry.type.isin(['Polygon', 'MultiPolygon'])].copy()
            gdf = gdf.reset_index(drop=True)
            gdf['id'] = [f"{parcel_name}_{i}" for i in range(len(gdf))]
            
            # Sauvegarde
            output_folder = Path(f"input/{date_range}")
            output_folder.mkdir(parents=True, exist_ok=True)
            output_path = output_folder / f"{parcel_name}.gpkg"
            
            gdf[['id', 'geometry']].to_file(output_path, driver="GPKG")
            print(f"Succès ! Parcelle importée dans {output_path}")
            return output_folder
            
        except Exception as e:
            print(f"Erreur lors de l'importation : {e}")
            return None
