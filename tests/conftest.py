import os
import tempfile
from pathlib import Path


_TEST_DATABASE_DIRECTORY = tempfile.TemporaryDirectory(
    prefix="twiggy-test-bootstrap-"
)
os.environ["TWIGGY_DB_PATH"] = str(
    Path(_TEST_DATABASE_DIRECTORY.name) / "bootstrap.sqlite3"
)
