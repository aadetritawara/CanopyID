import type { BirdPhoto } from "./types";

const WIKIPEDIA_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary";

async function fetchBirdPhoto(birdName: string): Promise<BirdPhoto> {
  try {
    const response = await fetch(
      `${WIKIPEDIA_SUMMARY_URL}/${encodeURIComponent(birdName)}`,
    );

    if (!response.ok) {
      return { birdName, imageUrl: null, wikipediaUrl: null };
    }

    const data = await response.json();

    return {
      birdName,
      imageUrl: data.thumbnail?.source ?? null,
      wikipediaUrl: data.content_urls?.desktop?.page ?? null,
    };
  } catch {
    return { birdName, imageUrl: null, wikipediaUrl: null };
  }
}

export async function getBirdPhotos(birdNames: string[]): Promise<BirdPhoto[]> {
  return Promise.all(birdNames.map(fetchBirdPhoto));
}
