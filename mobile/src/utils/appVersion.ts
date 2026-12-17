import { NativeModules } from 'react-native';
import appJson from '../../app.json';
import { CONFIG } from '../api/config';

export interface AppVersionInfo {
  version: string | null;
  build: string | null;
  environment: string;
}

const nonEmptyString = (value: unknown): string | null => {
  if (typeof value === 'string' && value.trim()) return value.trim();
  if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  return null;
};

/**
 * Resolves installed app version metadata using only existing installed runtime
 * modules. Because eas.json uses appVersionSource="remote", static app.json
 * buildNumber/versionCode placeholders ("1"/1) are NEVER treated as the
 * installed build number — build is emitted only when a native runtime module
 * supplies an authoritative native build version.
 */
export function resolveAppVersionInfo(
  nativeModules: Record<string, any> | null | undefined = NativeModules,
  staticVersion: unknown = appJson?.expo?.version,
  environment: string = CONFIG.APP_ENV,
): AppVersionInfo {
  const expoApp = nativeModules?.ExpoApplication;
  const nativeVersion = nonEmptyString(expoApp?.nativeApplicationVersion);
  const nativeBuild = nonEmptyString(expoApp?.nativeBuildVersion);

  const version = nativeVersion || nonEmptyString(staticVersion);
  return {
    version,
    build: nativeBuild,
    environment,
  };
}

export function formatAppVersionLabel(info: AppVersionInfo = resolveAppVersionInfo()): string {
  const versionPart = info.version ? `Version ${info.version}` : 'Version unavailable';
  const buildPart = info.build ? ` (${info.build})` : '';
  const envPart = info.environment ? ` · ${info.environment}` : '';
  return `${versionPart}${buildPart}${envPart}`;
}
