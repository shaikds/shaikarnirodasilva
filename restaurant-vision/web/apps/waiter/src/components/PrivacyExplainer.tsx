// "What this app measures, and what it never does" (user story WTR-01). Shown once on a phone's
// first use, and any time from Settings. Wording follows the staff briefing in
// docs/runbooks/pilot-checklist.md: table and zone level only, nothing per person.
import { useTranslation } from '@rv/shared';
import { CircleCheck, CircleX, ShieldCheck } from 'lucide-react';
import { useEffect, useRef } from 'react';

const MEASURES = ['tables', 'firstVisit', 'queue', 'onIt'] as const;
const NEVER = ['faces', 'recording', 'perPerson', 'evaluation'] as const;

export function PrivacyExplainer({ headingLevel = 1 }: { headingLevel?: 1 | 2 }) {
  const { t } = useTranslation();
  const heading = useRef<HTMLHeadingElement>(null);
  // Move focus to the explainer so screen readers start reading here.
  useEffect(() => heading.current?.focus(), []);
  const H = headingLevel === 1 ? 'h1' : 'h2';
  return (
    <section aria-labelledby="privacy-title" className="flex flex-col gap-4">
      <div className="flex items-start gap-3">
        <ShieldCheck aria-hidden="true" className="h-8 w-8 shrink-0 text-success" />
        <div>
          <H
            id="privacy-title"
            ref={heading}
            tabIndex={-1}
            className="text-xl font-semibold focus:outline-none"
          >
            {t('privacy.title')}
          </H>
          <p className="text-sm text-muted">{t('privacy.intro')}</p>
        </div>
      </div>
      <div className="rounded-2xl border border-border bg-surface p-4 shadow-card">
        <h3 id="privacy-measures" className="mb-2 font-semibold">
          {t('privacy.measuresTitle')}
        </h3>
        <ul aria-labelledby="privacy-measures" className="flex flex-col gap-2">
          {MEASURES.map((k) => (
            <li key={k} className="flex items-start gap-2 text-sm">
              <CircleCheck aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-success" />
              {t(`privacy.measures.${k}`)}
            </li>
          ))}
        </ul>
      </div>
      <div className="rounded-2xl border border-border bg-surface p-4 shadow-card">
        <h3 id="privacy-never" className="mb-2 font-semibold">
          {t('privacy.neverTitle')}
        </h3>
        <ul aria-labelledby="privacy-never" className="flex flex-col gap-2">
          {NEVER.map((k) => (
            <li key={k} className="flex items-start gap-2 text-sm">
              <CircleX aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
              {t(`privacy.never.${k}`)}
            </li>
          ))}
        </ul>
      </div>
      <p className="text-sm text-muted">{t('privacy.feedback')}</p>
    </section>
  );
}
