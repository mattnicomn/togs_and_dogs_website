import React from 'react';
import { AppState, AppStateStatus } from 'react-native';
import { act, fireEvent, render } from '@testing-library/react-native';

const mockCapturedStackScreens: Array<{ name: string; options: any }> = [];
const mockCapturedTabScreenOptions: any[] = [];
let mockRole: string | null = 'owner';
let mockBottomInset = 34;

jest.mock('react-native-safe-area-context', () => ({
  SafeAreaProvider: ({ children }: any) => children,
  SafeAreaView: ({ children }: any) => children,
  useSafeAreaInsets: () => ({ top: 44, bottom: mockBottomInset, left: 0, right: 0 }),
}));

jest.mock('@react-navigation/bottom-tabs', () => ({
  createBottomTabNavigator: () => ({
    Navigator: ({ children, screenOptions }: any) => {
      mockCapturedTabScreenOptions.push(screenOptions);
      return children;
    },
    Screen: () => null,
  }),
}));

jest.mock('@react-navigation/native-stack', () => {
  const ReactLocal = require('react');
  return {
    createNativeStackNavigator: () => ({
      Navigator: ({ children }: any) => children,
      Screen: ({ name, options, component: Comp }: any) => {
        mockCapturedStackScreens.push({ name, options });
        return name.endsWith('Tabs') && Comp ? ReactLocal.createElement(Comp) : null;
      },
    }),
  };
});

jest.mock('../src/auth/useAuth', () => ({
  useAuth: () => ({ isAuthenticated: true, isLoading: false, role: mockRole }),
}));

jest.mock('../src/screens/DashboardScreen', () => ({ DashboardScreen: () => null }));
jest.mock('../src/screens/RequestListScreen', () => ({ RequestListScreen: () => null }));
jest.mock('../src/screens/ScheduleScreen', () => ({ ScheduleScreen: () => null }));
jest.mock('../src/screens/BookingsScreen', () => ({ BookingsScreen: () => null }));
jest.mock('../src/screens/MyPetsScreen', () => ({ MyPetsScreen: () => null }));
jest.mock('../src/screens/IntakeScreen', () => ({ IntakeScreen: () => null }));
jest.mock('../src/screens/RequestDetailScreen', () => ({ RequestDetailScreen: () => null }));
jest.mock('../src/screens/ClientRequestDetailScreen', () => ({ ClientRequestDetailScreen: () => null }));

import { AppNavigator } from '../src/navigation/AppNavigator';
import {
  buildTabBarStyle,
  DETAIL_SCREEN_BACK_TITLE,
  getRoleFallbackDestination,
  INTERNAL_TAB_ROUTE_NAMES,
  safeNavigateBack,
} from '../src/navigation/navigationSafety';
import { useAppForeground } from '../src/hooks/useAppForeground';

describe('AG-1 navigation safety and safe-area helpers', () => {
  it('preserves originating stack history when canGoBack() is true', () => {
    const goBack = jest.fn();
    const navigate = jest.fn();
    expect(safeNavigateBack({ canGoBack: () => true, goBack, navigate }, 'owner')).toBe(true);
    expect(goBack).toHaveBeenCalledTimes(1);
    expect(navigate).not.toHaveBeenCalled();
  });

  it.each([
    ['owner', 'AdminTabs', 'Dashboard'],
    ['admin', 'AdminTabs', 'Dashboard'],
    ['staff', 'StaffTabs', 'Schedule'],
    ['client', 'ClientTabs', 'Bookings'],
  ])('falls back only to role-appropriate home route for %s when canGoBack() is false', (role, stackRoute, tabRoute) => {
    const goBack = jest.fn();
    const navigate = jest.fn();
    expect(safeNavigateBack({ canGoBack: () => false, goBack, navigate }, role)).toBe(true);
    expect(goBack).not.toHaveBeenCalled();
    expect(navigate).toHaveBeenCalledWith(stackRoute, { screen: tabRoute });
  });

  it.each(['unknown', '', null, undefined, 'superadmin'])('prevents cross-role or invalid fallback navigation for role %p', (role) => {
    const goBack = jest.fn();
    const navigate = jest.fn();
    expect(safeNavigateBack({ canGoBack: () => false, goBack, navigate }, role as any)).toBe(false);
    expect(goBack).not.toHaveBeenCalled();
    expect(navigate).not.toHaveBeenCalled();
    expect(getRoleFallbackDestination(role as any)).toBeNull();
  });

  it('never exposes internal tab route names in DETAIL_SCREEN_BACK_TITLE', () => {
    for (const internalName of INTERNAL_TAB_ROUTE_NAMES) {
      expect(DETAIL_SCREEN_BACK_TITLE).not.toContain(internalName);
    }
    expect(DETAIL_SCREEN_BACK_TITLE).toBe('Back');
  });

  it('derives bottom tab bar height and padding from Android gesture, 3-button, iOS home indicator, and zero insets', () => {
    expect(buildTabBarStyle(0)).toEqual(expect.objectContaining({ height: 60, paddingBottom: 8, paddingTop: 8 }));
    expect(buildTabBarStyle(24)).toEqual(expect.objectContaining({ height: 76, paddingBottom: 24, paddingTop: 8 }));
    expect(buildTabBarStyle(34)).toEqual(expect.objectContaining({ height: 86, paddingBottom: 34, paddingTop: 8 }));
    expect(buildTabBarStyle(48)).toEqual(expect.objectContaining({ height: 100, paddingBottom: 48, paddingTop: 8 }));
    expect(buildTabBarStyle(-10)).toEqual(expect.objectContaining({ height: 60, paddingBottom: 8 }));
    expect(buildTabBarStyle(Number.NaN)).toEqual(expect.objectContaining({ height: 60, paddingBottom: 8 }));
  });
});

