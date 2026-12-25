import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path / "data"))
    from nexus import config, db
    config.reset_cache()
    connection = db.init()
    yield connection
    connection.close()


@pytest.fixture()
def seeded(conn):
    from nexus.curriculum import Curriculum
    from nexus.lexicon import LexiconImporter
    Curriculum().install(conn)
    importer = LexiconImporter(conn)
    importer.import_seed()
    importer.validate_lexicon()
    return conn
