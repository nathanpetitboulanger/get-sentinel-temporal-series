import os
import sys

if __name__ == "__main__":
    print("🚀 Starting Sat-Sentinel Interactive App...")
    # Remplacer le processus actuel par Streamlit pour éviter les conflits de contexte
    cmd = ["streamlit", "run", "src/app.py"]
    os.execvp("streamlit", cmd)
