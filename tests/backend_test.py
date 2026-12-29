import os

import jobs
import psycopg2
import pytest
from db.database import engine
from httpx import ASGITransport, AsyncClient
from main import app
from psycopg2.extras import RealDictCursor

QUEUE_KEY = "classification_queue"
UPLOAD_URL = "/api/jobs/"


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        # Pooled connections belong to the current test's event loop.
        await jobs.r.aclose()
        await engine.dispose()


def webm_upload(content: bytes = b"fake webm bytes", content_type: str = "audio/webm"):
    return {"file": ("recording.webm", content, content_type)}


async def test_health_check(client):
    response = await client.get("/api/health")
    assert response.status_code == 200


async def test_upload_creates_job_writes_file_and_queues_work(
    client, queue, uploads_dir, db_url
):
    response = await client.post(
        UPLOAD_URL,
        files=webm_upload(),
        data={"latitude": "49.2827", "longitude": "-123.1207"},
    )

    assert response.status_code == 201
    job_id = response.json()["job_id"]

    assert os.path.exists(f"{uploads_dir}/{job_id}.webm")
    assert queue.lrange(QUEUE_KEY, 0, -1) == [str(job_id)]

    conn = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
    with conn.cursor() as cursor:
        cursor.execute(
            "SELECT status, latitude, longitude FROM jobs WHERE id = %s;", (job_id,)
        )
        job = cursor.fetchone()
    conn.close()

    assert job["status"] == "PENDING"
    assert job["latitude"] == pytest.approx(49.2827)
    assert job["longitude"] == pytest.approx(-123.1207)


# Chrome and Safari label their recordings differently.
@pytest.mark.parametrize(
    "content_type", ["audio/webm;codecs=opus", "audio/mp4; codecs=mp4a.40.2"]
)
async def test_upload_accepts_browser_recordings(client, queue, content_type):
    response = await client.post(
        UPLOAD_URL, files=webm_upload(content_type=content_type)
    )
    assert response.status_code == 201


async def test_upload_rejects_other_audio(client, queue, db_url):
    response = await client.post(
        UPLOAD_URL, files=webm_upload(content_type="audio/mpeg")
    )
    assert response.status_code == 415

    assert queue.llen(QUEUE_KEY) == 0

    conn = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS count FROM jobs;")
        assert cursor.fetchone()["count"] == 0
    conn.close()


async def test_upload_rejects_oversized_file(client, queue):
    oversized = b"x" * (3 * 1024 * 1024)  # limit is 2.5MB
    response = await client.post(UPLOAD_URL, files=webm_upload(content=oversized))

    assert response.status_code == 413
    assert queue.llen(QUEUE_KEY) == 0


@pytest.mark.parametrize("groq_fails", [False, True], ids=["success", "groq-error"])
async def test_live_profile_stream(client, queue, db_url, monkeypatch, groq_fails):
    import asyncio
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import langChain
    from db.database import SessionLocal

    wiki = AsyncMock(return_value="A small brown bird.")
    model = AsyncMock(return_value="**Habitat**: Brush.")
    if groq_fails:
        model.side_effect = RuntimeError("private provider detail")
    monkeypatch.setattr(langChain, "search_wikipedia", wiki)
    monkeypatch.setattr(langChain, "chain", SimpleNamespace(ainvoke=model))

    response = await client.post(UPLOAD_URL, files=webm_upload())
    job_id = response.json()["job_id"]
    request = SimpleNamespace(is_disconnected=AsyncMock(return_value=False))
    async with SessionLocal() as db:
        # Publish after the status lookup to exercise live delivery, not recovery.
        ready = asyncio.Event()
        read_status = db.scalar

        async def initial_read(query):
            status = await read_status(query)
            ready.set()
            return status

        monkeypatch.setattr(db, "scalar", initial_read)
        stream = jobs.job_event_generator(job_id, request, db)
        assert (await anext(stream))["event"] == "submit_confirmation"

        next_event = asyncio.create_task(anext(stream))
        await asyncio.wait_for(ready.wait(), 5)
        with psycopg2.connect(db_url) as conn, conn.cursor() as cursor:
            cursor.execute(
                """INSERT INTO birds (job_id,bird_name,confidence_score,start_time,end_time)
                   VALUES (%s,'Song Sparrow',0.9,0,3), (%s,'Song Sparrow',0.8,3,6)""",
                (job_id, job_id),
            )
            cursor.execute("UPDATE jobs SET status='CLASSIFIED' WHERE id=%s", (job_id,))
        assert queue.publish(f"job:{job_id}", '{"status":"classified"}') == 1
        classified = await asyncio.wait_for(next_event, 5)
        assert classified["event"] == "classified"
        assert len(json.loads(classified["data"])["classifications"]) == 2
        complete = await asyncio.wait_for(anext(stream), 5)
        await stream.aclose()
    assert complete["event"] == "complete"
    payload = json.loads(complete["data"])
    wiki.assert_awaited_once_with("Song Sparrow")
    model.assert_awaited_once()
    assert payload["status"] == ("failed" if groq_fails else "complete")
    if groq_fails:
        assert "couldn't generate" in payload["result_profile"]
        assert "private provider detail" not in complete["data"]
    else:
        assert "### Song Sparrow" in payload["result_profile"]
        assert "**Habitat**: Brush." in payload["result_profile"]
    with psycopg2.connect(db_url) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT status, result_profile FROM jobs WHERE id=%s", (job_id,))
        assert cursor.fetchone() == (
            "FAILED" if groq_fails else "COMPLETED",
            payload["result_profile"],
        )


async def test_blank_profile_is_reported_as_a_failure(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import langChain

    # A reasoning model can spend its whole token budget before answering.
    monkeypatch.setattr(
        langChain, "search_wikipedia", AsyncMock(return_value="A bird.")
    )
    monkeypatch.setattr(
        langChain, "chain", SimpleNamespace(ainvoke=AsyncMock(return_value=" \n"))
    )
    context = [{"latitude": None, "longitude": None, "created_at": None}]

    result = await langChain.langchain_classification_summary({"Song Sparrow"}, context)

    assert "couldn't generate" in result["error"]
