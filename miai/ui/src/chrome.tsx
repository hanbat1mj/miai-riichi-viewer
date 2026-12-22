// SPDX-License-Identifier: CPAL-1.0
//
// The contents of this file are subject to the Common Public Attribution License Version
// 1.0 (the “License”); you may not use this file except in compliance with the License.
// You may obtain a copy of the License at https://opensource.org/license/CPAL-1.0. The
// License is based on the Mozilla Public License Version 1.1 but Sections 14 and 15 have
// been added to cover use of software over a computer network and provide for limited
// attribution for the Original Developer. In addition, Exhibit A has been modified to be
// consistent with Exhibit B.
// Software distributed under the License is distributed on an “AS IS” basis, WITHOUT
// WARRANTY OF ANY KIND, either express or implied. See the License for the specific
// language governing rights and limitations under the License.
// The Original Code is Miai Riichi Viewer.
// The Initial Developer of the Original Code is nanomena.
// All portions of the code written by nanomena are Copyright (c) 2026 nanomena. All Rights
// Reserved.
import React from 'react';
import { ScaledCanvas, type CanvasContent } from './CanvasFrame';
import { canvasLayout, DESKTOP_WINDOW, type PortraitForm } from './canvasLayout';
import { flushSync } from 'react-dom';
import { useStrings } from './language';
import { uiLabels } from './labels';
import { chosenThemeCookie, SYSTEM_DARK, type Theme, type ThemeChoice } from './theme';

/** Choose day or night colours: set at once on <html> and remembered in the
 * `.miai.moe` cookie, so every game and the site follow. Each switch (the
 * game homes' corner, the site's horizon) only adds its own motion. */
export function chooseTheme(next: ThemeChoice): void {
  document.documentElement.dataset.theme = next === 'system' ? (matchMedia(SYSTEM_DARK).matches ? 'night' : 'day') : next;
  document.cookie = chosenThemeCookie(next, window.location.hostname, window.location.protocol === 'https:');
}

/** The page's corner turned up in the bottom-right of every game's home, with
 * the other colours showing under it: a click switches day and night on
 * every game and remembers it. The colours on <html> were put there before
 * the first paint (theme.ts), so this starts from them. The other page under
 * the flap carries where a click goes: a moon by day, a sun at night. The new
 * colours turn over the page from the corner along its fold (theme-turn in
 * chrome.css), or at once where the browser has no view transitions or the
 * reader asks for reduced motion. */
export function ThemeCorner(): JSX.Element {
  const t = useStrings(uiLabels);
  const [theme, setTheme] = React.useState<Theme>(
    () => document.documentElement.dataset.theme === 'night' ? 'night' : 'day',
  );
  const next: Theme = theme === 'night' ? 'day' : 'night';
  // Under a mouse the home scrolls in #root (chrome.css), not the window: focus it once, so the keys scroll at once,
  // unless the reader has already put focus somewhere.
  React.useEffect(() => {
    const root = document.getElementById('root')!;
    if (!window.matchMedia('(hover: hover) and (pointer: fine)').matches) return;
    root.tabIndex = -1;
    if (document.activeElement === document.body) root.focus({ preventScroll: true });
    return () => root.removeAttribute('tabindex');
  }, []);
  return (
    <button
      type="button"
      className="theme-corner"
      aria-label={next === 'night' ? t.themeNight : t.themeDay}
      onClick={() => {
        const turn = () => {
          chooseTheme(next);
          flushSync(() => setTheme(next));
        };
        if (!document.startViewTransition || window.matchMedia('(prefers-reduced-motion: reduce)').matches) turn();
        else document.startViewTransition(turn);
      }}
    >
      <svg className="theme-corner-mark" viewBox="0 0 24 24" aria-hidden="true">
        {next === 'night'
          ? <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
          : <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
          </>}
      </svg>
    </button>
  );
}

export interface HomeHeaderProps {
  /** App title, e.g. <>Miai Bridge <span className="beta-badge">beta</span></>. */
  title: React.ReactNode;
  subtitle?: string;
}

/** The `.header` block at the top of every app's home page. */
export function HomeHeader(props: HomeHeaderProps): JSX.Element {
  return (
    <header className="header">
      <h1>{props.title}</h1>
      {props.subtitle && <p className="subtitle">{props.subtitle}</p>}
    </header>
  );
}

export interface GamePaneHeaderProps {
  /** Wordmark next to the connection dot, e.g. "Bridge". */
  brand: string;
  /** Live WebSocket status — drives the dot colour + tooltip. */
  connected: boolean;
  onHome: () => void;
  /** Metadata links after the brand: Table / Board / Dealer / Vul…; a label may come before the value, after it, or both. */
  links: { label?: string; value: React.ReactNode; after?: string }[];
  /** Right-hand cluster (pills, scoreboard/next-hand buttons). */
  right?: React.ReactNode;
}

/**
 * The in-game top bar shared by every game table: brand-as-home-button
 * with the connection dot on the left, game metadata links, and a
 * game-specific right-hand cluster.
 */
