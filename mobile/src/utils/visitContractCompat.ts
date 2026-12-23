// AG-4B: response-shape compatibility guards for the PR #114 rev 4 / PR #116 routed
// visit-level reads. A missing, legacy or incompatible backend response (for example
// an older deployment that ignores `view=` and returns `{ requests: [...] }`) must
// fail safely as an error — never be adapted into an empty queue or zero counts.

const isObject = (value: unknown): value is Record<string, any> =>
  Boolean(value) && typeof value === 'object' && !Array.isArray(value);

export const INCOMPATIBLE_VISIT_RESPONSE_MESSAGE =
  'The visit schedule service returned an unexpected response. Existing booking views remain available.';

export const isCompatibleVisitListPayload = (payload: unknown): boolean =>
  isObject(payload) &&
  typeof payload.complete === 'boolean' &&
  (payload.complete === false || Array.isArray(payload.visits)) &&
  (typeof payload.queue === 'string' || typeof payload.scope === 'string' || payload.complete === false);

export const isCompatibleVisitCountsPayload = (payload: unknown): boolean =>
  isObject(payload) && isObject(payload.counts);

export const isCompatibleCancellationRequestsPayload = (payload: unknown): boolean =>
  isObject(payload) &&
  typeof payload.complete === 'boolean' &&
  (payload.complete === false || Array.isArray(payload.requests));

export const isCompatibleClientVisitsPayload = (payload: unknown): boolean =>
  isObject(payload) && Array.isArray(payload.visits);

export class IncompatibleVisitResponseError extends Error {
  code: string;
  constructor() {
    super(INCOMPATIBLE_VISIT_RESPONSE_MESSAGE);
    this.name = 'IncompatibleVisitResponseError';
    this.code = 'INCOMPATIBLE_VISIT_RESPONSE';
  }
}
