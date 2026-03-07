import folium
from folium.plugins import Draw
import webbrowser
from pathlib import Path
import os
import json
from flask import Flask, request, jsonify
from flask_cors import CORS
import threading
import time
import geopandas as gpd
from shapely.geometry import shape

class MapDrawer:
    """
    Gère une carte interactive avec un micro-serveur pour récupérer 
    automatiquement les dessins de l'utilisateur.
    """
    
    def __init__(self, date_range: str):
        self.date_range = date_range
        self.app = Flask(__name__)
        CORS(self.app)
        self.server_thread = None
        self.received_data = None
        
        # Route pour recevoir le dessin
        @self.app.route('/save', methods=['POST'])
        def save_parcel():
            self.received_data = request.json
            print("\n--- Géométrie reçue du navigateur ! ---")
            self._save_to_input(self.received_data)
            return jsonify({"status": "ok", "message": "Parcelle enregistrée dans input/"})

    def _save_to_input(self, geojson_data):
        """Convertit le GeoJSON reçu en GPKG dans le dossier input."""
        try:
            # On transforme le GeoJSON brut en GeoDataFrame
            features = geojson_data.get('features', [])
            if not features:
                return
            
            # On prend la dernière forme dessinée
            last_feature = features[-1]
            geom = shape(last_feature['geometry'])
            
            gdf = gpd.GeoDataFrame([{'id': 'drawn_parcel', 'geometry': geom}], crs="EPSG:4326")
            
            output_folder = Path(f"input/{self.date_range}")
            output_folder.mkdir(parents=True, exist_ok=True)
            output_path = output_folder / "user_drawn.gpkg"
            
            gdf.to_file(output_path, driver="GPKG")
            print(f"Succès ! La parcelle a été enregistrée ici : {output_path}")
            print("Vous pouvez maintenant fermer votre navigateur et lancer le traitement.")
            
        except Exception as e:
            print(f"Erreur lors de l'enregistrement : {e}")

    def run(self):
        """Lance la carte et le serveur."""
        # 1. Générer la carte avec le script JS de rappel (callback)
        m = folium.Map(location=[43.60, 1.44], zoom_start=12)
        folium.TileLayer(
            tiles='https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
            attr='Esri', name='Esri Satellite'
        ).add_to(m)

        draw = Draw(
            export=True, # On remet le bouton export manuel pour la sécurité
            filename='ma_parcelle_back_up.geojson',
            position='topleft',
            draw_options={'polyline':False,'rectangle':True,'circle':False,'circlemarker':False,'marker':False,'polygon':True}
        )
        draw.add_to(m)

        # Injection du script magique qui envoie les données à Python
        custom_js = """
        <script>
        window.addEventListener('load', function() {
            // On cherche l'objet map de leaflet dans le scope global
            var map_element = document.querySelector('.folium-map');
            var map_id = map_element.id;
            var map = window[map_id];
            
            map.on('draw:created', function (e) {
                var type = e.layerType,
                    layer = e.layer;
                
                var data = layer.toGeoJSON();
                var collection = {
                    "type": "FeatureCollection",
                    "features": [data]
                };
                
                console.log("Envoi de la géométrie au serveur Python...");
                
                fetch('http://127.0.0.1:5000/save', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(collection)
                })
                .then(response => response.json())
                .then(result => {
                    alert("Succès : Parcelle enregistrée dans le dossier input/ !\\nVous pouvez maintenant fermer cet onglet.");
                })
                .catch(error => {
                    console.error('Erreur:', error);
                    alert("Erreur lors de l'envoi à Python. Vérifiez le terminal.");
                });
            });
        });
        </script>
        """
        
        m.get_root().html.add_child(folium.Element(custom_js))
        
        map_path = "draw_map.html"
        m.save(map_path)
        
        # 2. Lancer le serveur dans un thread séparé
        print(f"Serveur d'écoute lancé sur http://127.0.0.1:5000")
        server_thread = threading.Thread(target=lambda: self.app.run(port=5000, debug=False, use_reloader=False))
        server_thread.daemon = True
        server_thread.start()
        
        # 3. Ouvrir le navigateur
        webbrowser.open('file://' + os.path.realpath(map_path))
        
        # 4. Garder le script en vie tant qu'on n'a pas reçu de données (ou Ctrl+C)
        print("En attente de votre dessin (Ctrl+C pour arrêter)...")
        try:
            while self.received_data is None:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nArrêt du serveur.")
