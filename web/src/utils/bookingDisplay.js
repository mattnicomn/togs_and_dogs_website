import { SERVICE_TYPES } from '../generated/contracts.js';

export const AUTHORITATIVE_BUSINESS_TIMEZONE = 'America/New_York';

export function resolveBusinessTimeZone(tenantOrTimeZone) {
  const candidate =
    typeof tenantOrTimeZone === 'string'
      ? tenantOrTimeZone.trim()
      : typeof tenantOrTimeZone?.timezone === 'string'
        ? tenantOrTimeZone.timezone.trim()
        : typeof tenantOrTimeZone?.business_timezone === 'string'
          ? tenantOrTimeZone.business_timezone.trim()
          : '';
  if (!candidate) return AUTHORITATIVE_BUSINESS_TIMEZONE;
  try {
    Intl.DateTimeFormat('en-US', { timeZone: candidate });
    return candidate;
  } catch {
    return AUTHORITATIVE_BUSINESS_TIMEZONE;
  }
}

/**
 * Formats an ISO UTC timestamp into human-readable business-local date and time
 * (defaulting to America/New_York, e.g. "Jan 1, 2030, 5:00 AM EST") without
 * mutating the raw server value.
 */
export function formatBusinessTimestamp(isoValue, tenantOrTimeZone = AUTHORITATIVE_BUSINESS_TIMEZONE) {
  if (isoValue === null || isoValue === undefined) return null;
  const raw = String(isoValue).trim();
  if (!raw) return null;
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  const timeZone = resolveBusinessTimeZone(tenantOrTimeZone);
  return new Intl.DateTimeFormat('en-US', {
    timeZone,
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
    timeZoneName: 'short',
  }).format(parsed);
}

/**
 * Evaluates canonical quote stage presentation for web admin surfaces, matching
 * backend approval gates and mobile quote-stage semantics.
 */
export function evaluateWebQuoteStage(record) {
  const status = typeof record?.status === 'string' ? record.status.trim().toUpperCase() : '';
  const quoteStatus = typeof record?.quote_status === 'string' ? record.quote_status.trim().toUpperCase() : '';
  const amount = typeof record?.quote_amount_cents === 'number' ? record.quote_amount_cents : Number(record?.quote_amount_cents);
  const hasPositiveAmount = Number.isFinite(amount) && amount > 0;
  const currentRevision = record?.quote_revision;
  const acceptedRevision = record?.accepted_quote_revision;
  const acceptedAmount = record?.accepted_quote_amount_cents;

  const revisionMatches =
    acceptedRevision === undefined || acceptedRevision === null
      ? true
      : currentRevision !== undefined && currentRevision !== null && Number(acceptedRevision) === Number(currentRevision);
  const amountMatches =
    acceptedAmount === undefined || acceptedAmount === null
      ? true
      : hasPositiveAmount && Number(acceptedAmount) === Number(amount);

  if (quoteStatus === 'ACCEPTED') {
    if (hasPositiveAmount && revisionMatches && amountMatches) {
      return {
        stage: 'QUOTE_ACCEPTED',
        label: 'Quote Accepted',
        chipClass: 'status-chip status-chip--ready',
        isCurrentAccepted: true,
      };
    }
    return {
      stage: 'QUOTE_REVISION_PENDING',
      label: 'Quote Revision Pending',
      chipClass: 'status-chip status-chip--quoted',
      isCurrentAccepted: false,
    };
  }
  if (quoteStatus === 'DECLINED') {
    return {
      stage: 'QUOTE_DECLINED',
      label: 'Quote Declined',
      chipClass: 'status-chip status-chip--rejected',
      isCurrentAccepted: false,
    };
  }
  if (quoteStatus === 'SENT') {
    return {
      stage: 'QUOTE_SENT',
      label: 'Quote Sent',
      chipClass: 'status-chip status-chip--quoted',
      isCurrentAccepted: false,
    };
  }
  if (quoteStatus === 'DRAFT') {
    return {
      stage: 'QUOTE_DRAFT',
      label: 'Quote Draft',
      chipClass: 'status-chip status-chip--new',
      isCurrentAccepted: false,
    };
  }
  if (status === 'QUOTE_SENT' || status === 'QUOTED') {
    return {
      stage: 'QUOTE_SENT_UNVERIFIED',
      label: 'Quote Sent',
      chipClass: 'status-chip status-chip--quoted',
      isCurrentAccepted: false,
    };
  }
  return {
    stage: 'NONE',
    label: null,
    chipClass: null,
    isCurrentAccepted: false,
  };
}

function cleanNonEmptyString(value) {
  if (typeof value !== 'string') return null;
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : null;
}

/**
 * Resolves valid pet names from any supported booking contract representation:
 * - `pet_name` (string)
 * - `pet_names` (comma-separated string OR string[])
 * - `pets` (array of pet objects with `name` or `pet_name`)
 * Returns null if no valid pet identity exists.
 */
