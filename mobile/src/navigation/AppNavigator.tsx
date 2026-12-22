import React from 'react';
import { StyleSheet, View, ActivityIndicator, TouchableOpacity, Text, Platform } from 'react-native';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useAuth } from '../auth/useAuth';
import { AuthNavigator } from './AuthNavigator';
import { DashboardScreen } from '../screens/DashboardScreen';
import { MyPetsScreen } from '../screens/MyPetsScreen';
import { RequestListScreen } from '../screens/RequestListScreen';
import { ScheduleScreen } from '../screens/ScheduleScreen';
import { BookingsScreen } from '../screens/BookingsScreen';
import { RequestDetailScreen } from '../screens/RequestDetailScreen';
import { ClientRequestDetailScreen } from '../screens/ClientRequestDetailScreen';
import { IntakeScreen } from '../screens/IntakeScreen';
import { COLORS } from '../theme/colors';
import { AdminTabParamList, ClientStackParamList } from './types';
import {
  buildTabBarStyle,
  DETAIL_SCREEN_BACK_TITLE,
  safeNavigateBack,
} from './navigationSafety';

const AdminTab = createBottomTabNavigator<AdminTabParamList>();
const StaffTab = createBottomTabNavigator();
const ClientTab = createBottomTabNavigator();

interface HeaderBackButtonProps {
  onPress: () => void;
  tintColor?: string;
}

const HeaderBackButton: React.FC<HeaderBackButtonProps> = ({ onPress, tintColor }) => (
  <TouchableOpacity
    onPress={onPress}
    accessibilityRole="button"
    accessibilityLabel="Go back"
    hitSlop={{ top: 10, bottom: 10, left: 10, right: 10 }}
    style={styles.headerBackButton}
    activeOpacity={0.7}
  >
    <Text style={[styles.headerBackText, tintColor ? { color: tintColor } : null]}>
      {Platform.OS === 'ios' ? '‹ Back' : '←'}
    </Text>
  </TouchableOpacity>
);

const buildDetailScreenOptions = (role: string | null | undefined) => ({ navigation }: any) => ({
  headerShown: true,
  title: 'Booking Details',
  headerBackTitle: DETAIL_SCREEN_BACK_TITLE,
  headerBackButtonDisplayMode: 'minimal' as const,
  gestureEnabled: true,
  headerStyle: { backgroundColor: COLORS.cardBg },
  headerTintColor: COLORS.text,
  headerTitleStyle: { fontWeight: '800' as const, fontSize: 16 },
  headerLeft: ({ tintColor }: { tintColor?: string }) => (
    <HeaderBackButton
      tintColor={tintColor}
      onPress={() => safeNavigateBack(navigation, role)}
    />
  ),
});

// Admin / Owner Tab Navigator
const AdminTabs = () => {
  const insets = useSafeAreaInsets();
  return (
    <AdminTab.Navigator
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: COLORS.primary,
        tabBarInactiveTintColor: COLORS.textMuted,
        tabBarStyle: buildTabBarStyle(insets.bottom),
        tabBarLabelStyle: {
          fontSize: 12,
          fontWeight: '700',
        },
      }}
    >
      <AdminTab.Screen
        name="Dashboard"
        component={DashboardScreen}
        options={{
          tabBarLabel: 'Dashboard',
          tabBarIcon: ({ color }) => (
            <ActivityIndicator color={color} size="small" animating={false} />
          ),
        }}
      />
      <AdminTab.Screen
        name="Requests"
        component={RequestListScreen}
        options={{
          tabBarLabel: 'Requests',
          tabBarIcon: ({ color }) => (
            <ActivityIndicator color={color} size="small" animating={false} />
          ),
        }}
      />
      <AdminTab.Screen
        name="Schedule"
        component={ScheduleScreen}
        options={{
          tabBarLabel: 'Schedule',
          tabBarIcon: ({ color }) => (
            <ActivityIndicator color={color} size="small" animating={false} />
          ),
        }}
      />
    </AdminTab.Navigator>
  );
};

