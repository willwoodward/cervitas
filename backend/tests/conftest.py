import os
import tempfile
from pathlib import Path

# Isolated database for the test session (boundaries still come from data/boundaries).
_tmp = Path(tempfile.mkdtemp(prefix="cervitas-test-"))
os.environ["CERVITAS_DB"] = str(_tmp / "test.db")
os.environ["CERVITAS_ADMIN_TOKEN"] = "test-admin"
os.environ.setdefault("CERVITAS_LLM", "off")
