"""Exercise Nginx, API, Redis, the shared volume, worker and PostgreSQL together."""

import json
import time

import httpx
import psycopg2
import pytest
from psycopg2.extras import RealDictCursor

pytestmark = pytest.mark.smoke

BASE_URL = "http://127.0.0.1:18080"

# Allow for a cold BirdNET startup.
CLASSIFY_TIMEOUT_SECONDS = 240
STACK_TIMEOUT_SECONDS = 120


def wait_for_stack() -> None:
    deadline = time.time() + STACK_TIMEOUT_SECONDS
    while time.time() < deadline:
        try:
            if httpx.get(f"{BASE_URL}/api/health", timeout=5).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    pytest.fail(
        f"stack did not become healthy within {STACK_TIMEOUT_SECONDS}s - "
        "check the test stack logs"
    )


def wait_for_status(db_url: str, job_id: int, target: str) -> str:
    deadline = time.time() + CLASSIFY_TIMEOUT_SECONDS
    last_status = None

    while time.time() < deadline:
        conn = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
        with conn.cursor() as cursor:
            cursor.execute("SELECT status FROM jobs WHERE id = %s;", (job_id,))
            row = cursor.fetchone()
        conn.close()

        last_status = row["status"] if row else None
        if last_status == target:
            return last_status
        if last_status == "FAILED":
            pytest.fail(f"job {job_id} failed - check the test worker logs")
        time.sleep(3)

    pytest.fail(
        f"job {job_id} stuck at {last_status} after {CLASSIFY_TIMEOUT_SECONDS}s "
        f"(expected {target})"
    )


def test_uploaded_audio_is_classified_end_to_end(db_url, webm_audio):
    # Without a stream, classification stops at CLASSIFIED.
    wait_for_stack()

    with webm_audio("SongSparrow").open("rb") as audio:
        response = httpx.post(
            f"{BASE_URL}/api/jobs/",
            files={"file": ("recording.webm", audio.read(), "audio/webm;codecs=opus")},
            data={"latitude": "49.2827", "longitude": "-123.1207"},
            timeout=30,
        )

    assert response.status_code == 201, response.text
    job_id = response.json()["job_id"]

    wait_for_status(db_url, job_id, "CLASSIFIED")

    conn = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
    with conn.cursor() as cursor:
        cursor.execute("SELECT * FROM birds WHERE job_id = %s;", (job_id,))
        birds = cursor.fetchall()
    conn.close()

    assert any(bird["bird_name"] == "Song Sparrow" for bird in birds)


def test_late_sse_connection_finishes_silent_job(db_url, webm_audio):
    wait_for_stack()
    response = httpx.post(
        f"{BASE_URL}/api/jobs/",
        files={
            "file": ("recording.webm", webm_audio("Silence").read_bytes(), "audio/webm")
        },
        timeout=30,
    )
    assert response.status_code == 201
    job_id = response.json()["job_id"]
    wait_for_status(db_url, job_id, "CLASSIFIED")

    events = []
    data = []
    with httpx.stream(
        "GET", f"{BASE_URL}/api/jobs/{job_id}/stream", timeout=30
    ) as stream:
        assert stream.status_code == 200
        assert stream.headers["content-type"].startswith("text/event-stream")
        for line in stream.iter_lines():
            if line.startswith(":"):
                pytest.fail("Expected a saved result before the first SSE heartbeat")
            if line.startswith("event: "):
                events.append(line[7:])
            if line.startswith("data: "):
                data.append(json.loads(line[6:]))
    assert events == ["submit_confirmation", "classified", "complete"]
    assert data[1]["classifications"] == []
    assert data[2] == {"status": "complete", "result_profile": ""}
    wait_for_status(db_url, job_id, "COMPLETED")


def test_nginx_accepts_recordings_up_to_the_api_limit():
    wait_for_stack()
    # Nginx rejects bodies over 1 MB by default, before the API sees them.
    response = httpx.post(
        f"{BASE_URL}/api/jobs/",
        files={"file": ("recording.webm", b"x" * 2_400_000, "audio/webm")},
        timeout=30,
    )
    assert response.status_code == 201, response.text


def test_nginx_serves_the_page():
    wait_for_stack()
    for path in ("/", "/detections"):
        response = httpx.get(f"{BASE_URL}{path}", timeout=30)
        assert response.status_code == 200
        assert 'id="startBtn"' in response.text
