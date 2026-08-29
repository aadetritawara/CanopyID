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

  const response: Response = await fetch("/api/jobs/", {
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
    throw new Error(`Upload failed: ${response.status}`);
  }

  const data: JobCreateResponse = await response.json();
  return data;
}

export async function uploadToS3(
  upload_data: JobCreateResponse["upload_url"],
  audioBlob: Blob,
): Promise<void> {
  const s3TargetUrl: string = upload_data.url;
  const s3RequiredFields: Record<string, string> = upload_data.fields; // AWS credential fields

  // Prepare the FormData for Amazon S3
  const formData = new FormData();

  // Loop through and append all AWS policy fields
  Object.entries(s3RequiredFields).forEach(([key, value]) => {
    formData.append(key, value);
  });

  // Add the audio file to FormData
  formData.append("file", audioBlob);

  console.log(`Uploading file ...`);

  const s3Response: Response = await fetch(s3TargetUrl, {
    method: "POST",
    body: formData,
  });

  if (!s3Response.ok) {
    const xmlError = await s3Response.text();
    throw new Error(`S3 Upload failed: ${xmlError}`);
  }

  console.log(`Success! File uploaded.`);
}
