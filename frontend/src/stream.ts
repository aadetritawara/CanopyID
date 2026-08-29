import type {
  SubmitConfirmationPayload,
  ClassifiedPayload,
  CompletePayload,
} from "./types";

export function startBirdStream(
  jobId: number,
  handlers: {
    onStatusUpdate: (message: string) => void;
    onClassified: (classifications: ClassifiedPayload["classifications"]) => void;
    onComplete: (result: CompletePayload) => void;
    onError?: () => void;
  },
): EventSource {
  const eventSource = new EventSource(`/api/jobs/${jobId}/stream`);

  eventSource.addEventListener("submit_confirmation", (event: Event) => {
    const payload: SubmitConfirmationPayload = JSON.parse((event as MessageEvent).data);
    handlers.onStatusUpdate(payload.message);
  });

  eventSource.addEventListener("classified", (event: Event) => {
    const payload: ClassifiedPayload = JSON.parse((event as MessageEvent).data);
    handlers.onStatusUpdate(payload.message);
    handlers.onClassified(payload.classifications);
  });

  eventSource.addEventListener("complete", (event: Event) => {
    const payload: CompletePayload = JSON.parse((event as MessageEvent).data);
    Promise.resolve(handlers.onComplete(payload)).catch((error) => {
      console.error("Error handling SSE complete event:", error);
    });
    eventSource.close();
  });

  eventSource.onerror = () => {
    handlers.onError?.();
    eventSource.close();
  };

  return eventSource;
}