export function resolvePetNames(record) {
  if (!record || typeof record !== 'object') return null;

  const directPetName = cleanNonEmptyString(record.pet_name);
  if (directPetName) return directPetName;

  if (typeof record.pet_names === 'string') {
    const parts = record.pet_names
      .split(',')
      .map((part) => part.trim())
      .filter(Boolean);
    if (parts.length > 0) return parts.join(', ');
  } else if (Array.isArray(record.pet_names)) {
    const parts = record.pet_names
      .map((entry) => cleanNonEmptyString(entry))
      .filter(Boolean);
    if (parts.length > 0) return parts.join(', ');
  }

  if (Array.isArray(record.pets)) {
    const names = record.pets
      .map((pet) => {
        if (typeof pet === 'string') return cleanNonEmptyString(pet);
        if (pet && typeof pet === 'object') {
          return cleanNonEmptyString(pet.name) || cleanNonEmptyString(pet.pet_name);
        }
        return null;
      })
      .filter(Boolean);
    if (names.length > 0) return names.join(', ');
  }

  return null;
}

export function formatBookingPetDisplay(record, fallback = 'Pet not listed') {
  return resolvePetNames(record) ?? fallback;
}

export function formatCanonicalTime(value) {
  if (typeof value !== 'string') return '';
  const trimmed = value.trim();
  const match = /^(\d{1,2}):(\d{2})$/.exec(trimmed);
  if (!match) return trimmed;
  const hour = Number(match[1]);
  const minute = match[2];
  if (Number.isNaN(hour) || hour < 0 || hour > 23) return trimmed;
  const suffix = hour >= 12 ? 'PM' : 'AM';
  const displayHour = hour % 12 || 12;
  return `${displayHour}:${minute} ${suffix}`;
}

export function formatCanonicalWindowRange(start, end) {
  const formattedStart = formatCanonicalTime(start);
  const formattedEnd = formatCanonicalTime(end);
  return formattedStart && formattedEnd ? `${formattedStart}–${formattedEnd}` : '';
}

/**
 * Formats a window ID using authoritative shared SERVICE_TYPES.windows.
 * Preserves unknown/historical strings verbatim and never coerces unknown or
 * missing values to "Anytime".
 */
export function formatWindowIdLabel(windowValue) {
  if (typeof windowValue !== 'string') return null;
  const trimmed = windowValue.trim();
  if (!trimmed) return null;

  const upper = trimmed.toUpperCase();
  if (Object.prototype.hasOwnProperty.call(SERVICE_TYPES.windows, upper)) {
    const meta = SERVICE_TYPES.windows[upper];
    const range = formatCanonicalWindowRange(meta.start, meta.end);
    return range ? `${meta.label} (${range})` : meta.label;
  }

  return trimmed;
}

/**
 * Formats the display schedule window for a booking or occurrence using shared
 * service constants and stored booking-specific data.
 */
export function formatBookingWindow(record, occurrence = null, options = {}) {
  const fallback = options.fallback !== undefined ? options.fallback : 'Schedule not specified';
  const occWindow = formatWindowIdLabel(occurrence?.occurrence_window);
  if (occWindow) return occWindow;

  const serviceKey = typeof record?.service_type === 'string' ? record.service_type.trim() : '';
  const serviceMeta = Object.prototype.hasOwnProperty.call(SERVICE_TYPES.services, serviceKey)
    ? SERVICE_TYPES.services[serviceKey]
    : null;
  const isFixed =
    occurrence?.occurrence_schedule_mode === 'fixed' ||
    record?.canonical_schedule_mode === 'fixed' ||
    serviceMeta?.scheduleMode === 'fixed';

  if (isFixed) {
    const start =
      (typeof occurrence?.start_time === 'string' && occurrence.start_time.trim()) ||
      serviceMeta?.fixedStartTime ||
      null;
    const end =
      (typeof occurrence?.end_time === 'string' && occurrence.end_time.trim()) ||
      serviceMeta?.fixedEndTime ||
      null;
    const range = formatCanonicalWindowRange(start, end);
    if (range) {
      return serviceMeta?.crossesMidnight ? `${range} next morning` : range;
    }
  }

  if (typeof occurrence?.start_time === 'string' && occurrence.start_time.trim()) {
    const range = formatCanonicalWindowRange(occurrence.start_time, occurrence.end_time);
    return range || formatCanonicalTime(occurrence.start_time);
  }

  if (Array.isArray(record?.visit_windows) && record.visit_windows.length > 0) {
    const labels = record.visit_windows.map((w) => formatWindowIdLabel(w)).filter(Boolean);
    if (labels.length > 0) return labels.join(', ');
  }

  const parentWindow = formatWindowIdLabel(record?.visit_window);
  if (parentWindow) return parentWindow;

  const legacyTimeframe = formatWindowIdLabel(record?.timeframe);
  if (legacyTimeframe) return legacyTimeframe;

  return fallback;
}

