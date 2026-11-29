// Printable installation report: coverage per table, cameras, zones, privacy and sign-off.
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { createEdgeMockServer } from '../mock/node';
import { renderEdge, setupEdgeI18n, unlockSetup } from '../test/utils';
import { sampleConfig } from './fixtures';

const { db, server } = createEdgeMockServer({ pin: '2468' });

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterEach(() => {
  server.resetHandlers();
  window.sessionStorage.clear();
});
afterAll(() => server.close());
beforeEach(async () => {
  await setupEdgeI18n('en');
  db.config = sampleConfig();
});

describe('installation report', () => {
  it('needs the setup PIN', async () => {
    renderEdge('/install-report');
    expect(await screen.findByRole('heading', { name: 'Installation report' })).toBeInTheDocument();
    expect(screen.getByText(/needs the setup PIN/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Enter the setup PIN' })).toHaveAttribute('href', '/setup');
  });

  it('renders coverage per table with the reason, cameras, zones and sign-off', async () => {
    unlockSetup('2468');
    renderEdge('/install-report');
    const report = await screen.findByTestId('install-report');
    expect(within(report).getByRole('heading', { level: 1, name: 'Installation report' })).toBeInTheDocument();
    expect(screen.getByTestId('install-report-summary')).toHaveTextContent(
      '1 of 2 tables are counted by a camera (50%).',
    );
    expect(report).toHaveTextContent(/Needs work: fewer than 70% of tables are counted/);

    const tables = screen.getByRole('table', { name: /Every table/ });
    const [, row1, row2] = within(tables).getAllByRole('row');
    expect(row1).toHaveTextContent('Table 1');
    expect(row1).toHaveTextContent('Dining room');
    expect(row1).toHaveTextContent('Counted');
    expect(row2).toHaveTextContent('Table 2');
    expect(row2).toHaveTextContent('No camera sees this table yet.');
    expect(report).toHaveTextContent('Add a ceiling camera.');

    const cams = screen.getByRole('table', { name: 'Cameras' });
    expect(within(cams).getByRole('rowheader', { name: 'Dining room' })).toBeInTheDocument();

    expect(screen.getByRole('region', { name: 'Entrance, staff and privacy' })).toHaveTextContent(
      'Privacy masks',
    );
    expect(screen.getByRole('region', { name: 'Privacy' })).toHaveTextContent(
      'no figure is attributed to an employee',
    );
    const sign = screen.getByRole('region', { name: 'Sign-off' });
    expect(sign).toHaveTextContent('Installer');
    expect(sign).toHaveTextContent('Restaurant owner or manager');
    // Never includes camera addresses or credentials.
    expect(report.textContent).not.toMatch(/rtsp:\/\/|\*\*\*@/);
  });

  it('prints with the browser print dialog', async () => {
    unlockSetup('2468');
    const print = vi.spyOn(window, 'print').mockImplementation(() => undefined);
    renderEdge('/install-report');
    await userEvent.click(await screen.findByRole('button', { name: 'Print or save as PDF' }));
    expect(print).toHaveBeenCalledTimes(1);
    print.mockRestore();
  });

  it('is linked from the coverage step', async () => {
    unlockSetup('2468');
    renderEdge('/setup/coverage');
    expect(await screen.findByRole('link', { name: 'Installation report' })).toHaveAttribute(
      'href',
      '/install-report',
    );
  });

  it('is available in Hebrew', async () => {
    await setupEdgeI18n('he');
    unlockSetup('2468');
    renderEdge('/install-report');
    expect(await screen.findByRole('heading', { level: 1, name: 'דוח התקנה' })).toBeInTheDocument();
    expect(screen.getByTestId('install-report-summary')).toHaveTextContent('1 מתוך 2 שולחנות');
  });
});
