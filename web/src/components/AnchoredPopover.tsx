import { createPortal } from 'react-dom';
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from 'react';

// A dialog panel anchored to an element: portal into document.body, fixed placement, flips up when there is no room below.
// Same pattern as the Select list: a table cell or a container-type parent cannot clip or offset it.
// onDismiss: Escape anywhere ('key') or a press outside the panel and its anchor ('pointer').
export function AnchoredPopover({ anchor, label, onDismiss, children }: { anchor: RefObject<HTMLElement | null>; label: string; onDismiss?: (by: 'key' | 'pointer') => void; children: ReactNode }) {
  const panel = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<CSSProperties>({ position: 'fixed' });
  useLayoutEffect(() => {
    const place = () => {
      const a = anchor.current;
      const el = panel.current;
      if (!a || !el) return;
      const vw = document.documentElement.clientWidth;
      const vh = document.documentElement.clientHeight;
      const r = a.getBoundingClientRect();
      const gap = parseFloat(getComputedStyle(el).getPropertyValue('--s1')) || 0;
      const below = vh - r.bottom;
      const flip = below < el.offsetHeight && r.top > below;
      const left = Math.max(gap, Math.min(r.left, vw - el.offsetWidth - gap));
      setPos(flip ? { position: 'fixed', left, top: 'auto', bottom: vh - r.top + gap } : { position: 'fixed', left, top: r.bottom + gap, bottom: 'auto' });
    };
    place();
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
    // the panel grows after placement (error row, note, token row): place it again
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(place);
    if (ro && panel.current) ro.observe(panel.current);
    return () => {
      ro?.disconnect();
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', place);
    };
  }, [anchor]);
  const dismiss = useRef(onDismiss);
  useEffect(() => {
    dismiss.current = onDismiss;
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented) dismiss.current?.('key');
    };
    const onDown = (e: MouseEvent) => {
      const n = e.target as Node;
      if (panel.current?.contains(n) || anchor.current?.contains(n)) return;
      dismiss.current?.('pointer');
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onDown);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onDown);
    };
  }, [anchor]);
  return createPortal(
    <div ref={panel} role="dialog" aria-label={label} className="popover-panel" style={pos}>
      {children}
    </div>,
    document.body,
  );
}
