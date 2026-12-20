"""Entry point for Streamlit Community Cloud. It just runs app.py.

Community Cloud looks for dependencies next to the entry point first, so this
folder's small requirements.txt is used instead of the full uv.lock. To run
the app locally, use: uv run streamlit run app.py
"""

import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parents[1] / "app.py"), run_name="__main__")
