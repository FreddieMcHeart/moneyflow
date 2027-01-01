import { useSearchParams } from 'react-router-dom';
import { baseCurrency } from '../format';

const OPTIONS = [
  { value: 'UAH', label: '₴ UAH' },
  { value: 'USD', label: '$ USD' },
  { value: 'ALL', label: 'All' },
];

export function CurrencyToggle() {
  const [params, setParams] = useSearchParams();
  const raw = params.get('currency');
  const current = OPTIONS.some((o) => o.value === raw) ? raw : 'ALL';

  // another base: nothing is converted
  if (baseCurrency() !== 'UAH') return null;

  function choose(value: string) {
    const next = new URLSearchParams(params);
    if (value === 'ALL') next.delete('currency');
    else next.set('currency', value);
    setParams(next);
  }

  return (
    <div className="segmented" role="group" aria-label="Currency">
      {OPTIONS.map((o) => (
        <button key={o.value} type="button" aria-pressed={current === o.value} onClick={() => choose(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
