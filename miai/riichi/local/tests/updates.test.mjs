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
import assert from 'node:assert/strict';
import { createHash, createPrivateKey, createPublicKey, sign } from 'node:crypto';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { updateFailure } from '../diagnostics.mjs';
import { createUpdates, downloadArchive, signedFeed } from '../updates.mjs';

const releases = 'https://github.com/nanomena/miai-riichi-viewer/releases';
const privateKey = createPrivateKey({
  format: 'der', type: 'pkcs8',
  key: Buffer.concat([Buffer.from('302e020100300506032b657004220420', 'hex'), Buffer.alloc(32)]),
});
const publicKey = createPublicKey(privateKey);
const version = '0.91.build261217';

function signed() {
  const archives = {};
  for (const target of ['win32-x64', 'linux-x64']) {
    archives[target] = { bytes: target.length, sha256: createHash('sha256').update(target).digest('hex') };
  }
  const payload = JSON.stringify({ version, archives });
  return { payload, signature: sign(null, Buffer.from(payload), privateKey).toString('base64') };
}

for (const [target, suffix] of [['win32-x64', 'win-x64.zip'], ['linux-x64', 'linux-x64.tar.gz']]) {
  test(target + ' checks Latest and downloads the signed tag after confirmation', async t => {
    const folder = await mkdtemp(join(tmpdir(), 'viewer-update-'));
    t.after(() => rm(folder, { recursive: true, force: true }));
    const asset = join(folder, 'archive');
    const urls = [];
    t.mock.method(globalThis, 'fetch', async (url, options) => {
      assert.equal(options.redirect, 'follow');
      assert.equal(options.credentials, 'omit');
      urls.push(url);
      return urls.length === 1 ? Response.json(signed()) : new Response(target);
    });
    let installed = false;
    const states = [];
    const updates = createUpdates({
      report: (stage, error) => updateFailure(folder, version, stage, error),
      preference: join(folder, 'preference'), failure: join(folder, 'failure'),
      feed: signedFeed({ target, version: '0.90.build261217', publicKey }),
      stage: async (offer, signal, progress) => {
        await downloadArchive(offer, asset, signal, progress);
        return { install() { installed = true; } };
      },
      notify: state => states.push(state.status),
    });
    assert.equal((await updates.start()).status, 'idle');
    assert.equal(urls.length, 0);
    assert.equal((await updates.check()).status, 'available');
    assert.deepEqual(urls, [releases + '/latest/download/updates.json']);
    assert.equal((await updates.download()).status, 'ready');
    assert.equal(urls[1], releases + '/download/' + version + '/Miai-Riichi-Viewer-' + version + '-' + suffix);
    assert.equal(await readFile(asset, 'utf8'), target);
    assert.ok(states.includes('downloading'));
    assert.equal(installed, false);
    await updates.finish();
    assert.equal(installed, true);
  });
}

test('current and newer installations do not downgrade and tampering fails verification', async t => {
  const manifest = signed();
  t.mock.method(globalThis, 'fetch', async () => Response.json(manifest));
  const feed = installed => signedFeed({ target: 'linux-x64', publicKey, version: installed });
  const signal = new AbortController().signal;
  assert.equal(await feed(version)(signal), null);
  assert.equal(await feed('0.92.build261217')(signal), null);
  manifest.payload = manifest.payload.replace('0.91', '0.93');
  await assert.rejects(feed(version)(signal), /signature/);
});

test('a changed or truncated download cannot be installed', async t => {
  const folder = await mkdtemp(join(tmpdir(), 'viewer-update-'));
  t.after(() => rm(folder, { recursive: true, force: true }));
  const signal = new AbortController().signal;
  const offer = { url: releases, archive: { bytes: 3, sha256: createHash('sha256').update('app').digest('hex') } };
  let content;
  t.mock.method(globalThis, 'fetch', async () => new Response(content));
  for (content of ['bad', 'ap', 'extra']) {
    await assert.rejects(downloadArchive(offer, join(folder, content), signal, () => {}), /size|mismatch/);
  }
});

test('automatic updates stage the entire release on launch and install on exit', async t => {
  const folder = await mkdtemp(join(tmpdir(), 'viewer-auto-'));
  t.after(() => rm(folder, { recursive: true, force: true }));
  const preference = join(folder, 'preference');
  await writeFile(preference, 'true');
  const target = 'linux-x64';
  t.mock.method(globalThis, 'fetch', async () => Response.json(signed()));
  const events = [];
  const updates = createUpdates({
    report: (stage, error) => updateFailure(folder, version, stage, error),
    preference, failure: join(folder, 'failure'),
    feed: signedFeed({ target, version: '0.90.build261217', publicKey }),
    stage: async offer => {
      assert.equal(offer.version, version);
      events.push('staged');
      return { install() { events.push('installed'); } };
    },
    notify: state => events.push(state.status),
  });
  const state = await updates.start();
  assert.equal(state.version, version);
  assert.deepEqual(events, ['checking', 'downloading', 'staged', 'ready']);
  await updates.finish();
  assert.equal(events.at(-1), 'installed');
});

