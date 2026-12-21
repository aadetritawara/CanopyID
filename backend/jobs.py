import json
import os

import redis.asyncio as redis
from db.database import get_db
from db.models import Bird, Job, Status
from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, status
from langChain import langchain_classification_summary
from pydantic_schemas import JobCreateResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

router = APIRouter()

r = redis.Redis(
    host=os.environ.get("REDIS_HOST", "redis"),
    port=int(os.environ.get("REDIS_PORT", "6379")),
    decode_responses=True,
)

# directory shared with the worker container; overridable so tests can use a tmp dir
UPLOADS_DIR = os.environ.get("UPLOADS_DIR", "/data/uploads")


async def get_classified_birds(job_id: int, db: AsyncSession) -> list[dict]:
    """
    Helper function to query the Bird table for bird classifications related to a specific job_id.
    Called after the worker finishes classifying.
    """

    # query the Bird table for classifications related to this job_id
    query = select(
        Bird.bird_name, Bird.confidence_score, Bird.start_time, Bird.end_time
    ).where(Bird.job_id == job_id)
    birds = await db.execute(query)

    # update the Job status to summarizing
    update_query = update(Job).where(Job.id == job_id).values(status=Status.SUMMARIZING)

    await db.execute(update_query)
    await db.commit()

    return [
        dict(row) for row in birds.mappings().all()
    ]  # convert rows into plain, JSON-serializable dicts


async def update_db_with_langchain_result(
    job_id: int, error: bool, result_profile: str, db: AsyncSession
) -> None:
    """Update the Job record with the generated LangChain profile summary or an error message."""
    if error:
        query = (
            update(Job)
            .where(Job.id == job_id)
            .values(status=Status.FAILED, result_profile=result_profile)
        )
    else:
        query = (
            update(Job)
            .where(Job.id == job_id)
            .values(status=Status.COMPLETED, result_profile=result_profile)
        )

    await db.execute(query)
    await db.commit()


async def job_event_generator(job_id: int, request, db: AsyncSession):
    """
    Generate server-sent events for a given job_id by subscribing to a Redis channel.
    Yields events one at a time and streams each yield to the client.
    Function only exits when the job is done or the client disconnects.
    """
    pubsub = r.pubsub()
    # only continue once we've successfully subscribed to the Redis channel for this job_id
    await pubsub.subscribe(f"job:{job_id}")

    try:
        # upon connection, send a submission confirmation
        yield {
            "event": "submit_confirmation",
            "data": json.dumps(
                {
                    "status": "classifying",
                    "message": "Audio received! Classifying your birds...",
                }
            ),
        }

        async for message in pubsub.listen():
            if message["type"] == "subscribe":
                # Redis Pub/Sub has no history. Once Redis acknowledges the
                # subscription, check for a result committed before we joined.
                # Later notifications are already queued on this connection.
                saved = await db.scalar(select(Job.status).where(Job.id == job_id))
                await db.rollback()  # release the read transaction while waiting
                if saved not in (Status.CLASSIFIED, Status.FAILED):
                    continue
                payload = {"status": saved.value}
            elif message["type"] == "message":
                payload = json.loads(message["data"])
            else:
                continue

            # check if the frontend disconnected (tab closed, etc.)
            if await request.is_disconnected():
                break

            event_type = payload.get("status")

            if event_type == "failed":
                content = payload.get("message", "An error occurred during processing!")
                yield {
                    "event": "complete",
                    "data": json.dumps({"status": "failed", "message": content}),
                }
                break  # close the generator since the job is done

            elif event_type == "classified":
                classifications = await get_classified_birds(job_id, db)

                # sending bird classifications and sse update to frontend
                yield {
                    "event": "classified",
                    "data": json.dumps(
                        {
                            "status": "classified",
                            "message": "Bird(s) identified! Generating profile(s)...",
                            "classifications": classifications,
                        }
                    ),
                }

                # check if the frontend disconnected (tab closed, etc.)
                if await request.is_disconnected():
                    break

                # find common names of all classified birds
                unique_birds = set(
                    [classification["bird_name"] for classification in classifications]
                )

                # get additional context information (user's location, date of recording) from the Job table to feed into LangChain prompt
                query = select(Job.latitude, Job.longitude, Job.created_at).where(
                    Job.id == job_id
                )

                result = await db.execute(query)
                job_context_info = result.mappings().all()

                # call lang chain helper function with context info and unique birds to generate a summary profile of the birds in the recording
                classification_summary = await langchain_classification_summary(
                    unique_birds, job_context_info
                )

                # check if the summarized dictionary contains the 'error' key
                if "error" in classification_summary:
                    content = classification_summary["error"]
                    await update_db_with_langchain_result(
                        job_id, error=True, result_profile=content, db=db
                    )
                else:
                    content = ""
                    for bird, summary in classification_summary.items():
                        content += f"### {bird}\n{summary}\n\n"
                    await update_db_with_langchain_result(
                        job_id, error=False, result_profile=content, db=db
                    )

                # send the generated profile(s) back to the frontend as an sse update
                yield {
                    "event": "complete",
                    "data": json.dumps(
                        {
                            "status": (
                                "complete"
                                if "error" not in classification_summary
                                else "failed"
                            ),
                            "result_profile": content,
                        }
                    ),
                }

                # break the loop since the task is finished
                break
    finally:
        # clean up the Redis subscription, even if client disconnects
        await pubsub.unsubscribe(f"job:{job_id}")
        await pubsub.aclose()


