// R2: approval gate codes returned by the backend (R1) when an approval is blocked.
export const APPROVAL_BLOCKED_TENANT = 'APPROVAL_BLOCKED_TENANT';
export const APPROVAL_BLOCKED_MEET_GREET = 'APPROVAL_BLOCKED_MEET_GREET';
export const APPROVAL_BLOCKED_QUOTE = 'APPROVAL_BLOCKED_QUOTE';
export const APPROVAL_BLOCKED_PAYMENT = 'APPROVAL_BLOCKED_PAYMENT';

/**
 * True when an approval failed because the client's Meet & Greet is not recorded.
 * Matches the R1 gate code and, as a fallback, the pre-R1 backend wording, so the
 * "Mark Meet & Greet completed" action works whichever backend is deployed.
 */
export const isMeetGreetBlock = (code, message) => {
  if (code === APPROVAL_BLOCKED_MEET_GREET) return true;
  if (code) return false;
  const text = String(message || '');
  return /meet[\s-]*(&|and)[\s-]*greet/i.test(text) && /(must be marked completed|required)/i.test(text);
};
