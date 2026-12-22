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
// Only the main process sees the feed, signing key and staged files. A renderer can
// confirm the offered item, never supply a download address or a local path.
import { createHash, verify } from 'node:crypto';
import { createWriteStream, existsSync, readFileSync, unlinkSync } from 'node:fs';
import { pipeline } from 'node:stream/promises';

export function buildNumber(version) {
  const match = /^(\d+)\.(\d+)\.build(\d{6})$/.exec(version);
  if (!match) throw Error('Invalid desktop release version');
  return match.slice(1).map(Number);
}

function newer(candidate, installed) {
  const current = buildNumber(installed);
  const result = buildNumber(candidate).map((part, index) => part - current[index]);
  return (result.find(difference => difference !== 0) ?? 0) > 0;
}

const releases = 'https://github.com/nanomena/miai-riichi-viewer/releases';

export function archiveName(version, target) {
  buildNumber(version);
  const suffix = { 'win32-x64': 'win-x64.zip', 'linux-x64': 'linux-x64.tar.gz' }[target];
  if (!suffix) throw Error('No desktop release for ' + target);
  return 'Miai-Riichi-Viewer-' + version + '-' + suffix;
}

async function get(url, signal) {
  // GitHub redirects release assets to short-lived download URLs.
  const response = await fetch(url, { signal, redirect: 'follow', credentials: 'omit', cache: 'no-store' });
  if (!response.ok) throw Error('Update request failed (' + response.status + ')');
  return response;
}

export function signedFeed({ target, publicKey, version }) {
  return async signal => {
    const response = await get(releases + '/latest/download/updates.json', signal);
    const { payload, signature } = await response.json();
    if (!verify(null, Buffer.from(payload), publicKey, Buffer.from(signature, 'base64'))) {
      throw Error('Invalid update signature');
    }
    const release = JSON.parse(payload);
    const archive = release.archives[target];
    if (!archive || !/^[a-f0-9]{64}$/.test(archive.sha256) ||
        !Number.isSafeInteger(archive.bytes) || archive.bytes <= 0) {
      throw Error('Invalid update for ' + target);
    }
    if (!newer(release.version, version)) return null;
    // Pin the asset to the signed tag even if Latest changes before the click.
    const name = archiveName(release.version, target);
    const url = releases + '/download/' + release.version + '/' + name;
    return { version: release.version, archive, url };
  };
}

export async function downloadArchive({ url, archive }, path, signal, progress) {
  const response = await get(url, signal);
  const hash = createHash('sha256');
  let received = 0;
  await pipeline(response.body, async function* (source) {
    for await (const chunk of source) {
      received += chunk.length;
      if (received > archive.bytes) throw Error('Update exceeds signed size');
      hash.update(chunk);
      progress(Math.floor(100 * received / archive.bytes));
      yield chunk;
    }
  }, createWriteStream(path, { flags: 'wx' }), { signal });
  if (received !== archive.bytes || hash.digest('hex') !== archive.sha256) throw Error('Update content mismatch');
}

/** One owner for all windows. Opening Settings checks for a release. Automatic downloads are opt-in. */
export function createUpdates({ preference, write, feed, stage, notify, failure, report }) {
  const automatic = feed !== null && existsSync(preference) && readFileSync(preference, 'utf8') === 'true';
  const empty = { version: '', percent: 0 };
  let state = { ...empty, automatic, status: feed === null ? 'unavailable' : 'idle' };
  let offer;
  let pending;
  let running;
  let closed = false;
  function publish(changes) {
    state = { ...state, ...changes };
    notify(state);
    return state;
  }
  async function prepare(signal) {
    publish({ status: 'downloading', version: offer.version, percent: 0 });
    pending = await stage(offer, signal, percent => {
      if (state.percent !== percent) publish({ percent });
    });
    publish({ status: 'ready', percent: 100 });
  }
  function run(background, work) {
    if (closed || !feed || pending || running) return Promise.resolve(state);
    const request = new AbortController();
    const active = { request, background };
    running = active;
    const done = (async () => {
      try {
        await work(request.signal);
      } catch (error) {
        if (!request.signal.aborted) {
          report(`${state.status} ${state.version} ${state.percent}%`, error);
        }
        if (!closed) {
          if (request.signal.aborted) publish({ status: 'available', version: offer.version, percent: 0 });
          else publish({ ...empty, status: 'failed' });
        }
      } finally {
        running = null;
      }
      return state;
    })();
    active.done = done;
    return done;
  }
  function check() {
    return run(true, async signal => {
      if (existsSync(failure)) {
        if (report('install', readFileSync(failure, 'utf8'))) unlinkSync(failure);
        return publish({ ...empty, status: 'failed' });
      }
      publish({ ...empty, status: 'checking' });
      offer = await feed(signal);
      signal.throwIfAborted();
      if (!offer) return publish({ status: 'current' });
      if (state.automatic) await prepare(signal);
      else publish({ status: 'available', version: offer.version });
    });
  }
  return {
    start: () => state.automatic && state.status === 'idle' && !existsSync(failure) ? check() : Promise.resolve(state),
    check,
    download() {
      if (state.status !== 'available') return Promise.resolve(state);
      return run(false, prepare);
    },
    async automatic(enabled) {
      if (closed || !feed || typeof enabled !== 'boolean') return state;
      write(preference, enabled);
      publish({ automatic: enabled });
      if (!enabled && running?.background && state.status === 'downloading') running.request.abort();
      // A cancelled download owns the staging directory until cleanup completes.
      if (enabled && running?.request.signal.aborted) await running.done;
      if (state.automatic && state.status === 'available') return run(true, prepare);
      return state;
    },
    async finish() {
      closed = true;
      if (running) {
        running.request.abort();
        await running.done;
      }
      if (!pending) return;
      try {
        await pending.install();
      } catch (error) {
        // The last window has closed. Surface this failure in Settings on
        // the next launch, just like the Windows helper does after exit.
        report(`install ${state.version}`, error);
        write(failure, String(error));
        throw error;
      }
    },
  };
}
