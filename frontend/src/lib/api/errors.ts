export interface ApiError {
  code: string;
  message: string;
  field?: string;
  status?: number;
}

export const NETWORK_ERROR_CODE = "NETWORK_ERROR";
export const UNKNOWN_ERROR_CODE = "UNKNOWN_ERROR";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/**
 * Turns an error body returned by the API into an ApiError.
 * Handles {"error": {"code", "message", "field"?}} and falls back to
 * FastAPI's default {"detail": [...]} shape.
 */
export function toApiError(body: unknown, status?: number): ApiError {
  if (isRecord(body) && isRecord(body.error)) {
    const { code, message, field } = body.error;
    if (typeof code === "string" && typeof message === "string") {
      return {
        code,
        message,
        status,
        ...(typeof field === "string" ? { field } : {}),
      };
    }
  }
  if (isRecord(body) && Array.isArray(body.detail)) {
    return {
      code: "VALIDATION_ERROR",
      message: "The request was not valid.",
      status,
    };
  }
  return {
    code: UNKNOWN_ERROR_CODE,
    message: "Something went wrong. Please try again.",
    status,
  };
}

export function networkError(): ApiError {
  return {
    code: NETWORK_ERROR_CODE,
    message: "We could not reach the server. Check your connection and try again.",
  };
}

export function isApiError(value: unknown): value is ApiError {
  return (
    isRecord(value) &&
    typeof value.code === "string" &&
    typeof value.message === "string"
  );
}
