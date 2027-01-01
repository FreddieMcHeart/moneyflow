// How much of the window the clock and the home bar take, in px: 0 in a browser.
// Read from the scroll padding of html, where the browser gives env() as a number.
export function safeEdges(): { top: number; bottom: number } {
  const s = getComputedStyle(document.documentElement);
  return { top: parseFloat(s.scrollPaddingTop) || 0, bottom: parseFloat(s.scrollPaddingBottom) || 0 };
}