export function GamePaneHeader(props: GamePaneHeaderProps): JSX.Element {
  const t = useStrings(uiLabels);
  return (
    <header className="game-pane-header">
      <div className="header-left">
        <button
          type="button"
          className="header-home"
          onClick={props.onHome}
          aria-label={t.backToHome}
        >
          <span
            className={`header-dot${props.connected ? '' : ' header-dot-offline'}`}
            title={props.connected ? t.connected : t.reconnecting}
            aria-hidden="true"
          />
          <strong>{props.brand}</strong>
        </button>
        {props.links.map((link, index) => (
          <React.Fragment key={index}>
            <span className="header-sep">·</span>
            <span className="header-link">
              {link.label ? `${link.label} ` : ''}<strong>{link.value}</strong>{link.after ? ` ${link.after}` : ''}
            </span>
          </React.Fragment>
        ))}
      </div>
      <div className="header-right">{props.right}</div>
    </header>
  );
}

export interface ErrorBubbleProps {
  text: string;
  /** Opens over its anchor, for a control at the foot of a canvas. */
  above?: boolean;
  className?: string;
}

/** Every error beside a control: a red bubble floating over the page. It holds no room, so nothing moves for it. */
export function ErrorBubble(props: ErrorBubbleProps): JSX.Element {
  const classes = ['action-error', props.above ? 'action-error-above' : '', props.className ?? ''].filter(Boolean).join(' ');
  return <p className={classes} role="alert">{props.text}</p>;
}

export interface ActionWithErrorProps {
  /** What went wrong with this button's action, or null for nothing. */
  error: string | null;
  /** The button. */
  children: React.ReactNode;
}

/** A home-page button with its error beside it: a bubble over the page to the button's right (under it on a
 * narrow screen), there only while there is an error, so nothing on the card moves or is held empty for it. */
export function ActionWithError(props: ActionWithErrorProps): JSX.Element {
  return (
    <div className="action-with-error">
      {props.children}
      {props.error !== null && <ErrorBubble text={props.error} />}
    </div>
  );
}

export interface StepIconProps {
  /** One step back or on, or straight to the first or last. */
  kind: 'prev' | 'next' | 'first' | 'last';
}

/** The triangle of every step and replay button, drawn rather than typed: a "◀" glyph takes each system's own
 * symbol font (an emoji on some phones) and sits off its text's line, as the close button's cross once did. */
export function StepIcon(props: StepIconProps): JSX.Element {
  const back = props.kind === 'prev' || props.kind === 'first';
  const end = props.kind === 'first' || props.kind === 'last';
  return (
    <svg className="step-icon" viewBox="0 0 10 10" width="0.85em" height="0.85em" aria-hidden="true"
      style={back ? { transform: 'scaleX(-1)' } : undefined}>
      <path d={end ? 'M0.5 1 6.5 5 0.5 9Z' : 'M1.5 1 9 5 1.5 9Z'} fill="currentColor" />
      {end && <rect x="7.2" y="1" width="2" height="8" rx="0.4" fill="currentColor" />}
    </svg>
  );
}

export interface CloseButtonProps {
  /** What it closes, for screen readers ("Close scoreboard"). */
  label: string;
  onClick: () => void;
  /** A class for the button's place in its header; its look is shared. */
  className?: string;
}

/** The round close button of every popout (scoreboards, play histories, the hands table): one blue circle
 * with a drawn cross, centred whatever the font, the same in every game. */
export function CloseButton(props: CloseButtonProps): JSX.Element {
  return (
    <button type="button" className={['close-button', props.className].filter(Boolean).join(' ')}
      aria-label={props.label} onClick={props.onClick}>
      <svg viewBox="0 0 10 10" width="8" height="8" aria-hidden="true">
        <path d="M1.5 1.5 8.5 8.5 M8.5 1.5 1.5 8.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      </svg>
    </button>
  );
}

/** The live layout for a specified window, shrinking the whole preview to fit the debug page. */
export function DebugCanvas(props: {
  viewport: 'desktop' | { width: number; height: number; portrait: PortraitForm };
  children: CanvasContent;
}): JSX.Element {
  const frame = React.useRef<HTMLDivElement>(null);
  const viewport = props.viewport === 'desktop' ? DESKTOP_WINDOW : props.viewport;
  const layout = canvasLayout(props.viewport === 'desktop' ? 'none' : props.viewport.portrait, viewport, 0);
  const [scale, setScale] = React.useState(1);
  React.useLayoutEffect(() => {
    const el = frame.current!;
    const update = () => setScale(Math.min(1, el.clientWidth / viewport.width));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [viewport.width]);
  return (
    <div ref={frame} className="debug-canvas-frame">
      <div className={layout.portrait ? 'debug-canvas-box portrait' : 'debug-canvas-box'}
        style={{ width: viewport.width * scale, height: viewport.height * scale,
          '--canvas-scale': layout.scale * scale } as React.CSSProperties}>
        <ScaledCanvas className="debug-canvas" layout={{ ...layout, scale: layout.scale * scale }}>{props.children}</ScaledCanvas>
      </div>
    </div>
  );
}
