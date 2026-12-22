import { COLORS } from '../theme/colors';

export type FallbackRole = 'owner' | 'admin' | 'staff' | 'client';

export interface RoleFallbackDestination {
  stackRoute: 'AdminTabs' | 'StaffTabs' | 'ClientTabs';
  tabRoute: 'Dashboard' | 'Schedule' | 'Bookings';
}

export const DETAIL_SCREEN_BACK_TITLE = 'Back';

export const INTERNAL_TAB_ROUTE_NAMES = ['AdminTabs', 'StaffTabs', 'ClientTabs'] as const;

const ROLE_FALLBACK_MAP: Record<FallbackRole, RoleFallbackDestination> = {
  owner: { stackRoute: 'AdminTabs', tabRoute: 'Dashboard' },
  admin: { stackRoute: 'AdminTabs', tabRoute: 'Dashboard' },
  staff: { stackRoute: 'StaffTabs', tabRoute: 'Schedule' },
  client: { stackRoute: 'ClientTabs', tabRoute: 'Bookings' },
};

export const getRoleFallbackDestination = (
  role: string | null | undefined,
): RoleFallbackDestination | null => {
  if (!role) return null;
  if (Object.prototype.hasOwnProperty.call(ROLE_FALLBACK_MAP, role)) {
    return ROLE_FALLBACK_MAP[role as FallbackRole];
  }
  return null;
};

/**
 * Predictable Back navigation that preserves the originating tab and stack
 * history whenever a valid previous route exists, and only falls back to the
 * caller's role-appropriate home tab when there is no previous route.
 * Never navigates across roles.
 */
export const safeNavigateBack = (
  navigation: {
    canGoBack?: () => boolean;
    goBack?: () => void;
    navigate?: (routeName: string, params?: Record<string, unknown>) => void;
  } | null | undefined,
  role: string | null | undefined,
): boolean => {
  if (!navigation) return false;

  if (typeof navigation.canGoBack === 'function') {
    if (navigation.canGoBack()) {
      navigation.goBack?.();
      return true;
    }
    const fallback = getRoleFallbackDestination(role);
    if (fallback && typeof navigation.navigate === 'function') {
      navigation.navigate(fallback.stackRoute, { screen: fallback.tabRoute });
      return true;
    }
    return false;
  }

  if (typeof navigation.goBack === 'function') {
    navigation.goBack();
    return true;
  }

  return false;
};

/**
 * Derives bottom tab bar height and bottom padding from actual system safe-area
 * insets so Android gesture bars, Android three-button navigation bars, and
 * iPhone home indicators never overlap the tab bar.
 */
export const buildTabBarStyle = (bottomInset: number) => {
  const safeBottom = Number.isFinite(bottomInset) ? Math.max(0, bottomInset) : 0;
  const paddingBottom = Math.max(8, safeBottom);
  return {
    backgroundColor: COLORS.cardBg,
    borderTopColor: COLORS.border,
    height: 52 + paddingBottom,
    paddingBottom,
    paddingTop: 8,
  };
};
