// "Get started" checklist on the owner's overview until every step is done or it is hidden.
import {
  Button,
  Card,
  buttonClass,
  cn,
  useMe,
  useTranslation,
  useUsers,
  type SiteSummary,
} from '@rv/shared';
import { CircleCheck, Circle, ExternalLink } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import {
  onboardingSteps,
  useOnboardingFlags,
  useOnboardingSiteData,
  type OnboardingStep,
} from '../lib/onboarding';

export function OnboardingChecklist({ sites }: { sites: SiteSummary[] }) {
  const { t } = useTranslation();
  const me = useMe();
  const orgId = me.data?.org.org_id;
  const { flags, update } = useOnboardingFlags(orgId);
  const siteIds = sites.map((s) => s.site_id);
  const data = useOnboardingSiteData(siteIds, !flags.dismissed);
  const users = useUsers(flags.dismissed ? undefined : orgId);

  if (flags.dismissed || !orgId || data.loading || users.isLoading) return null;
  const steps = onboardingSteps({
    siteIds,
    settings: data.settings,
    devices: data.devices,
    configs: data.configs,
    userCount: users.data?.length ?? 1,
    notices: flags,
  });
  const done = steps.filter((s) => s.done).length;
  if (done === steps.length) return null;

  const names = new Map(sites.map((s) => [s.site_id, s.name]));
  const firstPending = (s: OnboardingStep) => s.pendingSiteIds[0] ?? siteIds[0];
  const edgeUrl = (siteId: string | undefined) => {
    const url = siteId ? data.devices[siteId]?.find((d) => d.local_url)?.local_url : null;
    return url ? `${url.replace(/\/+$/, '')}/setup` : null;
  };

  const action = (step: OnboardingStep): ReactNode => {
    if (step.done) return null;
    const siteId = firstPending(step);
    const linkCls = buttonClass('secondary', 'sm', 'shrink-0');
    // The overview's empty state and header already offer "Add branch".
    if (step.id === 'branch') return null;
    const label = t(`onboarding.steps.${step.id}.action`);
    switch (step.id) {
      case 'avgCheck':
        return (
          <Link to={`/sites/${siteId}/settings?tab=details`} className={linkCls}>
            {label}
          </Link>
        );
      case 'pair':
        return (
          <Link to={`/sites/${siteId}/settings?tab=devices`} className={linkCls}>
            {label}
          </Link>
        );
      case 'setup': {
        const url = edgeUrl(siteId);
        return url ? (
          <a href={url} target="_blank" rel="noreferrer" className={linkCls}>
            <ExternalLink aria-hidden="true" className="h-4 w-4 rtl:-scale-x-100" />
            {label}
          </a>
        ) : null;
      }
      case 'staff':
        return (
          <Link to="/users" className={linkCls}>
            {label}
          </Link>
        );
      case 'notices':
        return (
          <span className="flex flex-wrap gap-2">
            <Link to="/compliance" className={linkCls}>
              {label}
            </Link>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => update({ signage: true, staffNotice: true })}
            >
              {t('onboarding.markDone')}
            </Button>
          </span>
        );
    }
  };

  return (
    <Card
      title={t('onboarding.title')}
      description={t('onboarding.subtitle')}
      className="mb-6"
      actions={
        <Button size="sm" variant="ghost" onClick={() => update({ dismissed: true })}>
          {t('onboarding.hide')}
        </Button>
      }
    >
      <div className="mb-4 flex items-center gap-3">
        <progress
          className="h-2 w-full max-w-xs accent-primary"
          max={steps.length}
          value={done}
          aria-label={t('onboarding.progress', { done, total: steps.length })}
        />
        <span className="text-sm text-muted" aria-hidden="true">
          {t('onboarding.progress', { done, total: steps.length })}
        </span>
      </div>
      <ol className="flex flex-col divide-y divide-border" aria-label={t('onboarding.title')}>
        {steps.map((step) => {
          const pendingName = step.done ? undefined : names.get(firstPending(step) ?? '');
          return (
            <li
              key={step.id}
              className="flex flex-wrap items-start justify-between gap-3 py-3"
              data-testid={`onboarding-${step.id}`}
              data-done={step.done ? 'true' : 'false'}
            >
              <div className="flex min-w-0 flex-1 items-start gap-3">
                {step.done ? (
                  <CircleCheck
                    aria-hidden="true"
                    className="mt-0.5 h-5 w-5 shrink-0 text-success"
                  />
                ) : (
                  <Circle aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-muted" />
                )}
                <div className="min-w-0">
                  <p className={cn('font-medium', step.done && 'text-muted line-through')}>
                    <span className="sr-only">
                      {step.done ? t('onboarding.doneSr') : t('onboarding.todoSr')}:{' '}
                    </span>
                    {t(`onboarding.steps.${step.id}.title`)}
                    {step.progress && (
                      <span className="ms-2 text-sm font-normal text-muted">
                        {t('onboarding.branches', step.progress)}
                      </span>
                    )}
                  </p>
                  {!step.done && (
                    <p className="text-sm text-muted">
                      {t(`onboarding.steps.${step.id}.body`)}
                      {pendingName && step.progress && (
                        <> {t('onboarding.nextBranch', { name: pendingName })}</>
                      )}
                    </p>
                  )}
                </div>
              </div>
              {action(step)}
            </li>
          );
        })}
      </ol>
    </Card>
  );
}
