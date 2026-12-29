# CanopyID

Record up to 60 seconds of birdsong in your browser. BirdNET identifies likely species and shows when each was heard. CanopyID uses Wikipedia and Groq to generate short bird profiles.

![Recording birdsong, then viewing and replaying the birds CanopyID detected](docs/demo.gif)

_Demo recorded on AWS EC2._

## How it works

1. The browser records audio and uploads it through Nginx to a FastAPI backend. The frontend is TypeScript, built with Vite and Tailwind CSS.
2. The backend saves the recording, creates a job in PostgreSQL and adds it to a Redis queue.
3. A separate Python worker converts the audio with ffmpeg, runs BirdNET and saves the detections to PostgreSQL. If you share your location, BirdNET uses it with the date to rule out birds unlikely in that area and season.
4. The backend looks up each species on Wikipedia, and a Groq-hosted language model turns that into a short profile using LangChain. The browser gets the bird photos directly from Wikipedia.
5. Progress and results stream to the open page as server-sent events.

![Architecture: the browser reaches FastAPI through Nginx; Redis queues jobs for the BirdNET worker; PostgreSQL stores results; Wikipedia and Groq supply the profiles](docs/architecture_diagram.png)

_The numbers in the diagram follow one recording from upload to results._

Every part runs in Docker Compose. GitHub Actions tests each pull request, including the production containers in a real browser.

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

## Run in production mode

This serves the built frontend from Nginx, keeps the database and Redis private, and restarts every container after a crash or reboot.

1. Create `.env.prod` in the repo root with the same settings as `.env.dev`.
2. Stop the local setup if it's running: `docker compose down`.
3. Run `docker compose --env-file .env.prod -f docker-compose.yml -f compose.prod.yml up -d --build`.
4. Open [localhost](http://localhost). The site accepts connections only from the machine it runs on.

To stop it, run the same command with `down` in place of `up -d --build`. Local and production mode share the same database volume, which keeps the username and password it was first created with.

## AWS infrastructure

For the demo, CanopyID ran on a single EC2 server deployed with Terraform. **It has since been taken down, so there is no live site.** The server accepted no inbound connections; access was through an [SSM tunnel](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager.html). Secrets were stored encrypted in Parameter Store, and all containers restarted on their own after a reboot.

`infrastructure/` still describes the full setup: the server, its network and a private S3 bucket for the code it builds from.

With an AWS CLI profile named `aws-project`, preview the setup from `infrastructure/`:

1. `terraform init`
2. `terraform plan`

`terraform apply` creates the resources and starts using AWS credit. `terraform destroy` deletes all of them, including the database on the server.

## Tests

With Docker running and `requirements-test.txt` installed:

| Command                         | Checks                                                                                                                      |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `bash tests/run.sh integration` | API and worker behavior. Also needs the backend and worker requirements.                                                    |
| `bash tests/run.sh smoke`       | An upload through the local setup                                                                                           |
| `bash tests/run.sh production`  | The production containers, including a recording made in a real browser. First run `python -m playwright install chromium`. |

The bird recordings in the test audio come from xeno-canto, under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/):

- `SongSparrow.mp3`: song sparrow by Mark Nenadov ([XC550704](https://xeno-canto.org/550704))
- `TwoBirds.mp3`: the same clip joined to a black-capped chickadee by Thomas Magarian ([XC544963](https://xeno-canto.org/544963))

## Database job statuses

Each upload creates one `jobs` row. Each detection creates one `birds` row linked by `birds.job_id = jobs.id`. **`COMPLETED` can mean zero detections.**

| `jobs.status` | Meaning                                                                                                                        |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `PENDING`     | Upload saved; waiting for the worker.                                                                                          |
| `CLASSIFYING` | The worker is converting the audio and running BirdNET.                                                                        |
| `CLASSIFIED`  | BirdNET finished and the worker saved any detections.                                                                          |
| `SUMMARIZING` | The backend is preparing a profile for each distinct species.                                                                  |
| `COMPLETED`   | Processing succeeded. With no detections, the profile is empty.                                                                |
| `FAILED`      | Processing failed. If only profile generation failed, detections are still saved and `result_profile` holds the error message. |

If the worker stops partway through a job, it tries that job once more when it restarts. A second interruption marks it `FAILED`. If the backend stops while preparing profiles, the job stays at `SUMMARIZING`. A job also stays at `CLASSIFIED` if nobody has its page open, because profiles are generated for the open page.

## SSE live progress updates

| Stage         | User sees                                      |
| ------------- | ---------------------------------------------- |
| Submitting    | Submitting your recording…                     |
| Uploaded      | Listening for bird calls…                      |
| Classifying   | Audio received! Classifying your birds...      |
| Classified    | Bird(s) identified! Generating profile(s)...   |
| No detections | No bird calls were detected in this recording. |
| Completed     | Bird profiles and images appear                |
| Failed        | An error message describing the failure        |

The first two messages come from the browser. The remaining updates use server-sent events from `/api/jobs/{job_id}/stream`.

Keep the page open while profiles load. **Retry** closes the stream and returns to a fresh recorder.
