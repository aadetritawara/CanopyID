import sys

try:
    import ai_edge_litert as litert

    # creates a fake tflite_runtime module in memory
    # so when birdnetlib does 'import tflite_runtime', it gets LiteRT instead.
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

# directory shared with the backend container; overridable so tests can use a tmp dir
UPLOADS_DIR = os.environ.get("UPLOADS_DIR", "/data/uploads")

connection = None

try:
    connection = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
    print("Database connection successful.")
except Exception as e:
    print(f"Database connection failed: {e}")
    raise e

# Load and initialize the BirdNET-Analyzer models
print("Loading BirdNET Analyzer model...")
analyzer = Analyzer()
print("Model loaded.")


def transcode_to_wav(src_path, dest_path):
    """
    Convert the browser's recording to WAV before analysis.

    librosa reads audio through libsndfile, which handles wav/flac/mp3 but not
    the webm/opus that MediaRecorder produces, so ffmpeg has to bridge the gap.
    """
    subprocess.run(
        ["ffmpeg", "-y", "-i", src_path, "-ar", "48000", "-ac", "1", dest_path],
        check=True,
        capture_output=True,
    )


def process_job(current_job_id):
    global connection
    global r

    # reconnect if connection dropped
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

            # Latitude/longitude plus a date switch on BirdNET's species range
            # model, which discards detections that don't occur at this place in
            # this season. Both coordinates and either date or week_48 are
            # required for it to engage; when the user denied location access we
            # pass None and the analyzer falls back to the global species list.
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

            # after inserting all detections, update the Job status to 'CLASSIFIED'
            update_job_query = """
                            UPDATE jobs 
                            SET status = 'CLASSIFIED' 
                            WHERE id = %s;
                        """
            cursor.execute(update_job_query, (current_job_id,))

            connection.commit()
            print("Successfully saved all detections to database.")

            try:
                # publish to Redis stream for SSE updates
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

                # try publishing again after reconnecting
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

        # roll back the transaction if anything fails to prevent partial data
        if connection:
            connection.rollback()
            try:
                # update job status to 'failed' in case of any processing error
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE jobs SET status = 'FAILED' WHERE id = %s;",
                        (current_job_id,),
                    )
                connection.commit()

            except Exception as db_err:
                print(f"Failed to update job status to 'failed': {db_err}")
        try:
            r.publish(
                f"job:{current_job_id}",
                json.dumps(
                    {
                        "status": "failed",
                        "message": "We couldn't analyze this audio file. It might be corrupted or too short.",
                    }
                ),
            )
        except Exception as redis_err:
            print(f"Failed to publish error to Redis: {redis_err}")
    finally:
        # clean up the upload and its transcoded copy
        for path in (tmp_file_path, wav_file_path):
            if path and os.path.exists(path):
                os.remove(path)
                print(f"Deleted temporary file {path}")


def main():
    """Block on the Redis queue and classify each job as it arrives."""
    print("Worker ready, waiting for jobs...")
    while True:
        try:
            # LPUSH + BRPOP pop from opposite ends, so the longest-waiting job
            # goes first. The timeout makes an idle wait return None instead of
            # holding one socket open indefinitely, which Docker's network
            # eventually drops out from under us.
            queued = r.brpop("classification_queue", timeout=30)
        except redis.exceptions.TimeoutError:
            # the socket read deadline and the 30s BRPOP deadline race each
            # other; nothing is wrong, there just wasn't any work
            continue
        except redis.exceptions.ConnectionError:
            print("Redis connection lost while waiting for jobs. Retrying...")
            continue

        if queued is None:
            continue  # nothing queued in this window, keep waiting

        process_job(int(queued[1]))


# guarded so tests can import process_job without entering the blocking loop
if __name__ == "__main__":
    main()
