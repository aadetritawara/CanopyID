import "./style.css";

const startBtn = document.querySelector<HTMLButtonElement>("#startBtn")!;
const stopBtn = document.querySelector<HTMLButtonElement>("#stopBtn")!;
const submitBtn = document.querySelector<HTMLButtonElement>("#submitBtn")!;
const retakeBtn = document.querySelector<HTMLButtonElement>("#retakeBtn")!;
const timerDisplay = document.querySelector<HTMLDivElement>("#timerDisplay")!;

const audioPlayback = document.querySelector<HTMLAudioElement>("#audioPlayback")!;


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

let mediaRecorder: MediaRecorder | null = null;
let chunks: Blob[] = []; 

// Variable to store the finalized audio blob
let currentAudioBlob: Blob | null = null; 

// Callback to execute when submit is clicked
let onSubmitCallback: ((blob: Blob) => void) | null = null;

// Exported function to register the callback from main.ts
export function onAudioSubmit(callback: (blob: Blob) => void) {
  onSubmitCallback = callback;
}

if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
  navigator.mediaDevices
    .getUserMedia({ audio: true })
    .then((stream) => {
      mediaRecorder = new MediaRecorder(stream);

      mediaRecorder.ondataavailable = (e) => {
        chunks.push(e.data);
      };

      mediaRecorder.onstop = () => {
        // Store the blob in our module-scoped variable
        currentAudioBlob = new Blob(chunks, { type: "audio/webm;codecs=opus" });
        setPlaybackSource(currentAudioBlob);
        console.log("Recording complete! Audio blob ready:", currentAudioBlob);
      };
    })
    .catch((err) => {
      console.error(`The following getUserMedia error occurred: ${err}`);
    });
} else {
  console.log("getUserMedia not supported on your browser!");
}

startBtn.addEventListener("click", () => {
  if (!mediaRecorder) {
    console.warn("Please allow microphone access to proceed.");
    return;
  }

  startBtn.classList.add("hidden");
  stopBtn.classList.remove("hidden");

  elapsedSeconds = 0;
  updateTimerUI(elapsedSeconds);

  timerInterval = window.setInterval(() => {
    elapsedSeconds++;
    updateTimerUI(elapsedSeconds);

    if (elapsedSeconds >= MAX_SECONDS) {
      stopBtn.click();
    }
  }, 1000);

  mediaRecorder.start();
});

stopBtn.addEventListener("click", () => {
  stopBtn.classList.add("hidden");
  submitBtn.classList.remove("hidden");
  retakeBtn.classList.remove("hidden");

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

  // Clear recorded audio chunks and the stored blob
  chunks = [];
  currentAudioBlob = null;
  clearPlaybackSource();
}

retakeBtn.addEventListener("click", resetRecording);

// NEW: Add the click listener for the submit button
submitBtn.addEventListener("click", () => {
  if (currentAudioBlob && onSubmitCallback) {
    // Pass the blob to whatever main.ts defined
    onSubmitCallback(currentAudioBlob); 
  } else {
    console.warn("No audio recorded yet!");
  }
});