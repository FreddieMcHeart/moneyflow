import { useSearchParams } from 'react-router-dom';
import { baseCurrency } from '../format';
import { useTexts } from '../i18n';

const OPTIONS = ['UAH', 'USD', 'ALL'] as const;

export function CurrencyToggle() {
  const t = useTexts();
  const [params, setParams] = useSearchParams();
  const raw = params.get('currency');
  const current = OPTIONS.some((o) => o === raw) ? raw : 'ALL';

  // another base: nothing is converted
  if (baseCurrency() !== 'UAH') return null;

  function choose(value: string) {
    const next = new URLSearchParams(params);
    if (value === 'ALL') next.delete('currency');
    else next.set('currency', value);
    setParams(next);
  }

  return (
    <div className="segmented" role="group" aria-label={t.currency.label}>
      {OPTIONS.map((o) => (
        <button key={o} type="button" aria-pressed={current === o} onClick={() => choose(o)}>
          {t.currency[o]}
        </button>
      ))}
    </div>
  );
}
