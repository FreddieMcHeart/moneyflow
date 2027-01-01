import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, describe, expect, it } from 'vitest';
import { setBaseCurrency } from '../format';
import { CurrencyToggle } from './CurrencyToggle';

function Probe() {
  const { search } = useLocation();
  return <output data-testid="search">{search}</output>;
}

function setup(url = '/months') {
  render(
    <MemoryRouter initialEntries={[url]}>
      <CurrencyToggle />
      <Probe />
    </MemoryRouter>,
  );
}

const uah = () => screen.queryByRole('button', { name: /UAH/ });
const usd = () => screen.queryByRole('button', { name: /USD/ });
const all = () => screen.queryByRole('button', { name: /^all$/i });
const currencyParam = () => new URLSearchParams(screen.getByTestId('search').textContent ?? '').get('currency');

describe('CurrencyToggle', () => {
  it('shows UAH, USD and All', () => {
    setup();
    expect(uah()).toBeInTheDocument();
    expect(usd()).toBeInTheDocument();
    expect(all()).toBeInTheDocument();
  });

  it('selects UAH when the URL names UAH', () => {
    setup('/months?currency=UAH');
    expect(uah()).toHaveAttribute('aria-pressed', 'true');
    expect(usd()).toHaveAttribute('aria-pressed', 'false');
    expect(all()).toHaveAttribute('aria-pressed', 'false');
  });

  it('selects the currency named in the URL', () => {
    setup('/months?currency=ALL');
    expect(all()).toHaveAttribute('aria-pressed', 'true');
    expect(uah()).toHaveAttribute('aria-pressed', 'false');
  });

  it('writes ?currency=USD to the URL when USD is clicked', async () => {
    setup();
    await userEvent.click(usd()!);
    expect(currencyParam()).toBe('USD');
    expect(usd()).toHaveAttribute('aria-pressed', 'true');
  });

  it('writes ?currency=UAH back to the URL when UAH is clicked after USD', async () => {
    setup('/months?currency=USD');
    await userEvent.click(uah()!);
    expect(currencyParam()).toBe('UAH');
    expect(uah()).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('CurrencyToggle default is All', () => {
  it('selects All when the URL has no currency param', () => {
    setup();
    expect(all()).toHaveAttribute('aria-pressed', 'true');
    expect(uah()).toHaveAttribute('aria-pressed', 'false');
    expect(usd()).toHaveAttribute('aria-pressed', 'false');
  });

  it('writes ?currency=UAH to the URL when UAH is clicked', async () => {
    setup('/months?currency=ALL');
    await userEvent.click(uah()!);
    expect(currencyParam()).toBe('UAH');
  });

  it('removes the currency param when All is clicked', async () => {
    setup('/months?currency=USD');
    await userEvent.click(all()!);
    expect(currencyParam()).toBeNull();
    expect(all()).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('CurrencyToggle with another base currency (MF-50/T5 A5)', () => {
  afterEach(() => {
    setBaseCurrency('UAH');
    localStorage.clear();
  });

  it.each(['EUR', 'USD'])('renders no buttons with base %s', (base) => {
    setBaseCurrency(base);
    setup();
    expect(screen.queryAllByRole('button')).toHaveLength(0);
  });
});
