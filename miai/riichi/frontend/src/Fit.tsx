// SPDX-License-Identifier: CPAL-1.0
import React from 'react';

/** Tighter letters at most by this share of the font size, before the line is narrowed as a whole. */
const MOST_SQUEEZE = 0.1;

/** One line that never wraps: where it is wider than its box, its letters close up first, and only then is it
 *  narrowed as a whole to the box's width. The line keeps the box's own alignment. */
export function Fit(props: { children: React.ReactNode; className?: string; title?: string }): JSX.Element {
  const outer = React.useRef<HTMLSpanElement>(null);
  const inner = React.useRef<HTMLSpanElement>(null);
  React.useLayoutEffect(() => {
    const box = outer.current, line = inner.current;
    if (!box || !line) return undefined;
    const fit = () => {
      line.style.letterSpacing = '';
      line.style.transform = '';
      const room = box.clientWidth;
      if (room === 0) return;
      const over = line.scrollWidth - room;
      if (over <= 0) return;
      const chars = Math.max(1, [...(line.textContent ?? '')].length);
      const size = parseFloat(getComputedStyle(line).fontSize) || 14;
      line.style.letterSpacing = `${-Math.min(over / chars, size * MOST_SQUEEZE)}px`;
      const width = line.scrollWidth;
      if (width > room) {
        const align = getComputedStyle(box).textAlign;
        line.style.transformOrigin = align === 'right' || align === 'end' ? 'right center' : align === 'center' ? 'center' : 'left center';
        line.style.transform = `scaleX(${room / width})`;
      }
    };
    fit();
    const watch = new ResizeObserver(fit);
    watch.observe(box);
    return () => watch.disconnect();
  });
  return (
    <span ref={outer} className={`fit${props.className ? ' ' + props.className : ''}`} title={props.title}>
      <span ref={inner} className="fit-line">{props.children}</span>
    </span>
  );
}
