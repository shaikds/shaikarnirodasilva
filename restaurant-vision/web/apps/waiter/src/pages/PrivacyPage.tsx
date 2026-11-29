import { Button, LanguageSwitcher, buttonClass, useTranslation } from '@rv/shared';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { PrivacyExplainer } from '../components/PrivacyExplainer';
import { Shell } from '../components/Shell';
import { useWaiterSettings } from '../lib/settings';

/** First use on this phone: the explainer before anything else, until "Got it". */
export function PrivacyIntro() {
  const { t } = useTranslation();
  const setSeen = useWaiterSettings((s) => s.setPrivacySeen);
  return (
    <main
      id="main"
      className="mx-auto flex min-h-screen max-w-xl flex-col gap-4 px-3 py-4"
      style={{ paddingBottom: 'calc(env(safe-area-inset-bottom) + 1rem)' }}
    >
      <div className="flex justify-end">
        <LanguageSwitcher className="min-h-tap" />
      </div>
      <PrivacyExplainer />
      <Button size="lg" block onClick={() => setSeen(true)}>
        {t('privacy.gotIt')}
      </Button>
    </main>
  );
}

/** `/privacy`: the same explainer, any time, from Settings. */
export function PrivacyPage() {
  const { t, i18n } = useTranslation();
  const Back = i18n.language === 'he' ? ArrowRight : ArrowLeft;
  return (
    <Shell title={t('privacy.short')}>
      <Link to="/settings" className={buttonClass('ghost', 'md', 'mb-3 -ms-2')}>
        <Back aria-hidden="true" className="h-4 w-4" />
        {t('privacy.back')}
      </Link>
      <PrivacyExplainer />
    </Shell>
  );
}
