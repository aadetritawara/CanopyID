"""Exercise the real BirdNET model, PostgreSQL and Redis with deterministic inputs."""

import json
import shutil
from pathlib import Path

import psycopg2
import pytest

QUEUE_KEY = "classification_queue"


def insert_job(db_url, job_id, *, local=True):
    # Keep the range filter independent of the season when CI happens to run.
    coords = (49.2827, -123.1207) if local else (None, None)
    with psycopg2.connect(db_url) as conn, conn.cursor() as cursor:
        cursor.execute(
            """INSERT INTO jobs (id, status, latitude, longitude, created_at)
               VALUES (%s, 'PENDING', %s, %s, '2026-12-21 12:00:00+00')""",
            (job_id, *coords),
        )


@pytest.mark.parametrize(
    "name, local, minimum",
    [("SongSparrow", True, 1), ("TwoBirds", False, 2), ("Silence", True, 0)],
)
def test_worker_classifies_audio(db_url, uploads_dir, webm_audio, name, local, minimum):
    from services.birdnet_processor.worker import process_job

    insert_job(db_url, 1, local=local)
    shutil.copy(webm_audio(name), Path(uploads_dir) / "1.webm")
    process_job(1)

    with psycopg2.connect(db_url) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT status FROM jobs WHERE id = 1")
        assert cursor.fetchone() == ("CLASSIFIED",)
        cursor.execute(
            "SELECT bird_name, confidence_score, start_time, end_time FROM birds WHERE job_id = 1"
        )
        birds = cursor.fetchall()
    if not minimum:
        assert birds == []
    else:
        assert len(birds) >= minimum
        assert all(
            0.35 <= score <= 1 and 0 <= start < end for _, score, start, end in birds
        )
        if name == "SongSparrow":
            assert any(bird[0] == "Song Sparrow" for bird in birds)


def test_job_without_location_ignores_previous_location(
    db_url, uploads_dir, webm_audio
):
    from services.birdnet_processor.worker import process_job

    jobs = [(20, "SongSparrow", True), (21, "TwoBirds", False)]
    for job_id, name, local in jobs:
        insert_job(db_url, job_id, local=local)
        shutil.copy(webm_audio(name), Path(uploads_dir) / f"{job_id}.webm")
        process_job(job_id)

    with psycopg2.connect(db_url) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT bird_name FROM birds WHERE job_id = 21")
        birds = {name for (name,) in cursor.fetchall()}
    # Neither species occurs near job 20, so its filter would hide both.
    assert birds & {"Willow Tit", "Mountain Tailorbird"}


def test_worker_deletes_upload_after_processing(db_url, uploads_dir, webm_audio):
    from services.birdnet_processor.worker import process_job

    insert_job(db_url, 10)
    path = Path(uploads_dir) / "10.webm"
    shutil.copy(webm_audio("SongSparrow"), path)
    process_job(10)
    assert not path.exists()
    assert not path.with_suffix(".wav").exists()


def test_worker_marks_job_failed_when_audio_is_missing(db_url, uploads_dir):
    from services.birdnet_processor.worker import process_job

    insert_job(db_url, 11)
    process_job(11)
    with psycopg2.connect(db_url) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT status FROM jobs WHERE id = 11")
        assert cursor.fetchone() == ("FAILED",)


def test_worker_publishes_completion_to_job_channel(
    db_url, uploads_dir, webm_audio, queue
):
    from services.birdnet_processor.worker import process_job

    insert_job(db_url, 12)
    shutil.copy(webm_audio("SongSparrow"), Path(uploads_dir) / "12.webm")
    with queue.pubsub() as pubsub:
        pubsub.subscribe("job:12")
        assert pubsub.get_message(timeout=5)["type"] == "subscribe"
        process_job(12)
        message = pubsub.get_message(timeout=10)
        assert message is not None, "worker published nothing to the job channel"
        assert json.loads(message["data"])["status"] == "classified"


def test_queue_is_fifo(queue, monkeypatch):
    """Exercise the actual worker loop, stopping after three jobs."""
    from services.birdnet_processor import worker

    class QueueDrained(Exception):
        pass

    seen = []

    def record(job_id):
        seen.append(job_id)
        if len(seen) == 3:
            raise QueueDrained

    for job_id in (101, 102, 103):
        queue.lpush(QUEUE_KEY, job_id)
    monkeypatch.setattr(worker, "process_job", record)
    with pytest.raises(QueueDrained):
        worker.main()
    assert seen == [101, 102, 103]


def interrupt_job(db_url, job_id):
    """Leave a job as a worker killed mid-classification would."""
    insert_job(db_url, job_id)
    with psycopg2.connect(db_url) as conn, conn.cursor() as cursor:
        cursor.execute(
            "UPDATE jobs SET status = 'CLASSIFYING' WHERE id = %s", (job_id,)
        )


def test_worker_resumes_interrupted_job_before_waiting_jobs(db_url, queue, monkeypatch):
    from services.birdnet_processor import worker

    class QueueDrained(Exception):
        pass

    seen = []

    def record(job_id):
        seen.append(job_id)
        if queue.llen(QUEUE_KEY) == 0:
            raise QueueDrained

    interrupt_job(db_url, 201)
    insert_job(db_url, 202)
    queue.lpush(QUEUE_KEY, 202)
    monkeypatch.setattr(worker, "process_job", record)
    with pytest.raises(QueueDrained):
        worker.main()
    assert seen == [201, 202]


def test_job_interrupted_twice_fails_instead_of_looping(db_url, queue):
    from services.birdnet_processor import worker

    interrupt_job(db_url, 203)
    worker.requeue_interrupted_jobs()
    assert queue.lrange(QUEUE_KEY, 0, -1) == ["203"]

    # The worker takes the job again and dies again.
    queue.delete(QUEUE_KEY)
    with queue.pubsub() as pubsub:
        pubsub.subscribe("job:203")
        assert pubsub.get_message(timeout=5)["type"] == "subscribe"
        worker.requeue_interrupted_jobs()
        message = pubsub.get_message(timeout=5)
    assert message is not None, "an open page would wait forever"
    assert json.loads(message["data"])["status"] == "failed"
    assert queue.llen(QUEUE_KEY) == 0
    with psycopg2.connect(db_url) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT status FROM jobs WHERE id = 203")
        assert cursor.fetchone() == ("FAILED",)


def test_worker_starts_before_the_api_creates_tables():
    from services.birdnet_processor import worker

    with worker.connection.cursor() as cursor:
        cursor.execute("SET search_path TO pg_catalog")
    worker.connection.commit()
    try:
        worker.requeue_interrupted_jobs()
    finally:
        with worker.connection.cursor() as cursor:
            cursor.execute("RESET search_path")
        worker.connection.commit()