test('download preference persists, cancels only automatic downloads and keeps the offer', async t => {
  const folder = await mkdtemp(join(tmpdir(), 'viewer-download-'));
  t.after(() => rm(folder, { recursive: true, force: true }));
  const preference = join(folder, 'preference');
  const saved = [];
  const checks = t.mock.fn(async () => ({ version }));
  const installed = [];
  const updates = createUpdates({
    report: (stage, error) => updateFailure(folder, version, stage, error),
    preference, failure: join(folder, 'failure'), feed: checks,
    write: (path, enabled) => {
      assert.equal(path, preference);
      saved.push(enabled);
    },
    stage: async (offer, signal) => {
      if (saved.at(-1)) {
        await new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason)));
      }
      return { install() { installed.push(offer.version); } };
    },
    notify: t.mock.fn(),
  });
  assert.equal((await updates.start()).status, 'idle');
  assert.equal(checks.mock.callCount(), 0);
  assert.equal((await updates.check()).status, 'available');
  const automatic = updates.automatic(true);
  assert.equal((await updates.check()).status, 'downloading');
  updates.automatic(false);
  assert.equal((await automatic).status, 'available');
  assert.deepEqual(saved, [true, false]);
  assert.equal((await updates.download()).status, 'ready');
  assert.equal((await updates.check()).status, 'ready');
  assert.equal(checks.mock.callCount(), 1);
  await updates.finish();
  assert.deepEqual(installed, [version]);
});

test('re-enabling automatic downloads waits for cancellation and stages the offer once', async t => {
  const folder = await mkdtemp(join(tmpdir(), 'viewer-resume-'));
  t.after(() => rm(folder, { recursive: true, force: true }));
  const events = [];
  const cleanup = Promise.withResolvers();
  const updates = createUpdates({
    report: (stage, error) => updateFailure(folder, version, stage, error),
    preference: join(folder, 'preference'), failure: join(folder, 'failure'),
    feed: async () => ({ version }), write: t.mock.fn(), notify: t.mock.fn(),
    stage: async (offer, signal) => {
      events.push(offer.version);
      if (events.length === 1) {
        await cleanup.promise;
        events.push('cancelled');
        signal.throwIfAborted();
      }
      return { install() { events.push('installed'); } };
    },
  });
  await updates.check();
  const first = updates.automatic(true);
  updates.automatic(false);
  const second = updates.automatic(true);
  assert.deepEqual(events, [version]);
  cleanup.resolve();
  await Promise.all([first, second]);
  assert.deepEqual(events, [version, 'cancelled', version]);
  await updates.finish();
  assert.deepEqual(events, [version, 'cancelled', version, 'installed']);
});

test('check, download and Windows install errors survive a restart and a successful retry', async t => {
  const folder = await mkdtemp(join(tmpdir(), 'viewer-update-log-'));
  t.after(() => rm(folder, { recursive: true, force: true }));
  const failure = join(folder, 'update-failed.txt');
  const read = () => readFile(join(folder, 'last-update-error.log'), 'utf8');
  const options = {
    preference: join(folder, 'preference'), failure, notify: t.mock.fn(),
    report: (stage, error) => updateFailure(folder, version, stage, error),
    feed: async () => ({ version }),
    stage: async (_, signal, progress) => {
      progress(61);
      throw Error('disk full');
    },
  };
  const offline = createUpdates({ ...options, feed: async () => { throw Error('offline'); } });
  assert.equal((await offline.check()).status, 'failed');
  assert.match(await read(), /checking.*\nError: offline/);
  const updates = createUpdates(options);
  assert.equal((await updates.check()).status, 'available');
  assert.equal((await updates.download()).status, 'failed');
  assert.match(await read(), /downloading 0.91.build261217 61%\nError: disk full/);
  await writeFile(failure, 'Windows update failed (5)');
  const reopened = createUpdates(options);
  assert.equal((await reopened.check()).status, 'failed');
  assert.equal((await reopened.check()).status, 'available');
  assert.match(await read(), /install\nWindows update failed \(5\)/);
});
