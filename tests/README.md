# CanopyID: how to run and understand the checks

## Run them yourself

From the repository root, use Docker Compose with support for `!override`, FFmpeg with the Opus encoder, libsndfile, and a Python virtual environment (CI uses Python 3.12). No AWS account, Groq key, LangSmith project or development database is needed.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r backend/requirements.txt -r services/birdnet_processor/requirements.txt -r requirements-test.txt
bash tests/run.sh integration
bash tests/run.sh smoke
```

Run the suites one at a time. The [runner](run.sh) starts a project named `canopy-test-<process ID>`. The [test overlay](../compose.test.yml) replaces development ports and environment files, rather than appending more of them. It uses [dummy credentials](test.env). The PostgreSQL database and role are both `canopy_test`, reached at 127.0.0.1:15432. Redis is on 16379 and the smoke-test proxy on 18080. Ordinary development services can keep running on their usual ports.

The runner prints recent logs on failure. Its EXIT trap removes only that project's containers, volumes and locally built test images. Running bare pytest does **not** start the services. Neither suite should be pointed at development. No test needs real API credentials.

## CI, line by line

Open [the GitHub Actions workflow](../.github/workflows/ci.yml) beside this table. Indentation groups child settings under a parent. A dash adds a list item. Blank lines (2, 7, 10, 39, 51) just separate sections. CI means checking a proposed change. There is no CD step here: no deployment, AWS sign-in or Terraform apply.

| Line | YAML or command | What it does |
| --- | --- | --- |
| 1 | `name: CI` | This is the label shown under GitHub Actions. |
| 3 | `on:` | Start a list of events that trigger the workflow. |
| 4 | `push:` | One trigger is pushing commits. |
| 5 | `branches: [main]` | Only pushes to main match this trigger. Pushing a feature branch alone doesn't start it. |
| 6 | `pull_request:` | A second trigger is a pull request. Opening, reopening or updating one normally tests the proposed merge, without merging it. |
| 8 | `permissions:` | Limit the automatic GitHub token for every job. |
| 9 | `contents: read` | Read access lets checkout download the code. No write or deployment permissions are requested. |
| 11 | `jobs:` | Define independent jobs. They can run in parallel; they don't share a working directory. |
| 12 | `lint:` | The first job's ID is lint. It checks code quality and the frontend build. |
| 13 | `runs-on: ubuntu-latest` | GitHub allocates a fresh Ubuntu runner (a temporary machine). |
| 14 | `steps:` | Run this list in order. A failure normally stops the remaining steps in this job. |
| 15 | `- uses: actions/checkout@v4` | Download the code being tested. The @ suffix selects a release of this reusable action. |
| 16 | `- uses: actions/setup-python@v5` | Add Python to the runner's PATH. |
| 17 | `with:` | Pass inputs to the preceding action, not to every later step. |
| 18 | `python-version: "3.12"` | Select Python 3.12, matching the worker image. |
| 19 | `- name: Check Python` | Give the upcoming shell commands a readable log heading. |
| 20 | `run: \|` | The pipe introduces a multiline block. The lines below run in the same shell. |
| 21 | `python -m pip install ruff==0.16.5` | Install a specific Ruff version so formatting rules don't change between runs. |
| 22 | `ruff check backend services tests` | Look for errors and import issues in the three Python directories using pyproject.toml. |
| 23 | `ruff format --check backend services tests` | Check whether the formatter would change files. This does not rewrite them. |
| 24 | `- name: Lint worker Dockerfile` | Name the step that inspects how the worker container is built. |
| 25 | `uses: hadolint/hadolint-action@v3.1.0` | Use the Hadolint action rather than installing the tool by hand. |
| 26 | `with:` | Configure that action. |
| 27 | `dockerfile: services/birdnet_processor/Dockerfile` | Point it at the worker Dockerfile, not the backend or frontend Dockerfiles. |
| 28 | `failure-threshold: error` | Report warnings but only fail this step for errors. For instance, unpinned OS packages can still warn. |
| 29 | `- uses: actions/setup-node@v4` | Install Node.js so npm and the TypeScript build are available. |
| 30 | `with:` | These options belong to setup-node. |
| 31 | `node-version: "24"` | Use the Node 24 series on the runner. |
| 32 | `cache: npm` | Cache downloaded npm packages, not a previously built frontend. |
| 33 | `cache-dependency-path: frontend/package-lock.json` | Use the frontend lockfile to decide when to change the cache key. |
| 34 | `- name: Type-check and build frontend` | Name the frontend verification step. |
| 35 | `working-directory: frontend` | Run the following commands inside frontend, where package.json lives. |
| 36 | `run: \|` | Start another multiline shell block. |
| 37 | `npm ci` | Install exactly what the lockfile specifies. A mismatch with package.json fails the build. |
| 38 | `npm run build` | Run the project's build script: tsc checks types, then Vite bundles the app. It doesn't deploy it. |
| 40 | `terraform:` | This is a separate job; it can run even if lint fails. |
| 41 | `runs-on: ubuntu-latest` | Request another clean Ubuntu machine. |
| 42 | `defaults:` | Set defaults for this job only. |
| 43 | `run:` | Apply the defaults to shell commands, not reusable actions. |
| 44 | `working-directory: infrastructure` | Start each shell step inside infrastructure so Terraform finds the right files. |
| 45 | `steps:` | Begin this job's ordered steps. |
| 46 | `- uses: actions/checkout@v4` | Check out the repository again because this runner doesn't have the previous job's files. |
| 47 | `- uses: hashicorp/setup-terraform@v3` | Install Terraform on the runner. |
| 48 | `- run: terraform fmt -check -recursive` | Check formatting here and in nested directories; report differences rather than editing them. |
| 49 | `- run: terraform init -backend=false` | Download providers without connecting to a configured state backend. No apply happens. |
| 50 | `- run: terraform validate` | Check the configuration against Terraform and provider schemas. This does not check live AWS resources, credentials, cost or deployment readiness. |
| 52 | `tests:` | Define the test job template. |
| 53 | `runs-on: ubuntu-latest` | Each copy of the template gets its own Ubuntu runner. |
| 54 | `timeout-minutes: 20` | Stop a stalled copy after 20 minutes, including setup and image builds. |
| 55 | `strategy:` | Configure how multiple copies of this job run. |
| 56 | `fail-fast: false` | If one suite fails, let the other finish so both sets of failures are visible. |
| 57 | `matrix:` | Generate job variants from the values below. |
| 58 | `suite: [integration, smoke]` | Create two copies, one with suite set to integration and one set to smoke. |
| 59 | `steps:` | Both copies use these same steps. |
| 60 | `- uses: actions/checkout@v4` | Fetch the code for this copy. |
| 61 | `- uses: actions/setup-python@v5` | Set up the host Python interpreter. Containers have their own Python installations. |
| 62 | `with:` | Configure setup-python. |
| 63 | `python-version: "3.12"` | Use Python 3.12 for the test process. |
| 64 | `cache: pip` | Cache pip downloads. We still install the packages on each run. |
| 65 | `cache-dependency-path: \|` | The next three paths form a multiline list of files that determine when to invalidate the cache. |
| 66 | `backend/requirements.txt` | Include changes to the API's dependencies. |
| 67 | `services/birdnet_processor/requirements.txt` | Include changes to BirdNET and the worker's dependencies. |
| 68 | `requirements-test.txt` | Include changes to the test tooling. |
| 69 | `- name: Install audio tools and test dependencies` | Label the setup shared by both test jobs. |
| 70 | `run: \|` | Start the shell block for system and Python packages. |
| 71 | `sudo apt-get update` | Refresh Ubuntu's list of available packages. |
| 72 | `sudo apt-get install -y ffmpeg libsndfile1` | Install FFmpeg to encode and convert audio and libsndfile for audio decoding. The -y option answers the installation prompt. |
| 73 | `python -m pip install -r requirements-test.txt` | Install pytest, async support, HTTP, PostgreSQL and Redis clients on the runner. |
| 74 | `- name: Install application packages for in-process tests` | Name a step only needed when Python directly imports the application. |
| 75 | `if: matrix.suite == 'integration'` | Skip this step in the smoke job: there the application runs inside its own images. |
| 76 | `run: python -m pip install -r backend/requirements.txt -r services/birdnet_processor/requirements.txt` | Install both sets of application dependencies together so pip resolves their requirements in one environment. |
| 77 | `- name: Run isolated suite` | Label the step that runs the actual checks. |
| 78 | `run: bash tests/run.sh ${{ matrix.suite }}` | GitHub substitutes the matrix value before Bash starts. This becomes bash tests/run.sh integration or bash tests/run.sh smoke, the same commands used locally. |

## Why the app could run when local tests couldn't

Docker installs dependencies inside its Linux images. Host pytest runs in your Mac's virtual environment. One environment can have a library that the other lacks. With the installed SQLAlchemy versions, the default dependency rule for greenlet included Linux's `aarch64` name but not the Mac's `arm64`. Declaring `sqlalchemy[asyncio]` requests that dependency explicitly. SQLAlchemy uses greenlet to bridge its synchronous internals and asynchronous database driver. This is different from installing asyncpg itself.

The API also creates its SQLAlchemy connection pool at import time. Each pooled connection belongs to an event loop (the scheduler running Python's asynchronous work). If pytest creates a different loop per test, reusing a connection can raise “attached to a different loop.” The [pytest configuration](../pytest.ini) keeps async tests and fixtures on one loop per session. Sharing a loop does not mean sharing test rows.

## How to read the tests

Look for **arrange** (prepare the input), **act** (exercise the application), then **assert** (check the result). A fixture is a named setup function that pytest supplies to tests requesting it. Parametrization runs the same test with several sets of inputs.

[conftest.py](conftest.py) configures the process before the API or worker reads its settings. It creates a temporary directory for recordings, creates the schema once for integration tests and checks the database and role before truncating the two test tables. The queue fixture clears only the test queue. Smoke tests use their own returned job IDs instead of truncating tables while the worker is running.

### API and live stream — [backend_test.py](backend_test.py)

HTTPX's ASGI transport calls FastAPI in the test process. There is no Nginx or real microphone in this suite. PostgreSQL and Redis are real. The upload-route tests use small placeholder bytes because the API only validates upload metadata and size; decoding belongs to the worker.

1. **Health check** — GET the health route and require HTTP 200. It proves the route responds, not that the classifier is ready.
2. **Upload handoff** — POST audio and coordinates. A 201 response must supply an ID. That same ID must name a file, appear in Redis, and identify a PENDING row with both coordinates. This catches failures where the HTTP request succeeds but work never reaches the queue.
3. **Browser MIME type** — send `audio/webm;codecs=opus` and expect 201. A strict comparison with just `audio/webm` would reject a valid browser upload.
4. **Wrong format** — advertise MPEG instead of WebM. Expect 415, no queued job and no committed row. The database check matters because the route allocates an ID before validation.
5. **Oversized upload** — send 3 MiB against a 2.5 MiB limit. Expect 413 and an empty queue. This checks the API, not Nginx's independent body-size limit.
6. **Live profile success** — wait for the stream to subscribe, simulate two detections of one species, then publish the worker event. Both time windows must appear but the mocked Wikipedia lookup and model run only once. Check that the profile sent to the browser matches the COMPLETED database row.
7. **Live profile failure** — make the fake model raise an exception. The final event is still called `complete`, but the payload status must be `failed`, the database must say FAILED, and the raw provider error must stay out of the browser response.

### BirdNET worker — [worker_test.py](worker_test.py)

FFmpeg first turns bundled MP3 samples into real WebM/Opus. The worker must decode them back to mono WAV. Tests use a fixed observation date so the season doesn't change with the CI clock. A detection is a time window, not necessarily a distinct species.

8. **Song Sparrow** — use Vancouver coordinates. Require CLASSIFIED, a Song Sparrow row, valid time windows and confidence of at least 0.35. The short bundled clip has a one-second lead-in and trailing silence to exercise a stable alignment with BirdNET's three-second windows.
9. **Multiple detections** — omit coordinates to test global classification. Require at least two stored detections in the mixed recording. This is deliberately different from requiring two local species.
10. **Silence** — require CLASSIFIED with exactly zero rows. Processing a quiet clip is not an error.
11. **Cleanup** — run the worker and check that neither the WebM nor the decoded WAV remains. This prevents recordings from accumulating.
12. **Missing audio** — insert a job without a corresponding file. The worker must return without crashing and persist FAILED.
13. **Redis notification** — subscribe before processing, consume Redis's acknowledgement, then verify a classified message on this job's channel. Persisting rows alone doesn't notify the browser.
14. **Queue order** — push IDs 101, 102, 103 onto the left of a real Redis list. Run the worker loop with a stand-in processor that records the IDs and stops after three. Popping from the right must return the oldest ID first.

### Container smoke tests — [smoke_test.py](smoke_test.py)

15. **Upload through Nginx** — send WebM over HTTP to the real Compose stack. Poll the returned job until CLASSIFIED and require a Song Sparrow in PostgreSQL. This checks the proxy, API, queue, shared volume, FFmpeg and classifier together. No stream is open, so no profile should be expected yet.
16. **Late stream, silent recording** — upload silence, deliberately wait for CLASSIFIED, then connect to SSE. Expect the confirmation, empty classifications and a successful final event with an empty profile, then check COMPLETED in PostgreSQL. Redis Pub/Sub does not replay old messages. The API reads the saved status once **after** Redis acknowledges the subscription, so a result already committed is not lost. This isn't a general reconnect or profile replay feature.

To try a different Song Sparrow recording without adding it to Git:

```bash
CANOPY_SPARROW_FIXTURE=/absolute/path/to/recording.mp3 bash tests/run.sh smoke
```

The alternate audio goes through WebM encoding without the bundled clip's padding. Use an audio file you have permission to use. CI uses only the repository fixtures. No actual microphone, browser permissions, paid model call, AWS deployment or general BirdNET accuracy is certified by these checks.
