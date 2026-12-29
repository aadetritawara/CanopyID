"""Record, submit and view detections in a real browser against the production stack."""

import re
import subprocess
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from smoke_test import BASE_URL, CLASSIFY_TIMEOUT_SECONDS, wait_for_stack

pytestmark = pytest.mark.smoke

RECORDING = Path(__file__).parent / "test_assets/TwoBirds.mp3"


@pytest.fixture
def page(tmp_path):
    # Chromium plays this file, on repeat, as the microphone.
    microphone = tmp_path / "microphone.wav"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", str(RECORDING), str(microphone)],
        check=True,
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-audio-capture={microphone}",
            ]
        )
        yield browser.new_page()
        browser.close()


def test_recording_shows_detected_birds(page):
    wait_for_stack()
    page.goto(BASE_URL)

    page.get_by_role("button", name="Start Recording").click()
    # The browser's first microphone access can be slow on a fresh machine.
    stop = page.get_by_role("button", name="Stop Recording")
    expect(stop).to_be_visible(timeout=60_000)
    # Long enough to capture the whole clip.
    expect(page.locator("#timerDisplay")).to_have_text("00:15", timeout=25_000)
    stop.click()
    page.get_by_role("button", name="Submit for Identification").click()

    expect(page).to_have_url(f"{BASE_URL}/detections")
    replay = page.get_by_role("button", name="Replay")
    expect(replay.first).to_be_visible(timeout=CLASSIFY_TIMEOUT_SECONDS * 1000)
    # The test Groq key is invalid, so detections must survive a profile failure.
    expect(page.get_by_text("couldn't generate their profiles")).to_be_visible()

    # The server must answer a refresh of a browser-only route.
    assert page.reload().status == 200
    expect(page.get_by_role("button", name="Start Recording")).to_be_visible()


def test_recording_keeps_the_format_the_browser_used(page):
    wait_for_stack()
    # Safari records MP4 and won't replay it if it's labeled as WebM.
    page.add_init_script(
        """
        const BrowserRecorder = window.MediaRecorder;
        window.MediaRecorder = class extends BrowserRecorder {
          constructor(stream) {
            super(stream, { mimeType: "audio/mp4" });
          }
        };
        """
    )
    page.goto(BASE_URL)

    page.get_by_role("button", name="Start Recording").click()
    stop = page.get_by_role("button", name="Stop Recording")
    expect(stop).to_be_visible(timeout=60_000)
    expect(page.locator("#timerDisplay")).to_have_text("00:02")
    stop.click()

    replay = page.locator("#audioPlayback")
    expect(replay).to_have_attribute("src", re.compile("^blob:"))
    label = replay.evaluate(
        "async (audio) => (await (await fetch(audio.src)).blob()).type"
    )
    assert label.startswith("audio/mp4")

    with page.expect_response("**/api/jobs/") as upload:
        page.get_by_role("button", name="Submit for Identification").click()
    assert upload.value.status == 201
