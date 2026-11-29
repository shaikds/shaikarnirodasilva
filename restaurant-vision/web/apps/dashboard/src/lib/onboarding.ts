// First-run onboarding for a new owner (user stories OWN-01, CHEF-04). The steps are derived from
// existing endpoints (sites, site settings, devices, site config, users); only the compliance
// notices, which happen on paper, are remembered in this browser.
import {
  queryKeys,
  safeGetItem,
  safeSetItem,
  useApi,
  type DeviceStatus,
  type SiteConfig,
  type SiteSettings,
} from '@rv/shared';
import { useQueries } from '@tanstack/react-query';
import { useCallback, useState } from 'react';

export const ONBOARDING_STEPS = [
  'branch',
  'avgCheck',
  'pair',
  'setup',
  'staff',
  'notices',
] as const;
export type OnboardingStepId = (typeof ONBOARDING_STEPS)[number];

export interface OnboardingFacts {
  siteIds: string[];
  /** Per site, once loaded. Missing entries count as "not done yet". */
  settings: Record<string, SiteSettings | undefined>;
  devices: Record<string, DeviceStatus[] | undefined>;
  configs: Record<string, SiteConfig | undefined>;
  userCount: number;
  notices: NoticeFlags;
}

export interface NoticeFlags {
  signage: boolean;
  staffNotice: boolean;
}

export interface OnboardingStep {
  id: OnboardingStepId;
  done: boolean;
  /** Branches that still need this step (site-level steps only). */
  pendingSiteIds: string[];
  /** Done / total branches for site-level steps; null for org-level steps. */
  progress: { done: number; total: number } | null;
}

function siteStep(
  id: OnboardingStepId,
  siteIds: string[],
  ok: (siteId: string) => boolean,
): OnboardingStep {
  const pending = siteIds.filter((s) => !ok(s));
  return {
    id,
    done: siteIds.length > 0 && pending.length === 0,
    pendingSiteIds: pending,
    progress:
      siteIds.length > 1 ? { done: siteIds.length - pending.length, total: siteIds.length } : null,
  };
}

/** Pure: the checklist for the given facts, in the order an owner should do it. */
export function onboardingSteps(f: OnboardingFacts): OnboardingStep[] {
  const org = (id: OnboardingStepId, done: boolean): OnboardingStep => ({
    id,
    done,
    pendingSiteIds: [],
    progress: null,
  });
  return [
    org('branch', f.siteIds.length > 0),
    siteStep('avgCheck', f.siteIds, (s) => (f.settings[s]?.avg_check_per_guest ?? 0) > 0),
    siteStep('pair', f.siteIds, (s) => (f.devices[s]?.length ?? 0) > 0),
    siteStep('setup', f.siteIds, (s) => (f.configs[s]?.tables.length ?? 0) > 0),
    // The owner is always a user; anyone else means the team was invited.
    org('staff', f.userCount > 1),
    org('notices', f.notices.signage && f.notices.staffNotice),
  ];
}

// ------------------------------------------------------------------ per-browser flags

interface StoredOnboarding extends NoticeFlags {
  dismissed: boolean;
}

const EMPTY: StoredOnboarding = { signage: false, staffNotice: false, dismissed: false };
export const onboardingKey = (orgId: string) => `rv-onboarding:${orgId}`;

export function readOnboarding(orgId: string): StoredOnboarding {
  try {
    const raw = safeGetItem(onboardingKey(orgId));
    if (!raw) return { ...EMPTY };
    const v = JSON.parse(raw) as Partial<StoredOnboarding>;
    return {
      signage: v.signage === true,
      staffNotice: v.staffNotice === true,
      dismissed: v.dismissed === true,
    };
  } catch {
    return { ...EMPTY };
  }
}

export function writeOnboarding(orgId: string, patch: Partial<StoredOnboarding>): StoredOnboarding {
  const next = { ...readOnboarding(orgId), ...patch };
  safeSetItem(onboardingKey(orgId), JSON.stringify(next));
  return next;
}

/** Called by the compliance page when the signage or the staff notice is downloaded. */
export function markNoticeDownloaded(orgId: string | undefined, doc: string) {
  if (!orgId) return;
  if (doc === 'signage') writeOnboarding(orgId, { signage: true });
  if (doc === 'staff-notice') writeOnboarding(orgId, { staffNotice: true });
}

export function useOnboardingFlags(orgId: string | undefined) {
  const [flags, setFlags] = useState<StoredOnboarding>(() =>
    orgId ? readOnboarding(orgId) : { ...EMPTY },
  );
  const update = useCallback(
    (patch: Partial<StoredOnboarding>) => {
      if (orgId) setFlags(writeOnboarding(orgId, patch));
    },
    [orgId],
  );
  return { flags, update };
}

/** Loads settings, devices and config for every branch (shares the cache with other pages). */
export function useOnboardingSiteData(siteIds: string[], enabled: boolean) {
  const api = useApi();
  const settings = useQueries({
    queries: siteIds.map((id) => ({
      queryKey: queryKeys.siteSettings(id),
      queryFn: ({ signal }: { signal: AbortSignal }) => api.getSite(id, signal),
      enabled,
    })),
  });
  const devices = useQueries({
    queries: siteIds.map((id) => ({
      queryKey: queryKeys.devices(id),
      queryFn: ({ signal }: { signal: AbortSignal }) => api.listDevices(id, signal),
      enabled,
    })),
  });
  const configs = useQueries({
    queries: siteIds.map((id) => ({
      queryKey: queryKeys.siteConfig(id),
      queryFn: ({ signal }: { signal: AbortSignal }) => api.getSiteConfig(id, signal),
      enabled,
    })),
  });
  const byId = <T>(rs: { data?: T }[]) =>
    Object.fromEntries(siteIds.map((id, i) => [id, rs[i]?.data])) as Record<string, T | undefined>;
  return {
    loading: [...settings, ...devices, ...configs].some((q) => q.isLoading),
    settings: byId<SiteSettings>(settings),
    devices: byId<DeviceStatus[]>(devices),
    configs: byId<SiteConfig>(configs),
  };
}
