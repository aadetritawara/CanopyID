from fastapi import FastAPI
from contextlib import asynccontextmanager

from db.database import engine, Base
from db.models import Job, Status
import jobs

@asynccontextmanager
async def lifespan(app: FastAPI):
    # run on startup
    print("Starting up: Creating database tables...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("Tables created successfully.")
    
    yield  # app running and accepting requests

    # run on shutdown
    await engine.dispose()  # clean up db connections

app = FastAPI(lifespan=lifespan)

@app.get("/api/health")
def health_check():
    return {"status": "CanopyID API is operational"}


app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])