export function formatPaymentRequirementLabel(requirement) {
  if (typeof requirement !== 'string' || !requirement.trim()) return '';
  switch (requirement.trim().toUpperCase()) {
    case 'NONE':
      return 'No payment required';
    case 'DEPOSIT':
      return 'Deposit required';
    case 'FULL':
      return 'Full payment required';
    default:
      return requirement.trim();
  }
}

/**
 * Resolves payment badge presentation from both payment_status and
 * payment_requirement. NONE and NOT_REQUIRED display "No payment required".
 */
export function resolvePaymentBadge(item) {
  const status =
    typeof item?.payment_status === 'string' ? item.payment_status.trim().toUpperCase() : '';
  const requirement =
    typeof item?.payment_requirement === 'string'
      ? item.payment_requirement.trim().toUpperCase()
      : '';

  if (status === 'PAID') {
    return {
      key: 'paid',
      label: 'Paid',
      chipStyle: { backgroundColor: '#ecfdf5', color: '#065f46', borderColor: '#a7f3d0' },
      cardBadge: { label: 'Paid', className: 'status-chip--ready', style: { backgroundColor: '#10b981', color: '#fff' } },
    };
  }
  if (status === 'PARTIALLY_PAID') {
    return {
      key: 'partially_paid',
      label: 'Partially Paid',
      chipStyle: { backgroundColor: '#eff6ff', color: '#1e40af', borderColor: '#bfdbfe' },
      cardBadge: { label: 'Partially Paid', className: 'status-chip--primary', style: { backgroundColor: '#2563eb', color: '#fff' } },
    };
  }
  if (status === 'PAYMENT_LINK_SENT') {
    return {
      key: 'payment_link_sent',
      label: 'Payment Link Sent',
      chipStyle: { backgroundColor: '#eff6ff', color: '#1e40af', borderColor: '#bfdbfe' },
      cardBadge: { label: 'Payment Link Sent', className: 'status-chip--primary', style: { backgroundColor: '#3b82f6', color: '#fff' } },
    };
  }
  if (status === 'WAIVED') {
    return {
      key: 'waived',
      label: 'Waived',
      chipStyle: { backgroundColor: '#fffbeb', color: '#b45309', borderColor: '#fde68a' },
      cardBadge: { label: 'Waived', className: 'status-chip--neutral', style: { backgroundColor: '#6b7280', color: '#fff' } },
    };
  }
  if (status === 'REFUNDED') {
    return {
      key: 'refunded',
      label: 'Refunded',
      chipStyle: { backgroundColor: '#faf5ff', color: '#6b21a8', borderColor: '#e9d5ff' },
      cardBadge: { label: 'Refunded', className: 'status-chip--neutral', style: { backgroundColor: '#6b7280', color: '#fff' } },
    };
  }
  if (status === 'PAYMENT_FAILED') {
    return {
      key: 'payment_failed',
      label: 'Payment Failed',
      chipStyle: { backgroundColor: '#fef2f2', color: '#dc2626', borderColor: '#fecaca' },
      cardBadge: { label: 'Payment Failed', className: 'status-chip--urgent', style: { backgroundColor: '#ef4444', color: '#fff' } },
    };
  }
  if (status === 'EXPIRED') {
    return {
      key: 'expired',
      label: 'Expired',
      chipStyle: { backgroundColor: '#fffbeb', color: '#b45309', borderColor: '#fde68a' },
      cardBadge: { label: 'Expired', className: 'status-chip--expired', style: { backgroundColor: '#f59e0b', color: '#fff' } },
    };
  }
  if (
    status === 'NOT_REQUIRED' ||
    (requirement === 'NONE' && (!status || status === 'UNPAID'))
  ) {
    return {
      key: 'not_required',
      label: 'No payment required',
      chipStyle: { backgroundColor: '#f3f4f6', color: '#4b5563', borderColor: '#e5e7eb' },
      cardBadge: { label: 'No payment required', className: 'status-chip--neutral', style: { backgroundColor: '#6b7280', color: '#fff' } },
    };
  }
  if (status === 'UNPAID') {
    return {
      key: 'unpaid',
      label: 'Unpaid',
      chipStyle: { backgroundColor: '#f3f4f6', color: '#374151', borderColor: '#e5e7eb' },
      cardBadge: { label: 'Unpaid', className: 'status-chip--pending', style: { backgroundColor: '#9ca3af', color: '#fff' } },
    };
  }
  if (!status) {
    return {
      key: 'unset',
      label: 'Unpaid / Not Set',
      chipStyle: { backgroundColor: '#f3f4f6', color: '#374151', borderColor: '#e5e7eb' },
      cardBadge: { label: 'Unpaid / Not Set', className: 'status-chip--pending', style: { backgroundColor: '#9ca3af', color: '#fff' } },
    };
  }

  return {
    key: 'unknown',
    label: `Payment Status: ${item.payment_status}`,
    chipStyle: { backgroundColor: '#f3f4f6', color: '#374151', borderColor: '#e5e7eb' },
    cardBadge: { label: `Payment Status: ${item.payment_status}`, className: 'status-chip--pending', style: { backgroundColor: '#9ca3af', color: '#fff' } },
  };
}
