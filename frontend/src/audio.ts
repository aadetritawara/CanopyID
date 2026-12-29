import "./style.css";

const startBtn = document.querySelector<HTMLButtonElement>("#startBtn")!;
const stopBtn = document.querySelector<HTMLButtonElement>("#stopBtn")!;
const submitBtn = document.querySelector<HTMLButtonElement>("#submitBtn")!;
const retakeBtn = document.querySelector<HTMLButtonElement>("#retakeBtn")!;
const timerDisplay = document.querySelector<HTMLDivElement>("#timerDisplay")!;
const statusText = document.querySelector<HTMLDivElement>("#statusText")!;
const audioPlayback = document.querySelector<HTMLAudioElement>("#audioPlayback")!;

const IDLE_STATUS = "Ready to record (Max 60s)";

let playbackUrl: string | null = null;

// Seeking past the end resolves missing MediaRecorder WebM duration in Chrome.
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
  audioPlayback.load();
  audioPlayback.classList.add("hidden");
}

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

let mediaRecorder: MediaRecorder | null = null;
let mediaStream: MediaStream | null = null;
let chunks: Blob[] = [];

let currentAudioBlob: Blob | null = null;

let isRequestingMic = false;

let onSubmitCallback: ((blob: Blob) => void) | null = null;

export function onAudioSubmit(callback: (blob: Blob) => void) {
  onSubmitCallback = callback;
}

async function acquireMicrophone(): Promise<MediaRecorder> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  mediaStream = stream;

  const recorder = new MediaRecorder(stream);

  recorder.ondataavailable = (e) => {
    chunks.push(e.data);
  };

  recorder.onstop = () => {
    // Safari records MP4 and won't replay it if it's labeled as WebM.
    currentAudioBlob = new Blob(chunks, { type: recorder.mimeType });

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

  chunks = [];
  currentAudioBlob = null;
  mediaRecorder = null;
  releaseMicrophone();
  clearPlaybackSource();
}

retakeBtn.addEventListener("click", resetRecording);

submitBtn.addEventListener("click", () => {
  if (currentAudioBlob && onSubmitCallback) {
    onSubmitCallback(currentAudioBlob);
  } else {
    console.warn("No audio recorded yet!");
  }
});
