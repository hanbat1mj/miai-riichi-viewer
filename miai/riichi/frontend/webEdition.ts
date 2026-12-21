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
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import type { HtmlTagDescriptor, Plugin } from 'vite';

const TITLE = '리치 마작 AI 복기 · Miai';
const DESCRIPTION = '작혼·천봉·마작일번가 패보를 붙여넣으면 Miai가 실수, 악수율, 별점, 운과 실력을 알려줍니다.';
const ANALYTICS = 'https://static.cloudflareinsights.com';

/** What only the public web edition's build does: the head search engines and link previews read, the page for an
 * unknown address, and the headers Cloudflare Pages sends, naming each inline script by its digest. */
export function webEdition(site: Record<string, string>): Plugin {
  const { VITE_SITE_ORIGIN: origin, VITE_API_ORIGIN: api, VITE_ANALYTICS_TOKEN: token } = site;
  let out = '';
  const meta = (key: 'name' | 'property', name: string, content: string): HtmlTagDescriptor => (
    { tag: 'meta', attrs: { [key]: name, content }, injectTo: 'head-prepend' });
  return {
    name: 'miai-web-edition',
    configResolved(config) { out = path.resolve(config.root, config.build.outDir); },
    transformIndexHtml(html) {
      const about = { '@context': 'https://schema.org', '@type': 'WebApplication', name: TITLE, url: `${origin}/`,
        description: DESCRIPTION, applicationCategory: 'GameApplication', operatingSystem: 'Any', inLanguage: ['ko', 'ja', 'en', 'zh-Hans', 'zh-Hant'],
        offers: { '@type': 'Offer', price: '0', priceCurrency: 'KRW' } };
      return {
        html: html.replace(/<!--[^]*?-->\s*/, '').replace('<html lang="en">', '<html lang="ko">')
          .replace(/<title>.*<\/title>/, `<title>${TITLE}</title>`)
          .replace(/\s*<link rel="(?:apple-touch-)?icon"[^>]*>/g, '')
          .replace('<div id="root"></div>', `<div id="root"></div><noscript><h1>${TITLE}</h1><p>${DESCRIPTION}</p><p>원작 <a href="https://riichi.miai.moe/">Miai Mahjong</a></p></noscript>`),
        tags: [
          { tag: 'link', attrs: { rel: 'icon', href: '/favicon.ico', sizes: '32x32' }, injectTo: 'head' },
          { tag: 'link', attrs: { rel: 'icon', href: '/icon.svg', type: 'image/svg+xml' }, injectTo: 'head' },
          { tag: 'link', attrs: { rel: 'apple-touch-icon', href: '/apple-touch-icon.png' }, injectTo: 'head' },
          { tag: 'link', attrs: { rel: 'canonical', href: `${origin}/` }, injectTo: 'head' },
          { tag: 'link', attrs: { rel: 'preconnect', href: api, crossorigin: '' }, injectTo: 'head' },
          meta('name', 'description', DESCRIPTION),
          meta('property', 'og:type', 'website'),
          meta('property', 'og:url', `${origin}/`),
          meta('property', 'og:title', TITLE),
          meta('property', 'og:description', DESCRIPTION),
          meta('property', 'og:image', `${origin}/og.png`),
          meta('property', 'og:image:width', '1200'),
          meta('property', 'og:image:height', '630'),
          meta('property', 'og:image:type', 'image/png'),
          meta('property', 'og:site_name', 'miai.gmsin.dev'),
          meta('property', 'og:locale', 'ko_KR'),
          meta('name', 'twitter:card', 'summary_large_image'),
          meta('name', 'twitter:title', TITLE),
          meta('name', 'twitter:description', DESCRIPTION),
          meta('name', 'twitter:image', `${origin}/og.png`),
          { tag: 'script', attrs: { type: 'application/ld+json' }, children: JSON.stringify(about), injectTo: 'head' },
          ...(token ? [{ tag: 'script', attrs: { defer: true, src: `${ANALYTICS}/beacon.min.js`, 'data-cf-beacon': JSON.stringify({ token }) },
            injectTo: 'body' as const }] : []),
        ],
      };
    },
    closeBundle() {
      const html = fs.readFileSync(path.join(out, 'index.html'), 'utf8');
      const inline = [...html.matchAll(/<script>([^]*?)<\/script>/g)].map(([, code]) => (
        `'sha256-${crypto.createHash('sha256').update(code).digest('base64')}'`));
      const socket = api.replace(/^http/, 'ws');
      const policy = [
        "default-src 'none'", `script-src 'self' ${inline.join(' ')} ${ANALYTICS}`, "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:", "font-src 'self' data:", "media-src 'self'",
        // The author's site is asked only when a visitor pastes one of its review links.
        `connect-src 'self' ${api} ${socket} https://riichi.miai.moe https://cloudflareinsights.com`,
        "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'",
      ].join('; ');
      const file = path.join(out, '_headers');
      fs.writeFileSync(file, fs.readFileSync(file, 'utf8').replace('{{policy}}', policy));
      for (const name of ['robots.txt', 'sitemap.xml']) {
        const at = path.join(out, name);
        fs.writeFileSync(at, fs.readFileSync(at, 'utf8').replaceAll('{{origin}}', origin));
      }
    },
  };
}
