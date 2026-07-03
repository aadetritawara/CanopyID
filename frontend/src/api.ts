import type { JobCreateResponse } from "./types.ts";

export async function getCurrentLocation(): Promise<GeolocationCoordinates | null> {
  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (position) => resolve(position.coords),
      () => resolve(null), // Permission denied or unavailable
    );
  });
}

export async function createJob(): Promise<JobCreateResponse> {
  const coords: GeolocationCoordinates | null = await getCurrentLocation();

  const response: Response = await fetch("/api/jobs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      latitude: coords?.latitude ?? null,
      longitude: coords?.longitude ?? null,
    }),
  });

  if (!response.ok) {
    throw new Error("Upload failed");
  }

  const data: JobCreateResponse = await response.json();
  return data;
}

export async function uploadToS3(url: string, audioBlob: Blob): Promise<void> {
  const response = await fetch(url, {
    method: "PUT",
    body: audioBlob,
    headers: {
      "Content-Type": "audio/webm",
    },
  });
  if (!response.ok) {
    throw new Error(`S3 Upload failed: ${response.status}`);
  }
}
