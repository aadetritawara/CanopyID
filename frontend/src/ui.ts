import type { Classification, BirdPhoto } from "./types";
import { MAX_SECONDS } from "./audio";

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function clearResults(): void {
  document.querySelector<HTMLElement>("#timeline")!.innerHTML = "";
  document.querySelector<HTMLElement>("#finalResults")!.innerHTML = "";
  document.querySelector<HTMLElement>("#resultsStatus")!.textContent = "";

  classifications = [];
  activeSegmentKey = null;
  stopAtSeconds = null;

  document.querySelector<HTMLElement>("#timelineHint")!.classList.add("hidden");
}

function formatTimestamp(seconds: number): string {
  const mins = Math.floor(seconds / 60).toString().padStart(2, "0");
  const secs = Math.floor(seconds % 60).toString().padStart(2, "0");
  return `${mins}:${secs}`;
}

/* ── Timeline ──────────────────────────────────────────────────────────────
   Every detection the worker reports is drawn as a block on a per-species
   row, laid out against the recording's real length. Clicking a block seeks
   the playback element to that detection and plays just that window.        */

const audioPlayback = document.querySelector<HTMLAudioElement>("#audioPlayback");

let classifications: Classification[] = [];
let activeSegmentKey: string | null = null;
let stopAtSeconds: number | null = null;

function segmentKey(classification: Classification): string {
  return `${classification.bird_name}:${classification.start_time}:${classification.end_time}`;
}

/**
 * Detections are positioned against the recording's real duration, falling back
 * to the recording cap while the audio element is still loading its metadata.
 * Laying out against MAX_SECONDS would squash a 10s recording into the left
 * sixth of the track.
 */
function timelineDuration(): number {
  const duration = audioPlayback?.duration;
  return duration && Number.isFinite(duration) && duration > 0 ? duration : MAX_SECONDS;
}

function percentOf(seconds: number, duration: number): number {
  return (seconds / duration) * 100;
}

function applyActiveStyles(): void {
  document.querySelectorAll<HTMLElement>("[data-segment-key]").forEach((segment) => {
    const isActive = segment.dataset.segmentKey === activeSegmentKey;
    segment.classList.toggle("bg-amber-400", isActive);
    segment.classList.toggle("bg-emerald-500", !isActive);
    segment.classList.toggle("z-10", isActive);
  });
}

function playSegment(classification: Classification): void {
  // nothing recorded to play (e.g. a page reloaded straight into a stream)
  if (!audioPlayback || !audioPlayback.src) return;

  activeSegmentKey = segmentKey(classification);
  applyActiveStyles();

  audioPlayback.currentTime = classification.start_time;
  stopAtSeconds = classification.end_time;

  audioPlayback.play().catch(() => {
    // the click should satisfy the autoplay policy; if it doesn't, the user can
    // still use the native controls rather than the timeline
  });
}

function buildSegment(classification: Classification, duration: number): HTMLButtonElement {
  const segment = document.createElement("button");
  segment.type = "button";
  segment.dataset.segmentKey = segmentKey(classification);
  segment.className = "absolute h-full bg-emerald-500 rounded-md hover:brightness-125 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white transition-[filter] cursor-pointer";
  segment.style.left = `${percentOf(classification.start_time, duration)}%`;
  // keep a hair of width so a very short detection stays clickable
  segment.style.width = `${Math.max(percentOf(classification.end_time - classification.start_time, duration), 0.6)}%`;
  segment.title = `${formatTimestamp(classification.start_time)} - ${formatTimestamp(classification.end_time)} · ${Math.round(classification.confidence_score * 100)}% confidence · click to replay`;
  segment.setAttribute(
    "aria-label",
    `Replay ${classification.bird_name} at ${formatTimestamp(classification.start_time)}`,
  );

  segment.addEventListener("click", () => playSegment(classification));
  return segment;
}

function buildAxis(duration: number): HTMLElement {
  const axis = document.createElement("div");
  axis.className = "flex justify-between border-t border-zinc-800 pt-2 text-xs text-slate-500 tabular-nums";

  const ticks = 5;
  for (let i = 0; i < ticks; i++) {
    const mark = document.createElement("span");
    mark.textContent = formatTimestamp((duration / (ticks - 1)) * i);
    axis.appendChild(mark);
  }

  return axis;
}

