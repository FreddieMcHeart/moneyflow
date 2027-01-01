import { createPortal } from 'react-dom';
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from 'react';
import { safeEdges } from './safeEdges';

// A dialog panel anchored to an element: portal into document.body, fixed placement, flips up when there is no room below.
// Same pattern as the Select list: a table cell or a container-type parent cannot clip or offset it.
// side 'right': beside the anchor, level with its top, kept inside the window.
// onDismiss: Escape anywhere ('key') or a press outside the panel and its anchor ('pointer').
export function AnchoredPopover({ anchor, label, side, onDismiss, children }: { anchor: RefObject<HTMLElement | null>; label: string; side?: 'right'; onDismiss?: (by: 'key' | 'pointer') => void; children: ReactNode }) {
  const panel = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<CSSProperties>({ position: 'fixed' });
  useLayoutEffect(() => {
    const place = () => {
      const a = anchor.current;
      const el = panel.current;
      if (!a || !el) return;
      const vw = document.documentElement.clientWidth;
      const vh = document.documentElement.clientHeight;
      const safe = safeEdges();
      const r = a.getBoundingClientRect();
      const space = (name: string) => parseFloat(getComputedStyle(el).getPropertyValue(name)) || 0;
      if (side === 'right') {
        const edge = space('--s2');
        const top = Math.max(safe.top + edge, Math.min(r.top, vh - safe.bottom - el.offsetHeight - edge));
        setPos({ position: 'fixed', left: r.right + space('--s4'), top, maxHeight: vh - safe.top - safe.bottom - 2 * edge, overflowY: 'auto' });
        return;
      }
      const gap = space('--s1');
      const below = vh - safe.bottom - r.bottom;
      const flip = below < el.offsetHeight && r.top - safe.top > below;
      const left = Math.max(gap, Math.min(r.left, vw - el.offsetWidth - gap));
      setPos(flip ? { position: 'fixed', left, top: 'auto', bottom: vh - r.top + gap } : { position: 'fixed', left, top: r.bottom + gap, bottom: 'auto' });
    };
    place();
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
    // the panel grows after placement (error row, note): place it again
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(place);
    if (ro && panel.current) ro.observe(panel.current);
    // beside the anchor the panel also moves when the anchor is resized
    if (ro && side && anchor.current) ro.observe(anchor.current);
    return () => {
      ro?.disconnect();
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', place);
    };
  }, [anchor, side]);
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
      // a Select inside the panel puts its list in the body, outside the panel
      if (n instanceof Element && n.closest('.select-list')) return;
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
