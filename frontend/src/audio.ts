import "./style.css";

const startBtn = document.querySelector<HTMLButtonElement>("#startBtn")!;
const stopBtn = document.querySelector<HTMLButtonElement>("#stopBtn")!;
const submitBtn = document.querySelector<HTMLButtonElement>("#submitBtn")!;
const retakeBtn = document.querySelector<HTMLButtonElement>("#retakeBtn")!;
const timerDisplay = document.querySelector<HTMLDivElement>("#timerDisplay")!;
const statusText = document.querySelector<HTMLDivElement>("#statusText")!;
const audioPlayback = document.querySelector<HTMLAudioElement>("#audioPlayback")!;

const IDLE_STATUS = "Ready to record (Max 60s)";

// Object URLs are held by the document until revoked, so the previous one is
// released every time a new recording replaces it.
let playbackUrl: string | null = null;

/**
 * Chrome reports Infinity for the duration of a webm produced by
 * MediaRecorder, because the container is finalised without one. Seeking far
 * past the end forces the browser to work out the real length, after which the
 * timeline stops falling back to the 60s recording cap and lays out against the
 * actual audio.
 */
function resolveInfiniteDuration() {
  if (audioPlayback.duration !== Infinity) return;

  audioPlayback.addEventListener(
    "seeked",
    () => {
      audioPlayback.currentTime = 0;
    },
    { once: true },
  );

  audioPlayback.currentTime = 1e7;
}

function setPlaybackSource(blob: Blob) {
  audioPlayback.pause();
  if (playbackUrl) URL.revokeObjectURL(playbackUrl);

  playbackUrl = URL.createObjectURL(blob);
  audioPlayback.src = playbackUrl;
  audioPlayback.classList.remove("hidden");
  audioPlayback.addEventListener("loadedmetadata", resolveInfiniteDuration, { once: true });
}

function clearPlaybackSource() {
  audioPlayback.pause();
  if (playbackUrl) URL.revokeObjectURL(playbackUrl);

  playbackUrl = null;
  audioPlayback.removeAttribute("src");
  audioPlayback.load(); // reset the element so a stale duration isn't kept
  audioPlayback.classList.add("hidden");
}

// Timer State
let timerInterval: number | undefined;
let elapsedSeconds = 0;
export const MAX_SECONDS = 60;

function updateTimerUI(seconds: number) {
  const mins = Math.floor(seconds / 60).toString().padStart(2, "0");
  const secs = (seconds % 60).toString().padStart(2, "0");
  timerDisplay.textContent = `${mins}:${secs}`;
}

function setStatus(message: string) {
  statusText.textContent = message;
}

// Recorder State
let mediaRecorder: MediaRecorder | null = null;
let mediaStream: MediaStream | null = null;
let chunks: Blob[] = [];

// Variable to store the finalized audio blob
let currentAudioBlob: Blob | null = null;

let isRequestingMic = false;

// Callbacks registered from main.ts
let onSubmitCallback: ((blob: Blob) => void) | null = null;

export function onAudioSubmit(callback: (blob: Blob) => void) {
  onSubmitCallback = callback;
}

/**
 * The microphone is only opened after the user actually asks to record, and its
 * tracks are released the moment a recording finishes. Opening the stream at
 * page load would fire the permission prompt before the visitor has shown any
 * intent to record, and would keep the browser's recording indicator lit for
 * the entire visit.
 */
async function acquireMicrophone(): Promise<MediaRecorder> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  mediaStream = stream;

  const recorder = new MediaRecorder(stream);

  recorder.ondataavailable = (e) => {
    chunks.push(e.data);
  };

  recorder.onstop = () => {
    // Store the blob in our module-scoped variable
    currentAudioBlob = new Blob(chunks, { type: "audio/webm;codecs=opus" });

    // Hand the same audio to the playback element so the results timeline
    // can replay individual detections
    setPlaybackSource(currentAudioBlob);
    console.log("Recording complete! Audio blob ready:", currentAudioBlob);

    releaseMicrophone();
  };

  return recorder;
}

function releaseMicrophone() {
  mediaStream?.getTracks().forEach((track) => track.stop());
  mediaStream = null;
}

function beginRecording() {
  startBtn.classList.add("hidden");
  stopBtn.classList.remove("hidden");
  setStatus("Recording…");

  elapsedSeconds = 0;
  updateTimerUI(elapsedSeconds);

  timerInterval = window.setInterval(() => {
    elapsedSeconds++;
    updateTimerUI(elapsedSeconds);

    if (elapsedSeconds >= MAX_SECONDS) {
      stopBtn.click();
    }
  }, 1000);

  mediaRecorder!.start();
}

startBtn.addEventListener("click", async () => {
  if (isRequestingMic) return;

  if (!navigator.mediaDevices?.getUserMedia) {
    setStatus("Recording isn't supported in this browser.");
    return;
  }

  isRequestingMic = true;
  startBtn.disabled = true;
  setStatus("Waiting for microphone access…");

  try {
    mediaRecorder = await acquireMicrophone();
    // only reached once the user has granted access, so the timer and the
    // recorder both start from zero at the moment recording is actually live
    beginRecording();
  } catch {
    mediaRecorder = null;
    releaseMicrophone();
    setStatus("Microphone access was blocked — allow it to record.");
  } finally {
    isRequestingMic = false;
    startBtn.disabled = false;
  }
});

stopBtn.addEventListener("click", () => {
  stopBtn.classList.add("hidden");
  submitBtn.classList.remove("hidden");
  retakeBtn.classList.remove("hidden");
  setStatus("Recorded — submit to identify, or retake.");

  if (timerInterval) clearInterval(timerInterval);

  if (mediaRecorder && mediaRecorder.state !== "inactive") {
    mediaRecorder.stop();
  }
});

export function resetRecording() {
  submitBtn.classList.add("hidden");
  retakeBtn.classList.add("hidden");
  startBtn.classList.remove("hidden");

  if (timerInterval) clearInterval(timerInterval);

  elapsedSeconds = 0;
  updateTimerUI(0);
  setStatus(IDLE_STATUS);

  // Clear recorded audio chunks and the stored blob
  chunks = [];
  currentAudioBlob = null;
  mediaRecorder = null;
  releaseMicrophone();
  clearPlaybackSource();
}

retakeBtn.addEventListener("click", resetRecording);

submitBtn.addEventListener("click", () => {
  if (currentAudioBlob && onSubmitCallback) {
    // Pass the blob to whatever main.ts defined
    onSubmitCallback(currentAudioBlob);
  } else {
    console.warn("No audio recorded yet!");
  }
});
