import type { JobCreateResponse } from "./types.ts";

export interface SubmitResult extends JobCreateResponse {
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
      () => resolve(null),
      // A missing location fix must not block the upload.
      { timeout: 5000, maximumAge: 600000 },
    );
  });
}

export async function submitAudio(audioBlob: Blob, signal: AbortSignal): Promise<SubmitResult> {
  const coords = await getCurrentLocation();

  const formData = new FormData();
  formData.append("file", audioBlob, "recording.webm");
  if (coords?.latitude != null) formData.append("latitude", String(coords.latitude));
  if (coords?.longitude != null) formData.append("longitude", String(coords.longitude));

  const response = await fetch("/api/jobs/", { method: "POST", body: formData, signal });

  if (!response.ok) {
    throw new Error(
      response.status === 404
        ? "Upload failed (404): the API isn't reachable — is the backend running?"
        : `Upload failed: ${response.status}`,
    );
  }

  const job = (await response.json()) as JobCreateResponse;
  return { ...job, locationUsed: coords != null };
}
