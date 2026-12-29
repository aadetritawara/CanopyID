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

UPLOADS_DIR = os.environ.get("UPLOADS_DIR", "/data/uploads")


async def get_classified_birds(job_id: int, db: AsyncSession) -> list[dict]:
    """Return detections and advance the job to SUMMARIZING."""

    query = select(
        Bird.bird_name, Bird.confidence_score, Bird.start_time, Bird.end_time
    ).where(Bird.job_id == job_id)
    birds = await db.execute(query)

    update_query = update(Job).where(Job.id == job_id).values(status=Status.SUMMARIZING)

    await db.execute(update_query)
    await db.commit()

    return [dict(row) for row in birds.mappings().all()]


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
    """Stream job updates until completion or client disconnect."""
    pubsub = r.pubsub()
    await pubsub.subscribe(f"job:{job_id}")

    try:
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
                # Read after subscribing: Redis Pub/Sub does not replay earlier results.
                saved = await db.scalar(select(Job.status).where(Job.id == job_id))
                await db.rollback()  # release the read transaction while waiting
                if saved not in (Status.CLASSIFIED, Status.FAILED):
                    continue
                payload = {"status": saved.value}
            elif message["type"] == "message":
                payload = json.loads(message["data"])
            else:
                continue

            if await request.is_disconnected():
                break

            event_type = payload.get("status")

            if event_type == "failed":
                content = payload.get("message", "An error occurred during processing!")
                yield {
                    "event": "complete",
                    "data": json.dumps({"status": "failed", "message": content}),
                }
                break

            elif event_type == "classified":
                classifications = await get_classified_birds(job_id, db)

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

                if await request.is_disconnected():
                    break

                unique_birds = set(
                    [classification["bird_name"] for classification in classifications]
                )

                query = select(Job.latitude, Job.longitude, Job.created_at).where(
                    Job.id == job_id
                )

                result = await db.execute(query)
                job_context_info = result.mappings().all()

                classification_summary = await langchain_classification_summary(
                    unique_birds, job_context_info
                )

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

                break
    finally:
        await pubsub.unsubscribe(f"job:{job_id}")
        await pubsub.aclose()


@router.get("/{job_id}/stream", response_class=EventSourceResponse)
async def stream_job(job_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    """Stream classification and profile results for an upload."""
    return EventSourceResponse(
        job_event_generator(job_id, request, db),
        ping=15,
    )


@router.post("/", response_model=JobCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_job(
    file: UploadFile,
    latitude: float | None = Form(None),
    longitude: float | None = Form(None),
    db: AsyncSession = Depends(get_db),
):
    """Save a browser recording and queue it for classification."""

    new_job = Job(status=Status.PENDING, latitude=latitude, longitude=longitude)
    db.add(new_job)

    try:
        await db.flush()

        # ffmpeg reads the real format from the contents, so MP4 can use this name too.
        dest_path = f"{UPLOADS_DIR}/{new_job.id}.webm"

        if not (file.content_type or "").startswith(("audio/webm", "audio/mp4")):
            raise HTTPException(
                status_code=415,
                detail="Invalid file type. Only WebM and MP4 audio are accepted.",
            )

        if file.size > 2.5 * 1024 * 1024:
            raise HTTPException(
                status_code=413, detail="File size exceeds the 2.5MB limit."
            )

        contents = await file.read()
        with open(dest_path, "wb") as f:
            f.write(contents)

        await db.commit()
        await db.refresh(new_job)

        await r.lpush("classification_queue", new_job.id)

        return {"job_id": new_job.id}

    except HTTPException:
        await db.rollback()
        raise

    except Exception as e:
        print(f"Job creation failed: {type(e).__name__}: {e}")
        await db.rollback()
        raise HTTPException(status_code=500, detail="Job creation failed.")
