import { createJob, uploadToS3 } from "./api";
import { startBirdStream } from "./stream";
import { showNotification, renderTimelineItem, showFinalText, revealResults, clearResults } from "./ui";
import { onAudioSubmit } from "./audio";
import { getBirdPhotos } from "./wikipedia";
import type { BirdPhoto } from "./types";

let activeEventSource: EventSource | null = null;

onAudioSubmit(async (audioBlob) => {
  activeEventSource?.close();
  clearResults();
  try {
    const jobData = await createJob();
    await uploadToS3(jobData.upload_url, audioBlob);
    showNotification("Success", "Upload complete!");

    let photosPromise: Promise<BirdPhoto[]> | null = null;

    activeEventSource = startBirdStream(jobData.job_id, {
      onStatusUpdate: (message) => {
        revealResults();
        showNotification("Status", message);
      },
      onClassified: (classifications) => {
        classifications.forEach(renderTimelineItem);
        const uniqueNames = [...new Set(classifications.map((c) => c.bird_name))];
        photosPromise = getBirdPhotos(uniqueNames);
      },
      onComplete: async (result) => {
        if (result.status === "failed") {
          showNotification("Error", result.message ?? result.result_profile ?? "Processing failed.");
          return;
        }
        const photos = photosPromise ? await photosPromise : [];
        showFinalText(result.result_profile, photos);
      },
      onError: () => showNotification("Error", "Connection to server lost."),
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "An unexpected error occurred";
    showNotification("Error", message);
  }
});