describe('AG-1 useAppForeground lifecycle hook', () => {
  let changeHandler: ((state: AppStateStatus) => void) | null = null;
  const mockRemove = jest.fn();
  let addListenerSpy: jest.SpyInstance;

  beforeEach(() => {
    changeHandler = null;
    mockRemove.mockReset();
    addListenerSpy = jest.spyOn(AppState, 'addEventListener').mockImplementation((_type, handler) => {
      changeHandler = handler as (state: AppStateStatus) => void;
      return { remove: mockRemove } as any;
    });
  });

  afterEach(() => {
    addListenerSpy.mockRestore();
  });

  it('fires strictly on background/inactive -> active transitions and cleans up listener on unmount', async () => {
    const onForeground = jest.fn();
    const Harness = () => {
      useAppForeground(onForeground);
      return null;
    };

    const view = await render(<Harness />);
    expect(addListenerSpy).toHaveBeenCalledTimes(1);
    expect(onForeground).not.toHaveBeenCalled();

    await act(async () => { changeHandler?.('active'); });
    expect(onForeground).not.toHaveBeenCalled();

    await act(async () => { changeHandler?.('background'); });
    expect(onForeground).not.toHaveBeenCalled();
    await act(async () => { changeHandler?.('active'); });
    expect(onForeground).toHaveBeenCalledTimes(1);

    await act(async () => { changeHandler?.('inactive'); });
    await act(async () => { changeHandler?.('active'); });
    expect(onForeground).toHaveBeenCalledTimes(2);

    await view.unmount();
    expect(mockRemove).toHaveBeenCalledTimes(1);
  });
});

describe('AG-1 AppNavigator headers and tab bar safe-area wiring', () => {
  beforeEach(() => {
    mockCapturedStackScreens.length = 0;
    mockCapturedTabScreenOptions.length = 0;
    mockRole = 'owner';
    mockBottomInset = 34;
  });

  it.each([
    ['owner', 'AdminTabs', 'RequestDetail', 'Dashboard'],
    ['staff', 'StaffTabs', 'RequestDetail', 'Schedule'],
    ['client', 'ClientTabs', 'ClientRequestDetail', 'Bookings'],
  ])('configures %s detail header without exposing %s and applies safe-area insets', async (role, tabsRoute, detailRoute, fallbackTab) => {
    mockRole = role;
    const view = await render(<AppNavigator />);
    const tabScreen = mockCapturedStackScreens.find(s => s.name === tabsRoute);
    const detailScreen = mockCapturedStackScreens.find(s => s.name === detailRoute);
    expect(tabScreen?.options?.title).toBe('Back');

    const navWithHistory = { canGoBack: jest.fn(() => true), goBack: jest.fn(), navigate: jest.fn() };
    const optsWithHistory = detailScreen!.options({ navigation: navWithHistory });
    expect(optsWithHistory.headerShown).toBe(true);
    expect(optsWithHistory.title).toBe('Booking Details');
    expect(optsWithHistory.headerBackTitle).toBe('Back');
    expect(optsWithHistory.headerBackButtonDisplayMode).toBe('minimal');
    expect(optsWithHistory.gestureEnabled).toBe(true);

    const BackWithHistory = () => optsWithHistory.headerLeft({ tintColor: '#111' });
    const backView = await render(<BackWithHistory />);
    for (const internalName of INTERNAL_TAB_ROUTE_NAMES) {
      expect(backView.queryByText(new RegExp(internalName))).toBeNull();
    }
    await fireEvent.press(backView.getByLabelText('Go back'));
    expect(navWithHistory.goBack).toHaveBeenCalledTimes(1);
    expect(navWithHistory.navigate).not.toHaveBeenCalled();
    await backView.unmount();

    // When canGoBack() is false, falls back only to the role-appropriate tab
    const navNoHistory = { canGoBack: jest.fn(() => false), goBack: jest.fn(), navigate: jest.fn() };
    const optsNoHistory = detailScreen!.options({ navigation: navNoHistory });
    const BackNoHistory = () => optsNoHistory.headerLeft({ tintColor: '#111' });
    const fallbackView = await render(<BackNoHistory />);
    await fireEvent.press(fallbackView.getByLabelText('Go back'));
    expect(navNoHistory.goBack).not.toHaveBeenCalled();
    expect(navNoHistory.navigate).toHaveBeenCalledWith(tabsRoute, { screen: fallbackTab });
    await fallbackView.unmount();

    // Safe-area inset applied to tabBarStyle
    expect(mockCapturedTabScreenOptions[0]?.tabBarStyle).toEqual(
      expect.objectContaining({ height: 86, paddingBottom: 34 }),
    );
    await view.unmount();
  });
});
