// Owner's morning card (user story OWN-02): yesterday per branch, each in its own time zone,
// composed from the existing shift report endpoint. Branch level only, never per employee.
import {
  Card,
  EstimateBadge,
  LoadingBlock,
  queryKeys,
  useApi,
  useTranslation,
  type ShiftReport,
  type SiteSummary,
} from '@rv/shared';
import { useQueries } from '@tanstack/react-query';
import { Sunrise } from 'lucide-react';
import { Link } from 'react-router-dom';
import { yesterdayIn } from '../lib/range';
import { useFmt } from '../lib/useFmt';

function BranchRow({
  site,
  report,
  failed,
}: {
  site: SiteSummary;
  report: ShiftReport | undefined;
  failed: boolean;
}) {
  const { t } = useTranslation();
  const f = useFmt();
  const s = report?.summary;
  const roi = report?.roi;
  const quiet = !!s && s.sessions === 0 && s.walkaways === 0;
  const item = (label: string, value: string, estimate = false) => (
    <div className="min-w-0">
      <dt className="flex items-center gap-1 text-xs text-muted">
        {label}
        {estimate && <EstimateBadge />}
      </dt>
      <dd className="text-lg font-semibold">{value}</dd>
    </div>
  );
  return (
    <li className="py-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold" dir="auto">
          {site.name}
        </p>
        {report && (
          <Link
            to={`/sites/${site.site_id}/report?date=${report.date}`}
            className="text-sm font-medium text-primary hover:underline"
            aria-label={t('morning.openReportFor', { name: site.name })}
          >
            {t('morning.openReport')}
          </Link>
        )}
      </div>
      {failed ? (
        <p className="text-sm text-danger">{t('common:errors.generic')}</p>
      ) : !s || !roi ? (
        <LoadingBlock />
      ) : quiet ? (
        <p className="text-sm text-muted">{t('morning.noData')}</p>
      ) : (
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
          {item(t('morning.guests'), f.num(s.guests_served))}
          {item(t('morning.turnover'), f.num(s.turnover_per_table, 1))}
          {item(t('morning.walkaways'), f.num(s.walkaways))}
          {item(t('morning.response'), f.dur(s.waiter_response_p50_s))}
          {item(t('morning.lostRevenue'), f.money(roi.lost_revenue.value, roi.currency), true)}
          {item(t('morning.extraRevenue'), f.money(roi.extra_revenue.value, roi.currency), true)}
        </dl>
      )}
    </li>
  );
}

export function MorningSummary({ sites }: { sites: SiteSummary[] }) {
  const { t } = useTranslation();
  const api = useApi();
  const reports = useQueries({
    queries: sites.map((site) => {
      const date = yesterdayIn(site.timezone);
      return {
        queryKey: queryKeys.shiftReport(site.site_id, date),
        queryFn: ({ signal }: { signal: AbortSignal }) =>
          api.getShiftReport(site.site_id, date, signal),
      };
    }),
  });
  return (
    <Card
      title={
        <span className="inline-flex items-center gap-2">
          <Sunrise aria-hidden="true" className="h-5 w-5 text-warning" />
          {t('morning.title')}
        </span>
      }
      description={t('morning.subtitle')}
      className="mb-6"
    >
      <ul className="divide-y divide-border" aria-label={t('morning.title')}>
        {sites.map((site, i) => (
          <BranchRow
            key={site.site_id}
            site={site}
            report={reports[i]?.data}
            failed={!!reports[i]?.isError}
          />
        ))}
      </ul>
    </Card>
  );
}
