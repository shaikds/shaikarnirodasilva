// Why a table is not counted, and the fix (shared by the coverage step and the printable
// installation report).
import type { SiteConfig } from '@rv/shared';

export type GapReason =
  | { kind: 'notPrimary'; zoneId: string; cameraId: string }
  | { kind: 'cameraOff'; cameraId: string }
  | { kind: 'notDrawn' };

export function gapReason(config: SiteConfig, tableId: string): GapReason {
  const enabled = new Set(config.cameras.filter((c) => c.enabled).map((c) => c.camera_id));
  const zones = config.zones.filter((z) => z.kind === 'table' && z.table_id === tableId);
  const primary = zones.find((z) => z.primary);
  if (primary && !enabled.has(primary.camera_id)) return { kind: 'cameraOff', cameraId: primary.camera_id };
  const candidate = zones.find((z) => enabled.has(z.camera_id));
  if (candidate) return { kind: 'notPrimary', zoneId: candidate.zone_id, cameraId: candidate.camera_id };
  return { kind: 'notDrawn' };
}

/** The camera that counts `tableId` (its primary table zone), if any. */
export function primaryCameraOf(config: SiteConfig, tableId: string): string | null {
  return config.zones.find((z) => z.kind === 'table' && z.table_id === tableId && z.primary)?.camera_id ?? null;
}
