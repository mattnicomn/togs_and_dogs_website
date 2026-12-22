import { SERVICE_TYPES } from '../contracts/generatedContracts';

export interface PetNameSource {
  pet_name?: unknown;
  pet_names?: unknown;
  pets?: unknown;
}

export interface WindowRecordSource {
  service_type?: unknown;
  canonical_schedule_mode?: unknown;
  visit_windows?: unknown;
  visit_window?: unknown;
  timeframe?: unknown;
}

export interface OccurrenceWindowSource {
  occurrence_window?: unknown;
  occurrence_schedule_mode?: unknown;
  start_time?: unknown;
  end_time?: unknown;
}

export interface PaymentDisplaySource {
  payment_status?: unknown;
  payment_requirement?: unknown;
}

export type PaymentBadgeTone = 'paid' | 'partial' | 'pending' | 'neutral' | 'refunded' | 'danger' | 'unpaid';

export interface PaymentDisplayPresentation {
  label: string;
  tone: PaymentBadgeTone;
  color: string;
  bgColor: string;
  borderColor: string;
}

/**
 * Extracts validated, human-readable pet names from any supported booking contract
 * representation (`pet_name` string, `pet_names` string or string[], or `pets[].name`).
 * Returns null when no valid pet name exists.
 */
export function resolvePetNames(source: PetNameSource | null | undefined): string | null {
  if (!source || typeof source !== 'object') return null;

  if (typeof source.pet_name === 'string' && source.pet_name.trim()) {
    return source.pet_name.trim();
  }

  if (Array.isArray(source.pet_names)) {
    const names = source.pet_names
      .filter((name): name is string => typeof name === 'string' && Boolean(name.trim()))
      .map((name) => name.trim());
    if (names.length > 0) return names.join(', ');
  } else if (typeof source.pet_names === 'string' && source.pet_names.trim()) {
    const names = source.pet_names
      .split(',')
      .map((part) => part.trim())
      .filter(Boolean);
    if (names.length > 0) return names.join(', ');
  }

  if (Array.isArray(source.pets)) {
    const names = source.pets
      .map((pet) => {
        if (typeof pet === 'string') return pet;
        if (pet && typeof pet === 'object') {
          const obj = pet as { name?: unknown; pet_name?: unknown };
          return typeof obj.name === 'string' && obj.name.trim() ? obj.name : obj.pet_name;
        }
        return null;
      })
      .filter((name): name is string => typeof name === 'string' && Boolean(name.trim()))
      .map((name) => name.trim());
    if (names.length > 0) return names.join(', ');
  }

  return null;
}

/**
 * Display label for pet headings/cards (never returns empty string or "this booking"
 * when valid pet identity is present).
 */
export function formatBookingPetDisplay(source: PetNameSource | null | undefined): string {
  return resolvePetNames(source) || 'Pet not listed';
}

