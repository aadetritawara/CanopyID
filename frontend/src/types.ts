export interface JobCreateResponse {
  job_id: number;
  upload_url: { url: string; fields: Record<string, string> }; // presigned S3 upload data
}

export interface JobResponse {
  id: number;
  status: "pending" | "classifying" | "classified" | "completed" | "failed";
  created_at: Date;

  latitude: number | null;
  longitude: number | null;

  result_profile: string | null; // optional until langchain is done
  classifications: Classification[]; // empty until lambda done with bird classification
}

export interface Classification {
  bird_name: string;
  confidence_score: number;
  start_time: number;
  end_time: number;
}

export interface SubmitConfirmationPayload {
  status: "classifying";
  message: string;
}

export interface ClassifiedPayload {
  status: "classified";
  message: string;
  classifications: Classification[];
}

export type CompletePayload =
  | { status: "complete"; result_profile: string }
  | { status: "failed"; message?: string; result_profile?: string };

export interface BirdPhoto {
  birdName: string;
  imageUrl: string | null;
  wikipediaUrl: string | null;
}
