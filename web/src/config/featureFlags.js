// Build-time web feature flags.
//
// VITE_W1_EXISTING_PET_SELECTION — Workstream 1 existing-pet selection in the
// client intake form (canonical `pet_ids` submission).
//
// Enabled ONLY when the build-time value is exactly the string "true". Every
// other value — "false", empty, unset, "TRUE", "1", etc. — is OFF.
//
// This is a RELEASE-COMPATIBILITY switch, NOT an authorization or security
// boundary. It exists so a web build can ship while the deployed intake backend
// predates W1 ownership validation. The pre-W1 intake backend must still never
// be treated as safely validating untrusted client `pet_ids`; server-side
// ownership validation only exists once the W1 intake release is authorized
// and deployed.
export const isExistingPetSelectionEnabled = () =>
  import.meta.env.VITE_W1_EXISTING_PET_SELECTION === 'true';

// VITE_ADMIN_CREATED_BOOKINGS — the owner "+ New Visit" (Create Visit for Client)
// control. OFF unless exactly "true" (pilot decision B2, 2026-12-14).
//
// Hiding the control is NOT a security fix. The admin-created booking API on the
// intake Lambda still creates bookings as APPROVED without the R1 approval gate;
// that backend bypass stays documented as unresolved until an intake release is
// authorized (it is coupled to W1, which stays inactive).
export const isAdminCreatedBookingEnabled = () =>
  import.meta.env.VITE_ADMIN_CREATED_BOOKINGS === 'true';

// VITE_B3_VISIT_READ_CONTRACT — AG-4B release-compatibility gate for PR #114 (rev 4)
// and PR #116 visit-level read views (`view=visits`, `view=visit_counts`,
// `view=cancellation_requests`, and client `view=visits`).
// Defaults strictly to OFF unless `VITE_B3_VISIT_READ_CONTRACT === 'true'`, preserving
// currently deployed endpoints until backend compatibility is explicitly enabled.
export const resolveVisitReadContractEnabled = (value) => value === 'true';

export const isVisitReadContractEnabled = () =>
  resolveVisitReadContractEnabled(import.meta.env.VITE_B3_VISIT_READ_CONTRACT);
