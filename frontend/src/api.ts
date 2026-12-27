import type { JobCreateResponse } from "./types.ts";

export async function getCurrentLocation(): Promise<GeolocationCoordinates | null> {
  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (position) => resolve(position.coords),
      () => resolve(null), // Permission denied or unavailable
    );
  });
}

export async function submitAudio(audioBlob: Blob): Promise<JobCreateResponse> {
  const coords = await getCurrentLocation();

  // Create a FormData object to send the audio file and optional coordinates
  const formData = new FormData();
  formData.append("file", audioBlob, "recording.webm");
  if (coords?.latitude != null) formData.append("latitude", String(coords.latitude));
  if (coords?.longitude != null) formData.append("longitude", String(coords.longitude));

  // Make the POST request
  const response = await fetch("/api/jobs/", { method: "POST", body: formData });

  if (!response.ok) throw new Error(`Upload failed: ${response.status}`);
  return response.json();
}