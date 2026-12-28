# CanopyID

Record up to 60 seconds of birdsong in your browser. BirdNET identifies likely species and shows when each was heard. CanopyID uses Wikipedia and Groq to generate short bird profiles.

## Run locally

1. Start Docker Desktop (or Docker Engine with Compose).
2. Create `.env.dev` in the repo root if it's missing. Replace the placeholders with your local settings and a [Groq API key](https://console.groq.com/keys) for bird profiles.

   ```dotenv
   POSTGRES_USER=<database-user>
   POSTGRES_PASSWORD=<database-password>
   POSTGRES_DB=<database-name>
   GROQ_API_KEY=<groq-api-key>
   WIKIPEDIA_USER_AGENT=<app-name/version (contact-email)>

   # Optional LangSmith tracing
   LANGSMITH_TRACING=false
   LANGSMITH_API_KEY=
   # LANGSMITH_ENDPOINT=<regional-api-url>
   # LANGSMITH_PROJECT=<tracing-project-name>
   ```

   To enable tracing, set `LANGSMITH_TRACING=true`, fill in `LANGSMITH_API_KEY`, and uncomment and set the endpoint and project for your workspace. Without a project name, traces go to `default`. Traces can include recording coordinates.

3. From the repo root, run `docker compose up --build`. The first build downloads the BirdNET model.
4. Open [localhost](http://localhost) and allow microphone access.

Press Ctrl+C to stop. Run `docker compose down` to remove the containers.

**After changing API keys or tracing settings** in `.env.dev`, run `docker compose up -d --no-deps --force-recreate backend` then `docker compose restart nginx`. Restarting the backend alone keeps its old environment. Submit a new recording to test; failed jobs don't retry automatically.

## Database job statuses

Each upload creates one `jobs` row. Each detection creates one `birds` row linked by `birds.job_id = jobs.id`. **`COMPLETED` can mean zero detections.**

| `jobs.status` | Meaning |
| --- | --- |
| `PENDING` | Upload saved; waiting for the worker. |
| `CLASSIFYING` | The worker is converting the audio and running BirdNET. |
| `CLASSIFIED` | BirdNET finished and the worker saved any detections. |
| `SUMMARIZING` | The backend is preparing a profile for each distinct species. |
| `COMPLETED` | Processing succeeded. With no detections, the profile is empty. |
| `FAILED` | Processing failed. If only profile generation failed, detections are still saved. |

## SSE live progress updates

| Stage | User sees |
| --- | --- |
| Submitting | Submitting your recording… |
| Uploaded | Listening for bird calls… |
| Classifying | Audio received! Classifying your birds... |
| Classified | Bird(s) identified! Generating profile(s)... |
| No detections | No bird calls were detected in this recording. |
| Completed | Bird profiles and images appear |
| Failed | An error message describing the failure |

The first two messages come from the browser. The remaining updates use server-sent events from `/api/jobs/{job_id}/stream`.

Keep the page open while profiles load. **Retry** closes the stream and returns to a fresh recorder.
