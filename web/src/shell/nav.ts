import { useSearchParams } from 'react-router-dom';

export function navClass({ isActive }: { isActive: boolean }): string {
  return isActive ? 'nav-link active' : 'nav-link';
}

const CURRENCIES = ['UAH', 'USD', 'ALL'];

/** The chosen ?currency= as a query string for nav links, or '' when none is chosen. */
export function useCurrencyQuery(): string {
  const [params] = useSearchParams();
  const c = params.get('currency');
  return c && CURRENCIES.includes(c) ? `?currency=${c}` : '';
}
