import type { JobCreateResponse } from "./types.ts";

export interface SubmitResult extends JobCreateResponse {
  /** False when the user denied access or no fix arrived; the job runs anyway. */
  locationUsed: boolean;
}

export async function getCurrentLocation(): Promise<GeolocationCoordinates | null> {
  return new Promise((resolve) => {
    if (!navigator.geolocation) {
      resolve(null);
      return;
    }

    navigator.geolocation.getCurrentPosition(
      (position) => resolve(position.coords),
      () => resolve(null), // Permission denied or unavailable
      // The spec's default timeout is Infinity, so a device that can never
      // produce a fix would leave this promise pending forever and block the
      // upload entirely. Give up after a few seconds and submit without it.
      { timeout: 5000, maximumAge: 600000 },
    );
  });
}

export async function submitAudio(audioBlob: Blob, signal: AbortSignal): Promise<SubmitResult> {
  const coords = await getCurrentLocation();

  // Create a FormData object to send the audio file and optional coordinates
  const formData = new FormData();
  formData.append("file", audioBlob, "recording.webm");
  if (coords?.latitude != null) formData.append("latitude", String(coords.latitude));
  if (coords?.longitude != null) formData.append("longitude", String(coords.longitude));

  // Make the POST request
  const response = await fetch("/api/jobs/", { method: "POST", body: formData, signal });

  if (!response.ok) {
    // The 404 case is almost always the API not being reachable rather than a
    // bad request, so name the likely cause instead of just the status code.
    throw new Error(
      response.status === 404
        ? "Upload failed (404): the API isn't reachable — is the backend running?"
        : `Upload failed: ${response.status}`,
    );
  }

  const job = (await response.json()) as JobCreateResponse;
  return { ...job, locationUsed: coords != null };
}
