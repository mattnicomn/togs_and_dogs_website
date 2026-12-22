import { useEffect, useRef } from 'react';
import { AppState, AppStateStatus } from 'react-native';

/**
 * Invokes `onForeground` strictly when the app transitions from background or
 * inactive back to active (e.g. after device lock/unlock or app switching).
 * Never fires on initial mount or active-to-active events, and cleans up its
 * single listener deterministically on unmount.
 */
export const useAppForeground = (onForeground: () => void, enabled = true): void => {
  const callbackRef = useRef(onForeground);
  callbackRef.current = onForeground;

  const previousStateRef = useRef<AppStateStatus>(AppState.currentState || 'active');

  useEffect(() => {
    if (!enabled) return;

    previousStateRef.current = AppState.currentState || 'active';

    const subscription = AppState.addEventListener('change', (nextState: AppStateStatus) => {
      const prev = previousStateRef.current;
      previousStateRef.current = nextState;

      if ((prev === 'background' || prev === 'inactive') && nextState === 'active') {
        callbackRef.current();
      }
    });

    return () => {
      subscription?.remove?.();
    };
  }, [enabled]);
};
