// Personas round: the owner's first-run checklist, the "yesterday" card and guiding empty states.
import { createMockServer } from '@rv/shared/mock/node';
import { signInAs, signOut } from '@rv/shared/test-utils';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import {
  markNoticeDownloaded,
  onboardingSteps,
  readOnboarding,
  type OnboardingFacts,
} from '../lib/onboarding';
import { yesterdayIn } from '../lib/range';
import { renderApp, setupDashboardI18n } from '../test/utils';

const { db, server } = createMockServer();
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterEach(() => {
  server.resetHandlers();
  signOut();
});
afterAll(() => server.close());
beforeEach(() => setupDashboardI18n('en'));

let n = 0;
/** A brand-new owner (own org); optionally with one branch. */
function newOwner(withSite: boolean) {
  n += 1;
  const email = `new-owner-${n}@example.com`;
  const user = db.createOrgWithOwner({
    org_name: `Bistro ${n}`,
    name: 'Dana',
    email,
    password: 'secret-pass',
    locale: 'en',
  })!;
  const site = withSite
    ? db.createSite(user.org_id, {
        name: `Bistro ${n} – Main`,
        timezone: 'Asia/Jerusalem',
        locale: 'he',
        currency: 'ILS',
        avg_check_per_guest: 120,
      })
    : null;
  signInAs(db, email);
  return { user, site };
}

const step = (id: string) => screen.getByTestId(`onboarding-${id}`);

describe('onboardingSteps', () => {
  const base: OnboardingFacts = {
    siteIds: [],
    settings: {},
    devices: {},
    configs: {},
    userCount: 1,
    notices: { signage: false, staffNotice: false },
  };

  it('starts with nothing done', () => {
    const steps = onboardingSteps(base);
    expect(steps.map((s) => s.id)).toEqual([
      'branch',
      'avgCheck',
      'pair',
      'setup',
      'staff',
      'notices',
    ]);
    expect(steps.every((s) => !s.done)).toBe(true);
  });

  it('tracks site-level steps per branch and needs both notices', () => {
    const steps = onboardingSteps({
      ...base,
      siteIds: ['a', 'b'],
      devices: { a: [{} as never], b: [] },
      userCount: 3,
      notices: { signage: true, staffNotice: false },
    });
    const pair = steps.find((s) => s.id === 'pair')!;
    expect(pair.done).toBe(false);
    expect(pair.pendingSiteIds).toEqual(['b']);
    expect(pair.progress).toEqual({ done: 1, total: 2 });
    expect(steps.find((s) => s.id === 'branch')!.done).toBe(true);
    expect(steps.find((s) => s.id === 'staff')!.done).toBe(true);
    expect(steps.find((s) => s.id === 'notices')!.done).toBe(false);
  });
});

