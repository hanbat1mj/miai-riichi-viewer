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
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { Options } from 'react-markdown';
import { frontmatterDate, parseFrontmatter } from './frontmatter';
import type { Catalog, Language } from './i18n';
import { useLanguage } from './language';
import { lazyComponent } from './pageImport';
import { chromeStrings } from './strings';

/** A custom fenced block (```name) drawn by a page's own component, which receives the block's text. */
export type MarkdownBlocks = Record<string, (props: { text: string; language: Language }) => JSX.Element>;

/** A same-site page route ("/arcade"), as opposed to a file ("/x.pdf") or an external address: only these are
 *  followed inside the page. */
function isRoute(href: string | undefined): href is string {
  return href !== undefined && /^\/(?!\/)[^.?#]*$/.test(href);
}

/** The language and text of a fenced block's <code> child. */
function codeInfo(children: React.ReactNode): { lang: string | null; text: string } {
  const el = Array.isArray(children) ? children.find(child => React.isValidElement(child)) : children;
  if (!React.isValidElement(el)) return { lang: null, text: '' };
  const props = el.props as { className?: string; children?: React.ReactNode };
  const lang = /language-(\w+)/.exec(props.className ?? '')?.[1] ?? null;
  return { lang, text: String(props.children ?? '').replace(/\n$/, '') };
}

export interface MarkdownBodyProps {
  markdown: string;
  /** The language the document is written in, handed to its blocks. */
  language: Language;
  /** The page's own fenced blocks, by name; any other fenced block stays code. */
  blocks: MarkdownBlocks;
  /** Follows a link to one of the site's own pages. */
  navigate: (path: string) => void;
  rehypePlugins: NonNullable<Options['rehypePlugins']>;
}

/** The one Markdown renderer of every page: GFM, the page's own fenced blocks, and links to the site's own pages
 *  followed inside the page. */
export function MarkdownBody(props: MarkdownBodyProps): JSX.Element {
  const { blocks, navigate, language } = props;
  const components = React.useMemo(() => ({
    pre(pre: { children?: React.ReactNode }) {
      const { lang, text } = codeInfo(pre.children);
      const Block = lang === null ? undefined : blocks[lang];
      return Block === undefined ? <pre>{pre.children}</pre> : <Block text={text} language={language} />;
    },
    a({ node: _node, ...link }: React.AnchorHTMLAttributes<HTMLAnchorElement> & { node?: unknown }) {
      const { href } = link;
      if (!isRoute(href)) return <a {...link} />;
      return <a {...link} onClick={e => { e.preventDefault(); navigate(href); }} />;
    },
  }), [blocks, navigate, language]);
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={props.rehypePlugins} components={components}>
      {props.markdown}
    </ReactMarkdown>
  );
}

/** One language's text of a document: suspends until the text is in, then renders its children with it. */
export type DocumentText = React.LazyExoticComponent<(props: { children: (source: string) => React.ReactNode }) => JSX.Element>;

/** A document in every language: the English original and its translations (`<name>.<language>.md` beside it), each
 *  language's text a chunk of its own, loaded when that language is first shown. */
export type MarkdownDocuments = Catalog<DocumentText>;

/** The document whose text in each language `load` imports (`() => import('./name.<language>.md?raw')`); made once,
 *  at module scope. */
export function markdownDocuments(load: Catalog<() => Promise<{ default: string }>>): MarkdownDocuments {
  const text = (language: Language): DocumentText => lazyComponent(() => load[language]().then(document_ => ({
    default: (props: { children: (source: string) => React.ReactNode }) => <>{props.children(document_.default)}</>,
  })));
  return { en: text('en'), ko: text('ko'), 'zh-Hans': text('zh-Hans'), 'zh-Hant': text('zh-Hant'), ja: text('ja') };
}

export interface MarkdownPageProps {
  /** The page's document (`markdownDocuments`). Each language has frontmatter `title` (required) and, where the page
   *  shows its dates, `updated` (YYYY-MM-DD), alone or with the day it was `created`, then the body. */
  documents: MarkdownDocuments;
  /** Back-link label, e.g. "Bridge", rendered as "← Bridge". */
  backLabel: string;
  navigate: (path: string) => void;
  blocks: MarkdownBlocks;
  rehypePlugins: NonNullable<Options['rehypePlugins']>;
}

/**
 * A reading page (changelog, guide, bidding system) written as Markdown: a back-to-home nav, then the
 * `.markdown-page` article with the frontmatter's title and last update over the body, in the player's language.
 * A translated page carries the stats pages' one-segment switch beside its title (as `/vs`'s Flip view), which turns
 * it to the English original and back, with a note under it that the text is a machine translation. Styling lives in @miai/ui/chrome.css under `.page-markdown`.
 * The page draws once its language's text is in. The switch is a transition: the text on screen stays until the
 * other language's is in, then the two change places.
 */
export function MarkdownPage(props: MarkdownPageProps): JSX.Element {
  const [original, setOriginal] = React.useState(false);
  const { language } = useLanguage();
  const shown: Language = original ? 'en' : language;
  const Text = props.documents[shown];
  const toggleOriginal = () => React.startTransition(() => setOriginal(!original));
  return (
    <React.Suspense fallback={null}>
      <Text>
        {source => (
          <MarkdownArticle
            source={source}
            shown={shown}
            toggleOriginal={toggleOriginal}
            backLabel={props.backLabel}
            navigate={props.navigate}
            blocks={props.blocks}
            rehypePlugins={props.rehypePlugins}
          />
        )}
      </Text>
    </React.Suspense>
  );
}

/** `MarkdownPage` with the shown language's text in. */
function MarkdownArticle(props: Omit<MarkdownPageProps, 'documents'> & {
  source: string;
  /** The language `source` is in: the player's, or English while a translated page shows its original. */
  shown: Language;
  toggleOriginal: () => void;
}): JSX.Element {
  const { language } = useLanguage();
  const { shown } = props;
  const original = shown !== language;
  const t = chromeStrings[language];
  const { meta, body } = parseFrontmatter(props.source);
  if (meta.title === undefined) throw new Error('A Markdown page needs a frontmatter title.');
  return (
    <div className="page page-markdown">
      <nav className="markdown-back">
        <a href="/" onClick={e => { e.preventDefault(); props.navigate('/'); }}>
          ← {props.backLabel}
        </a>
        {/* On a translated page, the note that it is a machine translation, at the nav row's other end; under the
            original it keeps its place, unseen. */}
        {language === 'en' ? null : (
          <span className={original ? 'markdown-translation-note markdown-translation-note-off' : 'markdown-translation-note'} lang={language}>
            {t.machineTranslated}
          </span>
        )}
      </nav>
      <article className="markdown-page" lang={shown}>
        <header className="markdown-head">
          <h1>{meta.title}</h1>
          {language === 'en' ? null : (
            <div className="markdown-translation" lang={language}>
              <button type="button" className="secondary-button" onClick={props.toggleOriginal}>
                {original ? t.showTranslation : t.showOriginal}
              </button>
            </div>
          )}
        </header>
        {meta.updated === undefined ? null : (
          <p>
            {meta.created === undefined
              ? chromeStrings[shown].lastUpdate(frontmatterDate(meta.updated))
              : chromeStrings[shown].createdAndUpdated(frontmatterDate(meta.created), frontmatterDate(meta.updated))}
          </p>
        )}
        <MarkdownBody markdown={body} language={shown} blocks={props.blocks} navigate={props.navigate} rehypePlugins={props.rehypePlugins} />
      </article>
    </div>
  );
}
