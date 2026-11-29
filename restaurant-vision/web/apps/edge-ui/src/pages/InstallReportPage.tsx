// Printable installation and coverage report (user story INST-04): what the installer set up,
// which tables are counted and which are not, and what to do about the gaps. The installer
// prints it (or saves it as PDF) and hands it to the owner. Rendered without the app chrome so
// the printout is just the report. Setup PIN required, like the wizard; no images, no addresses
// or credentials of the cameras.
import { Badge, Button, buttonClass, LoadingBlock, useFormatters, useTranslation } from '@rv/shared';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, ArrowRight, Printer } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useLocalApi } from '../api/context';
import { ServerErrors } from '../components/ServerErrors';
import { gapReason, primaryCameraOf } from '../lib/coverage';
import { COVERAGE_KEY, useSetup } from './setup/setupState';

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="break-inside-avoid border-t border-border py-4">
      <h2 id={id} className="mb-2 text-base font-semibold">
        {title}
      </h2>
      {children}
    </section>
  );
}

export function InstallReportPage() {
  const { t, i18n } = useTranslation();
  const f = useFormatters();
  const api = useLocalApi();
  const ctx = useSetup();
  const coverage = useQuery({
    queryKey: COVERAGE_KEY,
    queryFn: ({ signal }) => api.coverage(signal),
    enabled: ctx.pinOk,
  });
  const Back = i18n.language === 'he' ? ArrowRight : ArrowLeft;
  const back = (
    <Link to="/setup/coverage" className={buttonClass('ghost', 'sm', 'print:hidden')}>
      <Back aria-hidden="true" className="h-4 w-4" />
      {t('installReport.back')}
    </Link>
  );

  if (ctx.statusLoading) return <LoadingBlock />;
  if (!ctx.pinOk) {
    return (
      <main className="mx-auto max-w-3xl p-4">
        <h1 className="mb-2 text-xl font-semibold">{t('installReport.title')}</h1>
        <p className="mb-4 text-sm text-muted">{t('installReport.locked')}</p>
        <Link to="/setup" className={buttonClass('primary', 'md')}>
          {t('installReport.unlock')}
        </Link>
      </main>
    );
  }
  if (ctx.configLoading || coverage.isLoading) return <LoadingBlock />;
  if (coverage.isError) return <ServerErrors error={coverage.error} title={t('coverage.failed')} />;

  const config = ctx.serverConfig;
  if (!config) {
    return (
      <main className="mx-auto max-w-3xl p-4">
        {back}
        <h1 className="mb-2 text-xl font-semibold">{t('installReport.title')}</h1>
        <p className="text-sm text-muted">{t('installReport.notSaved')}</p>
      </main>
    );
  }

  const status = ctx.status;
  const uncovered = coverage.data?.uncovered_table_ids ?? [];
  const tables = config.tables;
  const coveredCount = tables.length - tables.filter((tb) => uncovered.includes(tb.table_id)).length;
  const pct = tables.length ? Math.round((coveredCount / tables.length) * 100) : 0;
  const cameraName = (id: string | null) => (id ? (config.cameras.find((c) => c.camera_id === id)?.name ?? id) : '');
  const stream = (id: string) => ctx.streams.find((s) => s.camera_id === id);
  const zones = (kind: string) => config.zones.filter((z) => z.kind === kind).length;
  const masks = zones('privacy') + config.cameras.reduce((n, c) => n + c.privacy_masks.length, 0);
  // Pilot rule (docs/runbooks/pilot-checklist.md): go at 70% of tables and a visible entrance.
  const entranceOk = zones('queue') > 0 && zones('entrance_line') > 0;
  const verdict = tables.length === 0 ? 'none' : pct >= 70 && entranceOk ? (uncovered.length ? 'goPartial' : 'go') : 'camera';
  const yesNo = (ok: boolean) => (
    <Badge tone={ok ? 'success' : 'warning'}>{ok ? t('installReport.yes') : t('installReport.no')}</Badge>
  );
  const th = 'px-2 py-1.5 text-start text-xs font-semibold text-muted';
  const td = 'px-2 py-1.5 text-sm';

  return (
    <main className="mx-auto max-w-3xl bg-surface p-4 text-fg print:max-w-none print:p-0" data-testid="install-report">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 print:hidden">
        {back}
        <Button onClick={() => window.print()}>
          <Printer aria-hidden="true" className="h-4 w-4" />
          {t('installReport.print')}
        </Button>
      </div>

      <header className="mb-2">
        <h1 className="text-2xl font-semibold">{t('installReport.title')}</h1>
        <p className="text-sm text-muted">{t('installReport.subtitle')}</p>
      </header>

      <Section id="ir-site" title={t('installReport.siteTitle')}>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="text-muted">{t('installReport.date')}</dt>
          <dd>{f.date(Date.now() / 1000, config.timezone, 'long')}</dd>
          <dt className="text-muted">{t('review.site')}</dt>
          <dd className="rv-num">{config.site_id}</dd>
          <dt className="text-muted">{t('review.timezone')}</dt>
          <dd className="rv-num">{config.timezone}</dd>
          <dt className="text-muted">{t('installReport.version')}</dt>
          <dd className="rv-num">{status?.version ?? '—'}</dd>
          <dt className="text-muted">{t('installReport.cloud')}</dt>
          <dd>{status?.paired ? t('installReport.paired') : t('installReport.localOnly')}</dd>
          <dt className="text-muted">{t('installReport.configVersion')}</dt>
          <dd className="rv-num">{config.config_version}</dd>
        </dl>
      </Section>

      <Section id="ir-coverage" title={t('installReport.coverageTitle')}>
        <p className="mb-2 text-lg font-semibold" data-testid="install-report-summary">
          {t('installReport.coverageSummary', { covered: coveredCount, total: tables.length, pct })}
        </p>
        <p className="mb-3 text-sm">
          <strong>{t('installReport.verdictLabel')}</strong> {t(`installReport.verdict.${verdict}`)}
        </p>
        {tables.length > 0 && (
          <table className="w-full border-collapse">
            <caption className="sr-only">{t('installReport.tablesCaption')}</caption>
            <thead>
              <tr className="border-b border-border">
                <th scope="col" className={th}>{t('review.tables')}</th>
                <th scope="col" className={th}>{t('installReport.seats')}</th>
                <th scope="col" className={th}>{t('installReport.countedBy')}</th>
                <th scope="col" className={th}>{t('installReport.statusCol')}</th>
              </tr>
            </thead>
            <tbody>
              {tables.map((tb) => {
                const gap = uncovered.includes(tb.table_id);
                const reason = gap ? gapReason(config, tb.table_id) : null;
                return (
                  <tr key={tb.table_id} className="border-b border-border last:border-0">
                    <th scope="row" className={`${td} text-start font-medium`} dir="auto">
                      {t('common:table.name', { label: tb.label })}
                      {tb.section && <span className="font-normal text-muted"> · {tb.section}</span>}
                    </th>
                    <td className={`${td} rv-num`}>{tb.seats}</td>
                    <td className={td} dir="auto">{gap ? '—' : cameraName(primaryCameraOf(config, tb.table_id))}</td>
                    <td className={td}>
                      {!reason ? (
                        <Badge tone="success">{t('installReport.counted')}</Badge>
                      ) : (
                        <span className="text-warning">
                          {reason.kind === 'notPrimary'
                            ? t('coverage.reason.notPrimary', { camera: cameraName(reason.cameraId) })
                            : reason.kind === 'cameraOff'
                              ? t('coverage.reason.cameraOff', { camera: cameraName(reason.cameraId) })
                              : t('coverage.reason.notDrawn')}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        {uncovered.length > 0 && (
          <p className="mt-3 rounded-lg border border-info/40 bg-info-soft p-3 text-sm">
            <strong>{t('coverage.recoCeilingTitle')}</strong> {t('coverage.recoCeilingBody')}
          </p>
        )}
      </Section>

      <Section id="ir-cameras" title={t('installReport.camerasTitle')}>
        {config.cameras.length === 0 ? (
          <p className="text-sm text-muted">{t('installReport.noCameras')}</p>
        ) : (
          <table className="w-full border-collapse">
            <caption className="sr-only">{t('installReport.camerasTitle')}</caption>
            <thead>
              <tr className="border-b border-border">
                <th scope="col" className={th}>{t('installReport.camera')}</th>
                <th scope="col" className={th}>{t('installReport.cameraState')}</th>
                <th scope="col" className={th}>{t('installReport.tablesCounted')}</th>
              </tr>
            </thead>
            <tbody>
              {config.cameras.map((c) => {
                const s = stream(c.camera_id);
                const counted = tables.filter((tb) => !uncovered.includes(tb.table_id) && primaryCameraOf(config, tb.table_id) === c.camera_id).length;
                return (
                  <tr key={c.camera_id} className="border-b border-border last:border-0">
                    <th scope="row" className={`${td} text-start font-medium`} dir="auto">{c.name}</th>
                    <td className={td}>
                      {!c.enabled
                        ? t('installReport.cameraOff')
                        : s?.status
                          ? t(`installReport.cameraStatus.${s.status}`)
                          : t('installReport.cameraUnknown')}
                    </td>
                    <td className={`${td} rv-num`}>{counted}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Section>

      <Section id="ir-zones" title={t('installReport.zonesTitle')}>
        <dl className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-1.5 text-sm">
          <dt className="text-muted">{t('zoneKind.queue')}</dt>
          <dd>{yesNo(zones('queue') > 0)}</dd>
          <dt className="text-muted">{t('zoneKind.entrance_line')}</dt>
          <dd>{yesNo(zones('entrance_line') > 0)}</dd>
          <dt className="text-muted">{t('zoneKind.staff_area')}</dt>
          <dd>{yesNo(zones('staff_area') > 0)}</dd>
          <dt className="text-muted">{t('installReport.masks')}</dt>
          <dd className="rv-num">{masks}</dd>
          <dt className="text-muted">{t('installReport.uniform')}</dt>
          <dd>{yesNo(!!status?.uniform_calibrated)}</dd>
        </dl>
      </Section>

      <Section id="ir-privacy" title={t('installReport.privacyTitle')}>
        <p className="text-sm">{t('installReport.privacyBody')}</p>
      </Section>

      <Section id="ir-sign" title={t('installReport.signTitle')}>
        <div className="grid grid-cols-1 gap-6 text-sm sm:grid-cols-2 print:grid-cols-2">
          {(['installer', 'owner'] as const).map((who) => (
            <div key={who}>
              <p className="font-medium">{t(`installReport.sign.${who}`)}</p>
              <p className="mt-8 border-b border-fg/60" aria-hidden="true" />
              <p className="mt-1 text-xs text-muted">{t('installReport.sign.line')}</p>
            </div>
          ))}
        </div>
      </Section>
    </main>
  );
}
