// First-use privacy explainer: shown once per phone before the alerts, reachable from Settings.
import { createMockServer } from '@rv/shared/mock/node';
import { signInAs, signOut } from '@rv/shared/test-utils';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { WAITER_SETTINGS_KEY, useWaiterSettings } from '../lib/settings';
import { renderWaiter, setupWaiterI18n } from '../test/utils';

vi.mock('../lib/sound', () => ({
  playAlertSound: vi.fn(() => true),
  vibrate: vi.fn(() => true),
  audioLocked: () => false,
  installAudioUnlock: () => () => undefined,
}));

const { db, server } = createMockServer({ seedLive: false });
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterEach(() => {
  server.resetHandlers();
  signOut();
});
afterAll(() => server.close());
beforeEach(async () => {
  await setupWaiterI18n('en');
  useWaiterSettings.setState({ privacySeen: false });
  signInAs(db, 'waiter@example.com');
});

const TITLE = 'What this app measures, and what it never does';

describe('waiter privacy explainer', () => {
  it('is shown on first use, before the alerts, and focused', async () => {
    renderWaiter('/');
    const heading = await screen.findByRole('heading', { level: 1, name: TITLE });
    expect(heading).toHaveFocus();
    expect(screen.queryByRole('list', { name: 'Open alerts' })).not.toBeInTheDocument();
    const never = screen.getByRole('list', { name: 'What it never does' });
    expect(never).toHaveTextContent('No face recognition');
    expect(never).toHaveTextContent('no per-waiter reports and no rankings');
    expect(screen.getByRole('list', { name: 'What it measures' })).toHaveTextContent(
      'It does not record who pressed it.',
    );
  });

  it('is shown only once: "Got it" is remembered on this phone', async () => {
    const view = renderWaiter('/');
    await userEvent.click(await screen.findByRole('button', { name: 'Got it' }));
    expect(screen.queryByRole('heading', { name: TITLE })).not.toBeInTheDocument();
    expect(JSON.parse(window.localStorage.getItem(WAITER_SETTINGS_KEY)!).state.privacySeen).toBe(
      true,
    );
    view.unmount();
    renderWaiter('/');
    expect(await screen.findByRole('navigation', { name: 'Screens' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: TITLE })).not.toBeInTheDocument();
  });

  it('can be read again from Settings', async () => {
    useWaiterSettings.setState({ privacySeen: true });
    renderWaiter('/settings');
    await userEvent.click(await screen.findByRole('link', { name: 'What this app measures' }));
    expect(await screen.findByRole('heading', { name: TITLE })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to settings' })).toHaveAttribute(
      'href',
      '/settings',
    );
  });

  it('is available in Hebrew', async () => {
    await setupWaiterI18n('he');
    renderWaiter('/');
    const heading = await screen.findByRole('heading', {
      name: 'מה האפליקציה מודדת, ומה היא אף פעם לא עושה',
    });
    expect(heading).toBeInTheDocument();
    expect(within(document.body).getByRole('button', { name: 'הבנתי' })).toBeInTheDocument();
  });
});
