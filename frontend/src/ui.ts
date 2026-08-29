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

export function showNotification(title: string, message: string): void {
  const notification = document.createElement("div");
  notification.className = "fixed bottom-4 right-4 bg-slate-900 text-white p-4 rounded-lg shadow-lg z-50 border border-slate-700 animate-bounce";
  notification.innerHTML = `<strong>${escapeHtml(title)}:</strong> ${escapeHtml(message)}`;

  document.body.appendChild(notification);

  // Clean itself up automatically after 3 seconds
  setTimeout(() => notification.remove(), 3000);
}

export function revealResults(): void {
  const resultsSection = document.querySelector<HTMLElement>("#resultsSection")!;
  resultsSection.classList.remove("hidden");
}

export function clearResults(): void {
  document.querySelector<HTMLElement>("#timeline")!.innerHTML = "";
  document.querySelector<HTMLElement>("#finalResults")!.innerHTML = "";
}

function formatTimestamp(seconds: number): string {
  const mins = Math.floor(seconds / 60).toString().padStart(2, "0");
  const secs = Math.floor(seconds % 60).toString().padStart(2, "0");
  return `${mins}:${secs}`;
}

function getOrCreateTimelineRow(birdName: string): HTMLElement {
  const timeline = document.querySelector<HTMLElement>("#timeline")!;
  const existingRow = timeline.querySelector<HTMLElement>(`[data-bird-name="${CSS.escape(birdName)}"]`);

  if (existingRow) return existingRow;

  const row = document.createElement("div");
  row.dataset.birdName = birdName;
  row.className = "space-y-1";
  row.innerHTML = `
    <div class="text-sm font-semibold text-white">${escapeHtml(birdName)}</div>
    <div class="relative h-6 bg-zinc-800 rounded-md" data-track></div>
  `;

  timeline.appendChild(row);
  return row;
}

export function renderTimelineItem(classification: Classification): void {
  const row = getOrCreateTimelineRow(classification.bird_name);
  const track = row.querySelector<HTMLElement>("[data-track]")!;

  const leftPercent = (classification.start_time / MAX_SECONDS) * 100;
  const widthPercent = ((classification.end_time - classification.start_time) / MAX_SECONDS) * 100;

  const segment = document.createElement("div");
  segment.className = "absolute h-full bg-emerald-500 rounded-md";
  segment.style.left = `${leftPercent}%`;
  segment.style.width = `${widthPercent}%`;
  segment.title = `${formatTimestamp(classification.start_time)} - ${formatTimestamp(classification.end_time)}`;

  track.appendChild(segment);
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
