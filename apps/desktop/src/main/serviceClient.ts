import type { ProcessingServiceHandle } from './pythonService';

export class ServiceClientError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
    public readonly detail?: unknown,
  ) {
    super(message);
  }
}

export interface RequestOptions {
  timeoutMs?: number;
  signal?: AbortSignal;
}

const DEFAULT_TIMEOUT_MS = 30_000;
const LONG_REQUEST_TIMEOUT_MS = 180_000;

function resolveTimeoutMs(pathname: string, method: string): number {
  if (
    pathname.startsWith('/media/import') ||
    pathname.startsWith('/reference/import') ||
    pathname.startsWith('/timeline/generate') ||
    pathname.startsWith('/timeline/auto-captions') ||
    pathname.startsWith('/models/semantic/import') ||
    pathname.startsWith('/models/import') ||
    pathname.startsWith('/training/models/pacing/train')
  ) {
    return LONG_REQUEST_TIMEOUT_MS;
  }
  if (method === 'GET' && (pathname === '/health' || pathname === '/storage')) {
    return 10_000;
  }
  return DEFAULT_TIMEOUT_MS;
}

/**
 * Thin JSON HTTP client scoped to the processing service's loopback
 * base URL and bearer token. Only the main process holds the token;
 * the renderer never sees it.
 */
export class ServiceClient {
  constructor(private readonly handle: ProcessingServiceHandle) {}

  private async request<T>(
    method: string,
    pathname: string,
    body?: unknown,
    options?: RequestOptions,
  ): Promise<T> {
    const timeoutMs = options?.timeoutMs ?? resolveTimeoutMs(pathname, method);
    const timeoutSignal = AbortSignal.timeout(timeoutMs);
    const signal = options?.signal
      ? AbortSignal.any([options.signal, timeoutSignal])
      : timeoutSignal;

    let response: Response;
    try {
      response = await fetch(`${this.handle.baseUrl}${pathname}`, {
        method,
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${this.handle.token}`,
        },
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal,
      });
    } catch (err) {
      if (timeoutSignal.aborted) {
        throw new ServiceClientError(
          `Processing service request timed out after ${Math.round(timeoutMs / 1000)}s: ${method} ${pathname}`,
        );
      }
      throw new ServiceClientError(
        err instanceof Error
          ? `Processing service request failed: ${err.message}`
          : 'Processing service request failed',
      );
    }

    const text = await response.text();
    let data: unknown;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = text.slice(0, 500);
      }
    }

    if (!response.ok) {
      const detail =
        data && typeof data === 'object' && 'detail' in data
          ? (data as { detail: unknown }).detail
          : data;
      throw new ServiceClientError(
        `Processing service request failed: ${method} ${pathname} (${response.status})`,
        response.status,
        detail,
      );
    }
    return data as T;
  }

  get<T>(pathname: string, options?: RequestOptions): Promise<T> {
    return this.request<T>('GET', pathname, undefined, options);
  }

  post<T>(
    pathname: string,
    body?: unknown,
    options?: RequestOptions,
  ): Promise<T> {
    return this.request<T>('POST', pathname, body, options);
  }

  patch<T>(
    pathname: string,
    body?: unknown,
    options?: RequestOptions,
  ): Promise<T> {
    return this.request<T>('PATCH', pathname, body, options);
  }

  delete<T>(pathname: string, options?: RequestOptions): Promise<T> {
    return this.request<T>('DELETE', pathname, undefined, options);
  }
}
