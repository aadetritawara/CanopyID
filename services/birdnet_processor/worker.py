import sys

try:
    import ai_edge_litert as litert

    # birdnetlib imports LiteRT under its legacy module name.
    sys.modules["tflite_runtime"] = litert
except ImportError:
    pass

import json
import os
import subprocess

import psycopg2
import redis
from birdnetlib import Recording
from birdnetlib.analyzer import Analyzer
from psycopg2.extras import RealDictCursor

db_url = f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}@{os.environ['POSTGRES_HOST']}/{os.environ['POSTGRES_DB']}"

r = redis.Redis(
    host=os.environ.get("REDIS_HOST"),
    port=int(os.environ.get("REDIS_PORT", "6379")),
    decode_responses=True,
)

UPLOADS_DIR = os.environ.get("UPLOADS_DIR", "/data/uploads")

connection = None

try:
    connection = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
    print("Database connection successful.")
except Exception as e:
    print(f"Database connection failed: {e}")
    raise e

print("Loading BirdNET Analyzer model...")
analyzer = Analyzer()
print("Model loaded.")


def transcode_to_wav(src_path, dest_path):
    """Decode a browser recording to 48 kHz mono WAV for BirdNET."""
    subprocess.run(
        ["ffmpeg", "-y", "-i", src_path, "-ar", "48000", "-ac", "1", dest_path],
        check=True,
        capture_output=True,
    )


def publish_failure(job_id):
    """Tell a page waiting on this job that it failed."""
    r.publish(
        f"job:{job_id}",
        json.dumps(
            {
                "status": "failed",
                "message": "We couldn't analyze this audio file. It might be corrupted or too short.",
            }
        ),
    )


def process_job(current_job_id):
    global connection
    global r

    if connection.closed != 0:
        connection = psycopg2.connect(db_url, cursor_factory=RealDictCursor)

    tmp_file_path = f"{UPLOADS_DIR}/{current_job_id}.webm"
    wav_file_path = f"{UPLOADS_DIR}/{current_job_id}.wav"

    try:
        with connection.cursor() as cursor:
            update_status_query = """
                UPDATE jobs 
                SET status = 'CLASSIFYING' 
                WHERE id = %s;
            """

            cursor.execute(update_status_query, (current_job_id,))
            connection.commit()

            select_query = """
                SELECT latitude, longitude, created_at
                FROM jobs
                WHERE id = %s;
            """

            cursor.execute(select_query, (current_job_id,))
            job_info = cursor.fetchone()

            if job_info is None:
                raise Exception(f"Job ID {current_job_id} not found in database.")

            transcode_to_wav(tmp_file_path, wav_file_path)

            # birdnetlib keeps the last location's species list until told otherwise.
            analyzer.custom_species_list = []

            # Seasonal filtering requires coordinates and an observation date.
            recording = Recording(
                analyzer,
                wav_file_path,
                lat=job_info["latitude"],
                lon=job_info["longitude"],
                date=job_info["created_at"],
                min_conf=0.35,
            )
            recording.analyze()
            print(f"Found {len(recording.detections)} detections.")

            insert_query = """
                INSERT INTO birds (job_id, bird_name, confidence_score, start_time, end_time) 
                VALUES (%s, %s, %s, %s, %s)
            """

            for detection in recording.detections:
                cursor.execute(
                    insert_query,
                    (
                        current_job_id,
                        detection["common_name"],
                        detection["confidence"],
                        detection["start_time"],
                        detection["end_time"],
                    ),
                )

            update_job_query = """
                            UPDATE jobs 
                            SET status = 'CLASSIFIED' 
                            WHERE id = %s;
                        """
            cursor.execute(update_job_query, (current_job_id,))

            connection.commit()
            print("Successfully saved all detections to database.")

            try:
                r.publish(
                    f"job:{current_job_id}",
                    json.dumps(
                        {
                            "status": "classified",
                            "message": "Classification complete.",
                        }
                    ),
                )
            except (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError):
                print("Redis connection lost. Reconnecting...")
                r = redis.Redis(
                    host=os.environ.get("REDIS_HOST"),
                    port=int(os.environ.get("REDIS_PORT", "6379")),
                    decode_responses=True,
                )

                r.publish(
                    f"job:{current_job_id}",
                    json.dumps(
                        {
                            "status": "classified",
                            "message": "Classification complete.",
                        }
                    ),
                )

    except Exception as e:
        print(f"Error classifying {current_job_id}: {e}")

        if connection:
            connection.rollback()
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE jobs SET status = 'FAILED' WHERE id = %s;",
                        (current_job_id,),
                    )
                connection.commit()

            except Exception as db_err:
                print(f"Failed to update job status to 'failed': {db_err}")
        try:
            publish_failure(current_job_id)
        except Exception as redis_err:
            print(f"Failed to publish error to Redis: {redis_err}")
    finally:
        for path in (tmp_file_path, wav_file_path):
            if path and os.path.exists(path):
                os.remove(path)
                print(f"Deleted temporary file {path}")


def requeue_interrupted_jobs():
    """Give jobs cut off by a worker restart one more attempt."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM jobs WHERE status = 'CLASSIFYING'")
            interrupted = [row["id"] for row in cursor.fetchall()]
    except psycopg2.errors.UndefinedTable:
        # On first startup the API may not have created the tables yet.
        interrupted = []
    connection.rollback()

    for job_id in interrupted:
        # A recording that crashes the worker must not restart it forever.
        if r.set(f"requeued:{job_id}", 1, nx=True, ex=86400):
            print(f"Requeueing interrupted job {job_id}")
            r.rpush("classification_queue", job_id)  # next in line for BRPOP
            continue

        print(f"Job {job_id} was interrupted twice, marking it failed")
        with connection.cursor() as cursor:
            cursor.execute("UPDATE jobs SET status = 'FAILED' WHERE id = %s", (job_id,))
        connection.commit()
        publish_failure(job_id)
        for extension in ("webm", "wav"):
            path = f"{UPLOADS_DIR}/{job_id}.{extension}"
            if os.path.exists(path):
                os.remove(path)


def main():
    """Block on the Redis queue and classify each job as it arrives."""
    requeue_interrupted_jobs()
    print("Worker ready, waiting for jobs...")
    while True:
        try:
            # BRPOP pairs with LPUSH to preserve FIFO order.
            queued = r.brpop("classification_queue", timeout=30)
        except redis.exceptions.TimeoutError:
            # Socket and BRPOP timeouts can expire together on an idle queue.
            continue
        except redis.exceptions.ConnectionError:
            print("Redis connection lost while waiting for jobs. Retrying...")
            continue

        if queued is None:
            continue

        process_job(int(queued[1]))


if __name__ == "__main__":
    main()
