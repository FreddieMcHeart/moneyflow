import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import App from '../App';
import { CurrencyToggle } from './CurrencyToggle';
import { MobileTabBar } from './MobileTabBar';
import { Sidebar } from './Sidebar';

describe('shell has no write controls', () => {
  it('renders no form, text input or write-named button (and does render the shell)', () => {
    const { container } = render(
      <MemoryRouter initialEntries={['/months']}>
        <Sidebar />
        <CurrencyToggle />
        <MobileTabBar />
        <App />
      </MemoryRouter>,
    );
    // positive control: the shell is really there, so the absences below mean something
    expect(screen.queryAllByRole('navigation').length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByRole('button', { name: /USD/ })).toBeInTheDocument();

    expect(container.querySelector('form')).toBeNull();
    expect(container.querySelector('input[type="text"], input:not([type]), textarea')).toBeNull();
    expect(screen.queryAllByRole('textbox')).toHaveLength(0);
    expect(screen.queryAllByRole('button', { name: /save|delete|edit|add/i })).toHaveLength(0);
  });
});