@router.get("/{job_id}/stream", response_class=EventSourceResponse)
async def stream_job(job_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    """
    Endpoint for streaming server-sent events related to a specific job_id.
    The frontend will connect to this endpoint after creating a job and uploading the audio file,
    and will listen for updates on the job status, classifications, and final profile result.
    """
    return EventSourceResponse(
        job_event_generator(job_id, request, db),
        ping=15,  # ping every 15 seconds to prevent connection from being dropped due to being idle
    )


@router.post("/", response_model=JobCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_job(
    file: UploadFile,
    latitude: float | None = Form(None),
    longitude: float | None = Form(None),
    db: AsyncSession = Depends(
        get_db
    ),  # fresh db session for this request, automatically closed when done
):
    """
    Create a new job entry in the database with status PENDING, add job to Redis queue for processing, then return the job id.
    Save the uploaded audio file to the /data/uploads/ directory with a filename based on the job_id.
    """

    new_job = Job(status=Status.PENDING, latitude=latitude, longitude=longitude)
    db.add(new_job)

    try:
        await db.flush()  # get the id for the new job

        dest_path = f"{UPLOADS_DIR}/{new_job.id}.webm"

        # check if the file is a webm file (browsers append codec params, e.g. "audio/webm;codecs=opus")
        if not (file.content_type or "").startswith("audio/webm"):
            raise HTTPException(
                status_code=415,
                detail="Invalid file type. Only .webm files are accepted.",
            )

        # check file size (max 2.5MB)
        if file.size > 2.5 * 1024 * 1024:
            raise HTTPException(
                status_code=413, detail="File size exceeds the 2.5MB limit."
            )

        # save the file to the /data/uploads/ directory
        contents = await file.read()
        with open(dest_path, "wb") as f:
            f.write(contents)

        await db.commit()
        await db.refresh(new_job)

        # add the new job to the classification queue
        await r.lpush("classification_queue", new_job.id)

        return {"job_id": new_job.id}

    except HTTPException:
        await db.rollback()
        raise

    except Exception as e:
        # log the real cause; the client only ever sees the generic message
        print(f"Job creation failed: {type(e).__name__}: {e}")
        await db.rollback()
        raise HTTPException(status_code=500, detail="Job creation failed.")