function drawTimeline(): void {
  const timeline = document.querySelector<HTMLElement>("#timeline")!;
  const status = document.querySelector<HTMLElement>("#resultsStatus")!;
  const hint = document.querySelector<HTMLElement>("#timelineHint");
  timeline.innerHTML = "";

  if (classifications.length === 0) {
    // A silent timeline is the normal outcome for a quiet recording, but it
    // reads as a broken feature unless the empty state explains itself and the
    // "click a block" hint is taken away.
    status.textContent = "";
    hint?.classList.add("hidden");
    timeline.innerHTML = `
      <div class="rounded-lg border border-zinc-800 bg-zinc-950/60 p-6 text-center">
        <p class="text-sm font-medium text-slate-300">No bird calls were detected in this recording.</p>
        <p class="text-xs text-slate-500 mt-2 leading-relaxed">
          The model only reports calls it is reasonably sure about, so a
          recording with no birds audible will come back empty. Try again
          somewhere quieter, and hold your device toward where the sound is
          coming from.
        </p>
      </div>`;
    return;
  }

  hint?.classList.remove("hidden");

  const duration = timelineDuration();

  // Map preserves insertion order, so species appear in order of first detection
  const byBird = new Map<string, Classification[]>();
  for (const classification of classifications) {
    const detections = byBird.get(classification.bird_name);
    if (detections) detections.push(classification);
    else byBird.set(classification.bird_name, [classification]);
  }

  for (const [birdName, detections] of byBird) {
    const row = document.createElement("div");
    row.className = "space-y-1";

    const label = document.createElement("div");
    label.className = "flex items-baseline justify-between gap-3";
    label.innerHTML = `
      <span class="text-sm font-semibold text-white">${escapeHtml(birdName)}</span>
      <span class="text-xs text-slate-500">${detections.length} detection${detections.length === 1 ? "" : "s"}</span>
    `;

    const track = document.createElement("div");
    track.className = "relative h-6 bg-zinc-800 rounded-md overflow-hidden";

    const playhead = document.createElement("div");
    playhead.className = "absolute top-0 h-full w-px bg-white/60 z-20 pointer-events-none hidden";
    playhead.dataset.playhead = "";
    track.appendChild(playhead);

    for (const detection of detections) {
      track.appendChild(buildSegment(detection, duration));
    }

    row.append(label, track);
    timeline.appendChild(row);
  }

  timeline.appendChild(buildAxis(duration));

  const species = byBird.size;
  status.textContent = `${classifications.length} detection${classifications.length === 1 ? "" : "s"} across ${species} species`;
  applyActiveStyles();
}

export function renderTimeline(incoming: Classification[]): void {
  classifications = classifications.concat(incoming);
  drawTimeline();
}

if (audioPlayback) {
  // the real duration only arrives with the metadata; lay the timeline out
  // again if detections beat the audio to it. durationchange matters too:
  // a MediaRecorder webm starts at Infinity and only resolves to the true
  // length once the recorder resolves it, so the first draw is provisional.
  const redraw = () => {
    if (classifications.length > 0) drawTimeline();
  };

  audioPlayback.addEventListener("loadedmetadata", redraw);
  audioPlayback.addEventListener("durationchange", redraw);

  audioPlayback.addEventListener("timeupdate", () => {
    const position = percentOf(audioPlayback.currentTime, timelineDuration());

    document.querySelectorAll<HTMLElement>("[data-playhead]").forEach((playhead) => {
      playhead.classList.remove("hidden");
      playhead.style.left = `${position}%`;
    });

    // a clicked detection only plays its own window
    if (stopAtSeconds !== null && !audioPlayback.paused && audioPlayback.currentTime >= stopAtSeconds) {
      audioPlayback.pause();
      stopAtSeconds = null;
    }
  });

  audioPlayback.addEventListener("pause", () => {
    stopAtSeconds = null;
  });
}

function renderMarkdownLite(text: string): string {
  return escapeHtml(text)
    .split("\n")
    .map((line) => line.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>"))
    .join("<br>");
}

export function showFinalText(resultProfile: string, photos: BirdPhoto[]): void {
  const finalResults = document.querySelector<HTMLElement>("#finalResults")!;
  finalResults.innerHTML = "";

  const sections = resultProfile
    .split(/(?:^|\n)### /)
    .map((section) => section.trim())
    .filter((section) => section.length > 0);

  const cards = sections
    .map((section) => {
      const [headingLine, ...bodyLines] = section.split("\n");
      return {
        birdName: headingLine.trim(),
        body: bodyLines.join("\n").trim(),
      };
    })
    .filter((card) => card.body.length > 0);

  if (cards.length === 0) {
    finalResults.innerHTML = `<p class="text-sm text-slate-400">No birds could be confidently identified in this recording.</p>`;
    return;
  }

  for (const { birdName, body } of cards) {
    const photo = photos.find((p) => p.birdName === birdName);

    const card = document.createElement("div");
    card.className = "flex flex-col sm:flex-row gap-4 bg-zinc-800 rounded-xl p-4";
    card.innerHTML = `
      <img
        src="${escapeHtml(photo?.imageUrl ?? "/birds_silhouette.png")}"
        alt="${escapeHtml(birdName)}"
        class="w-full sm:w-40 h-40 object-cover rounded-lg flex-shrink-0"
      />
      <div>
        <h3 class="text-lg font-bold text-white mb-2">${escapeHtml(birdName)}</h3>
        <p class="text-sm text-slate-300 leading-relaxed">${renderMarkdownLite(body)}</p>
      </div>
    `;

    finalResults.appendChild(card);
  }
}