describe('owner onboarding checklist', () => {
  it('guides an owner with no branch to add one', async () => {
    newOwner(false);
    renderApp('/');
    expect(await screen.findByRole('heading', { name: 'Get started' })).toBeInTheDocument();
    expect(step('branch')).toHaveAttribute('data-done', 'false');
    expect(screen.getByRole('progressbar', { name: '0 of 6 steps done' })).toBeInTheDocument();
    // The empty state offers the next action, not just a message.
    await userEvent.click(screen.getByRole('button', { name: 'Add your first branch' }));
    expect(screen.getByRole('heading', { name: 'New branch' })).toBeInTheDocument();
  });

  it('derives progress from the backend and links each open step', async () => {
    const { site } = newOwner(true);
    renderApp('/');
    await screen.findByRole('heading', { name: 'Get started' });
    await waitFor(() => expect(step('avgCheck')).toHaveAttribute('data-done', 'true'));
    expect(step('branch')).toHaveAttribute('data-done', 'true');
    expect(step('pair')).toHaveAttribute('data-done', 'false');
    expect(within(step('pair')).getByRole('link', { name: 'Get a pairing code' })).toHaveAttribute(
      'href',
      `/sites/${site!.site_id}/settings?tab=devices`,
    );
    expect(within(step('staff')).getByRole('link', { name: 'Invite people' })).toHaveAttribute(
      'href',
      '/users',
    );
    expect(
      within(step('notices')).getByRole('link', { name: 'Open the compliance pack' }),
    ).toHaveAttribute('href', '/compliance');
    expect(screen.getByRole('progressbar', { name: '2 of 6 steps done' })).toBeInTheDocument();
  });

  it('counts compliance downloads and remembers "mark as done" and "hide"', async () => {
    const { user } = newOwner(true);
    markNoticeDownloaded(user.org_id, 'signage');
    expect(readOnboarding(user.org_id)).toMatchObject({ signage: true, staffNotice: false });
    const view = renderApp('/');
    await screen.findByRole('heading', { name: 'Get started' });
    expect(step('notices')).toHaveAttribute('data-done', 'false');
    await userEvent.click(within(step('notices')).getByRole('button', { name: 'Mark as done' }));
    expect(step('notices')).toHaveAttribute('data-done', 'true');
    expect(readOnboarding(user.org_id).staffNotice).toBe(true);

    await userEvent.click(screen.getByRole('button', { name: 'Hide checklist' }));
    expect(screen.queryByRole('heading', { name: 'Get started' })).not.toBeInTheDocument();
    view.unmount();
    renderApp('/');
    await screen.findByRole('heading', { name: 'Overview' });
    expect(screen.queryByRole('heading', { name: 'Get started' })).not.toBeInTheDocument();
  });

  it('marks the notices from the compliance page downloads', async () => {
    const { user } = newOwner(true);
    renderApp('/compliance');
    await screen.findByRole('heading', { name: 'Compliance' });
    // jsdom cannot follow a download link; the click handler is what is under test.
    const stop = (e: Event) => e.preventDefault();
    document.addEventListener('click', stop, true);
    const links = screen.getAllByRole('link', { name: /^Download: / });
    await userEvent.click(
      links.find((l) => /Guest signage.*English/.test(l.getAttribute('aria-label')!))!,
    );
    await userEvent.click(
      links.find((l) => /Staff notice.*English/.test(l.getAttribute('aria-label')!))!,
    );
    document.removeEventListener('click', stop, true);
    expect(readOnboarding(user.org_id)).toMatchObject({ signage: true, staffNotice: true });
  });

  it('guides the owner from an empty live floor to pairing', async () => {
    const { site } = newOwner(true);
    renderApp(`/sites/${site!.site_id}/live`);
    expect(await screen.findByText('No tables yet')).toBeInTheDocument();
    expect(screen.getByText(/Next step: pair the edge device in this branch/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Pair the edge device' })).toHaveAttribute(
      'href',
      `/sites/${site!.site_id}/settings?tab=devices`,
    );
  });
});

describe('owner morning summary', () => {
  it('shows yesterday per branch with estimates and a link to that shift report', async () => {
    signInAs(db, 'demo@example.com');
    renderApp('/');
    const card = await screen.findByRole('list', { name: 'Yesterday at a glance' });
    const rows = within(card).getAllByRole('listitem');
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent('זית – תל אביב');
    const link = await within(rows[0]!).findByRole('link', {
      name: 'Shift report of זית – תל אביב for yesterday',
    });
    expect(link).toHaveAttribute(
      'href',
      `/sites/site-tlv/report?date=${yesterdayIn('Asia/Jerusalem')}`,
    );
    await userEvent.click(link);
    await waitFor(() =>
      expect(screen.getByLabelText('Date')).toHaveValue(yesterdayIn('Asia/Jerusalem')),
    );
  });

  it('never shows per-employee wording', async () => {
    signInAs(db, 'demo@example.com');
    renderApp('/');
    const card = await screen.findByRole('list', { name: 'Yesterday at a glance' });
    expect(card.textContent).not.toMatch(/waiter|employee/i);
  });
});