export function formatCanonicalTime(value: string | null | undefined): string {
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

export function formatCanonicalWindowRange(
  start: string | null | undefined,
  end: string | null | undefined,
): string {
  const formattedStart = formatCanonicalTime(start);
  const formattedEnd = formatCanonicalTime(end);
  return formattedStart && formattedEnd ? `${formattedStart}–${formattedEnd}` : '';
}

/**
 * Formats a window identifier (canonical or historical) using the authoritative
 * shared SERVICE_TYPES.windows contract. Preserves unknown/historical strings
 * verbatim and never silently converts unknown/missing values to "Anytime".
 */
export function formatWindowIdLabel(windowValue: unknown): string | null {
  if (typeof windowValue !== 'string') return null;
  const trimmed = windowValue.trim();
  if (!trimmed) return null;

  const upper = trimmed.toUpperCase();
  const windows = SERVICE_TYPES.windows as Record<
    string,
    { label: string; start: string | null; end: string | null }
  >;

  if (Object.prototype.hasOwnProperty.call(windows, upper)) {
    const meta = windows[upper];
    const range = formatCanonicalWindowRange(meta.start, meta.end);
    return range ? `${meta.label} (${range})` : meta.label;
  }

  // Preserve explicitly stored historical or custom schedule labels verbatim.
  return trimmed;
}

/**
 * Formats the display schedule window for a booking or exact occurrence using
 * shared service constants and stored booking-specific window data.
 * Never fabricates "Anytime" when schedule data is absent or unknown.
 */
export function formatBookingWindow(
  record: WindowRecordSource | null | undefined,
  occurrence?: OccurrenceWindowSource | null,
): string {
  // 1. Explicit occurrence window (e.g. MORNING / MIDDAY / EVENING / historical)
  const occWindow = formatWindowIdLabel(occurrence?.occurrence_window);
  if (occWindow) return occWindow;

  // 2. Fixed-schedule service (e.g. OVERNIGHT 9:00 PM–7:00 AM next morning)
  const serviceKey = typeof record?.service_type === 'string' ? record.service_type.trim() : '';
  const services = SERVICE_TYPES.services as Record<string, any>;
  const serviceMeta = Object.prototype.hasOwnProperty.call(services, serviceKey)
    ? services[serviceKey]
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

  // 3. Explicit occurrence start/end time when no window ID is stored
  if (typeof occurrence?.start_time === 'string' && occurrence.start_time.trim()) {
    const range = formatCanonicalWindowRange(
      occurrence.start_time,
      typeof occurrence.end_time === 'string' ? occurrence.end_time : null,
    );
    return range || formatCanonicalTime(occurrence.start_time);
  }

  // 4. Parent canonical visit_windows array
  if (Array.isArray(record?.visit_windows) && record.visit_windows.length > 0) {
    const labels = record.visit_windows
      .map((w) => formatWindowIdLabel(w))
      .filter((label): label is string => Boolean(label));
    if (labels.length > 0) return labels.join(', ');
  }

  // 5. Parent single visit_window
  const parentWindow = formatWindowIdLabel(record?.visit_window);
  if (parentWindow) return parentWindow;

  // 6. Legacy stored timeframe (preserved if explicitly stored)
  const legacyTimeframe = formatWindowIdLabel(record?.timeframe);
  if (legacyTimeframe) return legacyTimeframe;

  // 7. Unknown / unspecified — never silently coerce to "Anytime"
  return 'Schedule not specified';
}

export function formatPaymentRequirementLabel(requirement: unknown): string {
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
 * Maps canonical and legacy payment requirement + payment status into truthful
 * human-readable labels. NONE and verified NOT_REQUIRED display "No payment required",
 * while preserving unpaid, pending, partially paid, paid, refunded, waived, and unknown states.
 */
export function formatPaymentDisplay(
  source: PaymentDisplaySource | null | undefined,
): PaymentDisplayPresentation {
  const status =
    typeof source?.payment_status === 'string'
      ? source.payment_status.trim().toUpperCase()
      : '';
  const requirement =
    typeof source?.payment_requirement === 'string'
      ? source.payment_requirement.trim().toUpperCase()
      : '';

  if (status === 'PAID') {
    return {
      label: 'Paid',
      tone: 'paid',
      color: '#065f46',
      bgColor: '#ecfdf5',
      borderColor: '#a7f3d0',
    };
  }
  if (status === 'PARTIALLY_PAID') {
    return {
      label: 'Partially Paid',
      tone: 'partial',
      color: '#1e40af',
      bgColor: '#eff6ff',
      borderColor: '#bfdbfe',
    };
  }
  if (status === 'PAYMENT_LINK_SENT') {
    return {
      label: 'Link Sent — payment pending',
      tone: 'pending',
      color: '#b45309',
      bgColor: '#fffbeb',
      borderColor: '#fde68a',
    };
  }
  if (status === 'WAIVED') {
    return {
      label: 'Waived',
      tone: 'neutral',
      color: '#4b5563',
      bgColor: '#f3f4f6',
      borderColor: '#e5e7eb',
    };
  }
  if (status === 'REFUNDED') {
    return {
      label: 'Refunded',
      tone: 'refunded',
      color: '#dc2626',
      bgColor: '#fef2f2',
      borderColor: '#fecaca',
    };
  }
  if (status === 'PAYMENT_FAILED') {
    return {
      label: 'Payment Failed',
      tone: 'danger',
      color: '#dc2626',
      bgColor: '#fef2f2',
      borderColor: '#fecaca',
    };
  }
  if (status === 'EXPIRED') {
    return {
      label: 'Payment Link Expired',
      tone: 'pending',
      color: '#b45309',
      bgColor: '#fffbeb',
      borderColor: '#fde68a',
    };
  }
  if (
    status === 'NOT_REQUIRED' ||
    (requirement === 'NONE' && (!status || status === 'UNPAID'))
  ) {
    return {
      label: 'No payment required',
      tone: 'neutral',
      color: '#4b5563',
      bgColor: '#f3f4f6',
      borderColor: '#e5e7eb',
    };
  }
  if (status === 'UNPAID') {
    return {
      label: 'Unpaid',
      tone: 'unpaid',
      color: '#374151',
      bgColor: '#f9fafb',
      borderColor: '#e5e7eb',
    };
  }
  if (!status) {
    return {
      label: 'Unpaid / Not Set',
      tone: 'unpaid',
      color: '#374151',
      bgColor: '#f9fafb',
      borderColor: '#f3f4f6',
    };
  }

  // Unrecognized non-empty status: preserve truthfully without claiming paid or no payment required.
  return {
    label: `Payment Status: ${source?.payment_status}`,
    tone: 'unpaid',
    color: '#374151',
    bgColor: '#f9fafb',
    borderColor: '#e5e7eb',
  };
}
