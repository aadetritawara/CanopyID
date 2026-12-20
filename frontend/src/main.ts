import { submitAudio } from "./api";
import { startBirdStream } from "./stream";
import { clearResults, renderTimeline, showFinalText } from "./ui";
import { onAudioSubmit, resetRecording } from "./audio";
import { getBirdPhotos } from "./wikipedia";
import type { BirdPhoto } from "./types";

const recorderPage = document.querySelector<HTMLElement>("#recorderPage")!;
const resultsPage = document.querySelector<HTMLElement>("#resultsSection")!;
const playback = document.querySelector<HTMLAudioElement>("#audioPlayback")!;
const processing = document.querySelector<HTMLElement>("#processingStatus")!;
const locationNote = document.querySelector<HTMLElement>("#locationNote")!;
let activeRequest: AbortController | null = null;

function showPage(detections: boolean) {
  recorderPage.classList.toggle("hidden", detections);
  resultsPage.classList.toggle("hidden", !detections);
  playback.pause();
  playback.currentTime = 0;
  document.querySelector(detections ? "#resultsPlayback" : "#recordingPreview")!.append(playback);
  document.title = detections ? "Detections | CanopyID" : "CanopyID";
  document.querySelector<HTMLElement>(detections ? "#resultsTitle" : "#startBtn")!.focus();
  window.scrollTo(0, 0);
}

// The recording and live stream exist only in this tab. A refresh or Forward
// after discarding a recording can't restore them from the URL alone.
function restoreRecorder() {
  if (location.pathname === "/detections") history.replaceState(null, "", "/");
  if (!activeRequest) return;

  activeRequest.abort();
  activeRequest = null;
  clearResults();
  locationNote.classList.add("hidden");
  resetRecording();
  showPage(false);
}

restoreRecorder();
window.addEventListener("popstate", restoreRecorder);
document.querySelector("#retryBtn")!.addEventListener("click", () => history.back());

function showError(message: string) {
  processing.classList.add("text-red-400");
  processing.classList.remove("text-emerald-400");
  processing.textContent = message;
}

onAudioSubmit(async (audioBlob) => {
  if (activeRequest) return;
  activeRequest = new AbortController();
  const { signal } = activeRequest;
  history.pushState(null, "", "/detections");
  showPage(true);
  processing.classList.remove("text-red-400");
  processing.classList.add("text-emerald-400");
  processing.textContent = "Submitting your recording…";

  try {
    const { job_id, locationUsed } = await submitAudio(audioBlob, signal);
    if (signal.aborted) return;
    locationNote.classList.toggle("hidden", locationUsed);
    processing.textContent = "Listening for bird calls…";

    let photosPromise: Promise<BirdPhoto[]> | null = null;
    const stream = startBirdStream(job_id, {
      onStatusUpdate: (message) => {
        processing.textContent = message;
      },
      onClassified: (classifications) => {
        renderTimeline(classifications);
        if (!classifications.length) {
          processing.textContent = "";
          return;
        }
        const uniqueNames = [...new Set(classifications.map((c) => c.bird_name))];
        photosPromise = getBirdPhotos(uniqueNames);
      },
      onComplete: async (result) => {
        if (result.status === "failed") {
          showError(result.message ?? result.result_profile ?? "Processing failed.");
          return;
        }
        const photos = await photosPromise;
        if (signal.aborted) return;
        processing.textContent = "";
        if (photos) showFinalText(result.result_profile, photos);
      },
      onError: () => showError("Connection to server lost."),
    });
    signal.addEventListener("abort", () => stream.close(), { once: true });
  } catch (err) {
    if (!signal.aborted) {
      showError(err instanceof Error ? err.message : "An unexpected error occurred.");
    }
  }
});