// Staff Tab Navigator
const StaffTabs = () => {
  const insets = useSafeAreaInsets();
  return (
    <StaffTab.Navigator
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: COLORS.primary,
        tabBarInactiveTintColor: COLORS.textMuted,
        tabBarStyle: buildTabBarStyle(insets.bottom),
        tabBarLabelStyle: {
          fontSize: 12,
          fontWeight: '700',
        },
      }}
    >
      <StaffTab.Screen
        name="Schedule"
        component={ScheduleScreen}
        options={{
          tabBarLabel: 'Schedule',
          tabBarIcon: ({ color }) => (
            <ActivityIndicator color={color} size="small" animating={false} />
          ),
        }}
      />
    </StaffTab.Navigator>
  );
};

// Client Tab Navigator
const ClientTabs = () => {
  const insets = useSafeAreaInsets();
  return (
    <ClientTab.Navigator
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: COLORS.primary,
        tabBarInactiveTintColor: COLORS.textMuted,
        tabBarStyle: buildTabBarStyle(insets.bottom),
        tabBarLabelStyle: {
          fontSize: 12,
          fontWeight: '700',
        },
      }}
    >
      <ClientTab.Screen
        name="Bookings"
        component={BookingsScreen}
        options={{
          tabBarLabel: 'Bookings',
          tabBarIcon: ({ color }) => (
            <ActivityIndicator color={color} size="small" animating={false} />
          ),
        }}
      />
      <ClientTab.Screen
        name="MyPets"
        component={MyPetsScreen}
        options={{
          tabBarLabel: 'My Pets',
          tabBarIcon: ({ color }) => (
            <ActivityIndicator color={color} size="small" animating={false} />
          ),
        }}
      />
    </ClientTab.Navigator>
  );
};

const AdminStack = createNativeStackNavigator();
const AdminNavigator: React.FC<{ role: string | null | undefined }> = ({ role }) => (
  <AdminStack.Navigator screenOptions={{ headerShown: false }}>
    <AdminStack.Screen
      name="AdminTabs"
      component={AdminTabs}
      options={{ title: DETAIL_SCREEN_BACK_TITLE }}
    />
    <AdminStack.Screen
      name="RequestDetail"
      component={RequestDetailScreen}
      options={buildDetailScreenOptions(role)}
    />
  </AdminStack.Navigator>
);

const StaffStack = createNativeStackNavigator();
const StaffNavigator = () => (
  <StaffStack.Navigator screenOptions={{ headerShown: false }}>
    <StaffStack.Screen
      name="StaffTabs"
      component={StaffTabs}
      options={{ title: DETAIL_SCREEN_BACK_TITLE }}
    />
    <StaffStack.Screen
      name="RequestDetail"
      component={RequestDetailScreen}
      options={buildDetailScreenOptions('staff')}
    />
  </StaffStack.Navigator>
);

const ClientStack = createNativeStackNavigator<ClientStackParamList>();
const ClientNavigator = () => (
  <ClientStack.Navigator screenOptions={{ headerShown: false }}>
    <ClientStack.Screen
      name="ClientTabs"
      component={ClientTabs}
      options={{ title: DETAIL_SCREEN_BACK_TITLE }}
    />
    <ClientStack.Screen
      name="IntakeScreen"
      component={IntakeScreen}
      options={{ headerShown: false }}
    />
    <ClientStack.Screen
      name="ClientRequestDetail"
      component={ClientRequestDetailScreen}
      options={buildDetailScreenOptions('client')}
    />
  </ClientStack.Navigator>
);

export const AppNavigator = () => {
  const { isAuthenticated, role, isLoading } = useAuth();

  if (isLoading) {
    return (
      <View style={styles.loadingContainer}>
        <ActivityIndicator size="large" color={COLORS.primary} />
      </View>
    );
  }

  if (!isAuthenticated) {
    return <AuthNavigator />;
  }

  switch (role) {
    case 'owner':
    case 'admin':
      return <AdminNavigator role={role} />;
    case 'staff':
      return <StaffNavigator />;
    default:
      return <ClientNavigator />;
  }
};

const styles = StyleSheet.create({
  loadingContainer: {
    flex: 1,
    backgroundColor: COLORS.background,
    alignItems: 'center',
    justifyContent: 'center',
  },
  headerBackButton: {
    paddingVertical: 6,
    paddingRight: 12,
    paddingLeft: 2,
    justifyContent: 'center',
  },
  headerBackText: {
    fontSize: 16,
    fontWeight: '700',
    color: COLORS.text,
  },
});
