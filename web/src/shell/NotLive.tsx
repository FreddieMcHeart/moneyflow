import type { Meta } from '../api';

export function NotLive({ mark }: { mark: Meta['not_live'] }) {
  if (!mark) return null;
  return (
    <div className="copy-bar" role="status">
      <span className="copy-bar-title">Copy, read only</span>
      <span className="copy-bar-note">Changes are off.</span>
      {mark.live_at && <a className="copy-bar-link" href={mark.live_at}>Open the live app</a>}
    </div>
  );
}
