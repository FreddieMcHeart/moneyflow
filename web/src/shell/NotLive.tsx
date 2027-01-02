import type { Meta } from '../api';
import { useTexts } from '../i18n';

export function NotLive({ mark }: { mark: Meta['not_live'] }) {
  const t = useTexts();
  if (!mark) return null;
  return (
    <div className="copy-bar" role="status">
      <span className="copy-bar-title">{t.notLive.title}</span>
      <span className="copy-bar-note">{t.notLive.note}</span>
      {mark.live_at && <a className="copy-bar-link" href={mark.live_at}>{t.notLive.open}</a>}
    </div>
  );
}
