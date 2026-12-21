"""Local and CI tests use only the disposable services from compose.test.yml."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg2
import pytest
import redis

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

# Set these before importing the application: its connections are module globals.
# Do not inherit database details, tracing, upload paths or API keys from dev.
for line in (ROOT / "tests/test.env").read_text().splitlines():
    if line and not line.startswith("#"):
        key, value = line.split("=", 1)
        os.environ[key] = value

uploads = tempfile.TemporaryDirectory(prefix="canopy-test-")
os.environ.update(
    POSTGRES_HOST="127.0.0.1:15432",
    REDIS_HOST="127.0.0.1",
    REDIS_PORT="16379",
    LANGCHAIN_TRACING_V2="false",
    UPLOADS_DIR=uploads.name,
)
DB_URL = "postgresql://canopy_test:canopy_test@127.0.0.1:15432/canopy_test"


@pytest.fixture(scope="session")
def db_url():
    return DB_URL


@pytest.fixture(scope="session")
def uploads_dir():
    return uploads.name


@pytest.fixture(scope="session", autouse=True)
def create_tables(request):
    # For smoke tests, the running API owns the schema and startup.
    if all(item.get_closest_marker("smoke") for item in request.session.items):
        return
    import db.models  # noqa: F401
    from db.database import Base
    from sqlalchemy import create_engine

    engine = create_engine(DB_URL)
    Base.metadata.create_all(engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_database(request, create_tables):
    # Smoke tests use the exact returned job IDs; never race a live worker.
    if request.node.get_closest_marker("smoke"):
        return
    conn = psycopg2.connect(DB_URL)
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute("SELECT current_database(), current_user")
            if cursor.fetchone() != ("canopy_test", "canopy_test"):
                pytest.fail("Refusing to clear a non-test database")
            cursor.execute("TRUNCATE birds, jobs RESTART IDENTITY")
    finally:
        conn.close()


@pytest.fixture
def queue():
    with redis.Redis(host="127.0.0.1", port=16379, decode_responses=True) as client:
        client.delete("classification_queue")
        yield client
        client.delete("classification_queue")


@pytest.fixture(scope="session")
def webm_audio(tmp_path_factory):
    """Encode real WebM/Opus like the browser rather than renaming MP3 bytes."""
    dest = tmp_path_factory.mktemp("recordings")

    def encode(name):
        output = dest / f"{name}.webm"
        if not output.exists():
            source = ROOT / "tests/test_assets" / f"{name}.mp3"
            filters = []
            if name == "SongSparrow":
                # Center this short clip in BirdNET's first 3-second window.
                # A local alternative recording can be supplied without committing it.
                if os.getenv("CANOPY_SPARROW_FIXTURE"):
                    source = Path(os.environ["CANOPY_SPARROW_FIXTURE"])
                else:
                    filters = ["-af", "adelay=1000:all=1,apad=whole_dur=6"]
            subprocess.run(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-i",
                    str(source),
                    "-vn",
                    *filters,
                    "-c:a",
                    "libopus",
                    "-b:a",
                    "96k",
                    str(output),
                ],
                check=True,
            )
        return output

    return encode
