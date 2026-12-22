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
// The packaged runtime is replaceable. Every installation for this user shares one library.
import { app, BrowserWindow, clipboard, dialog, Menu, net, protocol, screen, session, shell as systemShell } from 'electron';
import about from './about.json' with { type: 'json' };
import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { mkdirSync, readdirSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { join, resolve } from 'node:path';
import { serveSettings, viewerPreferences } from './settings.mjs';
import { runtimePaths } from './install.mjs';
import { startViewer, ViewerExit } from './viewer.mjs';
import { desktopLog } from './diagnostics.mjs';

if (process.platform === 'win32') app.setAppUserModelId('moe.miai.riichi.viewer');
const mac = process.platform === 'darwin';
const paths = runtimePaths(process.platform, process.resourcesPath,
  process.platform === 'win32' ? process.env.LOCALAPPDATA : app.getPath('appData'));
const python = app.isPackaged ? paths.python : app.commandLine.getSwitchValue('python');
const directory = app.isPackaged ? paths.data : app.commandLine.getSwitchValue('data');
const port = app.isPackaged ? '0' : app.commandLine.getSwitchValue('port');
if (!python || !directory || !port) {
  console.error('Usage: electron miai/riichi/local/main.mjs --python=PATH --data=DIR --port=PORT');
  app.exit(1);
}
const data = resolve(directory);
const models = app.isPackaged ? paths.models : resolve(data, 'models');
const profile = resolve(data, 'profile');
mkdirSync(profile, { recursive: true });
app.setPath('userData', profile);
app.setPath('sessionData', profile);
const logs = resolve(data, 'logs', 'desktop');
const origin = new URL('http://127.0.0.1:17867/');

// The service and the normal page may both be unavailable. This window
// reads plain text through its own sandboxed preload, without loopback HTTP.
async function showFailure(error, text) {
  await app.whenReady();
  let cookie = '';
  try {
    const choices = await session.defaultSession.cookies.get({ url: origin.href });
    cookie = choices.filter(c => c.name === 'miai_lang' || c.name === 'miai_theme')
      .map(c => `${c.name}=${encodeURIComponent(c.value)}`).join('; ');
  } catch (readError) {
    text += '\n' + String(readError);
  }
  const window = new BrowserWindow({
    title: app.getName(), show: false, autoHideMenuBar: true,
    webPreferences: {
      sandbox: true, contextIsolation: true, nodeIntegration: false,
      preload: fileURLToPath(new URL('./dist/failure.cjs', import.meta.url)),
    },
  });
  const closed = once(window, 'closed');
  const contents = window.webContents;
  contents.ipc.handle('failure:copy', () => clipboard.writeText(text));
  contents.ipc.on('failure:close', () => window.close());
  const phase = error instanceof ViewerExit ? error.phase : 'startup';
  const code = error instanceof ViewerExit ? error.code : '';
  contents.on('did-finish-load', () => {
    contents.send('failure:show', { cookie, preferred: app.getPreferredSystemLanguages(), phase, code, text });
  });
  await Promise.race([
    window.loadFile(fileURLToPath(new URL('./failure.html', import.meta.url))),
    once(contents, 'preload-error').then(([, , error]) => { throw error; }),
  ]);
  window.show();
  await closed;
}

async function fail(error, log) {
  const text = log.crash(error);
  if (app.isPackaged) {
    try {
      await showFailure(error, text);
    } catch (displayError) {
      dialog.showErrorBox(app.getName(), text + '\n' + String(displayError));
    }
  }
  app.exit(1);
}

async function start(log) {
  app.setAppLogsPath(logs);
  const server = startViewer(resolve(python), data, models, port, log);
  app.on('before-quit', event => {
    event.preventDefault();
    server.stop();
  });
  app.on('window-all-closed', server.stop);
  process.on('SIGINT', server.stop);
  process.on('SIGTERM', server.stop);

  // Chromium reads host-rules before app.ready. Keep the installed profile's
  // origin for storage and navigation, mapping only its HTTP and WebSocket connections.
  let address = await server.bound;
  if (app.isPackaged && address) {
    app.commandLine.appendSwitch('host-rules', `MAP ${origin.host} ${new URL(address).host}`);
    address = origin.href;
  }
  app.whenReady().then(() => launch(server, address)).catch(error => fail(error, log));
}

// Keep the installed HTTP origin for cookies and storage. Only files in the
// built frontend can be served locally. No request supplies a filesystem path.
function serveFrontend(address, ready, shutdown) {
  const deliveryHeader = 'x-miai-local-delivery';
  async function confirm(delivery) {
    const response = await net.fetch(new URL('/desktop/received', address).href, {
      bypassCustomProtocolHandlers: true, method: 'POST', headers: { [deliveryHeader]: delivery }, signal: shutdown,
    });
    if (!response.ok) throw new Error(`Desktop read confirmation failed (${response.status})`);
  }
  // Chromium aborts the renderer request without signalling the protocol handler.
  // Tie its loopback fetch to the owning window and the lifetime of this read.
  const reads = new Map();
  app.on('web-contents-created', (_event, contents) => {
    let active;
    function close() {
      if (!active) return;
      reads.get(active).controller.abort();
      reads.delete(active);
      active = undefined;
    }
    contents.ipc.handle('viewer:open-read', () => {
      close();
      active = randomUUID();
      reads.set(active, { controller: new AbortController(), delivery: null });
      return active;
    });
    contents.ipc.on('viewer:close-read', (_event, id, received) => {
      if (!active || id !== active) return;
      const { delivery } = reads.get(active);
      close();
      // A lost confirmation leaves the receipt available on the next read.
      if (received && delivery) void confirm(delivery).catch(error => console.error('Could not confirm local read', error));
    });
    contents.on('did-start-navigation', details => {
      if (details.isMainFrame && !details.isSameDocument) close();
    });
    contents.on('render-process-gone', close);
    contents.once('destroyed', close);
  });
  const origin = new URL(address).origin;
  const root = new URL('../frontend/dist/', import.meta.url);
  const assets = new Map();
  for (const file of readdirSync(root, { recursive: true, withFileTypes: true })) {
    if (!file.isFile()) continue;
    const url = pathToFileURL(join(file.parentPath, file.name));
    assets.set(url.href.slice(root.href.length), url.href);
  }
  const entry = assets.get('index.html');
  if (!entry) throw new Error('Missing desktop frontend');
  protocol.handle('http', async request => {
    const url = new URL(request.url);
    if (url.origin !== origin) return Response.error();
    if (request.method === 'GET' && !url.pathname.startsWith('/api/')) {
      const asset = assets.get(url.pathname.slice(1));
      if (asset) return net.fetch(asset);
      if (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/media/')) {
        return new Response(null, { status: 404 });
      }
      return net.fetch(entry);
    }
    if (!await ready || request.signal.aborted) return Response.error();
    const id = request.headers.get('x-miai-local-read');
    const read = reads.get(id);
    let signal = request.signal;
    if (id !== null) {
      if (!read) return Response.error();
      request.headers.delete('x-miai-local-read');
      signal = AbortSignal.any([signal, read.controller.signal, shutdown]);
    }
    const answer = await net.fetch(request, { bypassCustomProtocolHandlers: true, signal });
    if (read) read.delivery = answer.headers.get(deliveryHeader);
    return answer;
  });
}

function prepareDesktop(address, ready, shutdown) {
  const local = url => new URL(url).origin === new URL(address).origin;
  Menu.setApplicationMenu(mac ? Menu.buildFromTemplate([
    { role: 'appMenu' }, { role: 'editMenu' }, { role: 'windowMenu' },
  ]) : null);
  serveFrontend(address, ready, shutdown);
  const updates = serveSettings(data, models, python, paths.program, ready);
  const { width, height } = screen.getPrimaryDisplay().workAreaSize;
  const unit = Math.floor(Math.min(80, width / 16, height / 9));
  const shell = {
    title: app.getName(),
    width: 16 * unit, height: 9 * unit, useContentSize: true,
    icon: fileURLToPath(new URL('../frontend/dist/media/riichi/icon-512.png', import.meta.url)),
    ...(mac ? { titleBarStyle: 'hidden', titleBarOverlay: { height: 24 } } : { frame: false }),
    webPreferences: viewerPreferences(),
  };
  // The editor and review open each other in separate sandboxed windows.
  app.on('web-contents-created', (_event, contents) => {
    contents.on('will-navigate', event => {
      if (!local(event.url)) event.preventDefault();
    });
    contents.setWindowOpenHandler(({ url }) => {
      if (local(url)) return { action: 'allow', overrideBrowserWindowOptions: shell };
      if (url === about.project || url === about.author) {
        void systemShell.openExternal(url).catch(error => console.error('Could not open GitHub', error));
      }
      return { action: 'deny' };
    });
  });
  app.on('browser-window-created', (_event, win) => {
    win.on('page-title-updated', event => event.preventDefault());
    win.setAspectRatio(16 / 9);
    win.webContents.ipc.on('viewer:move', (_sender, bounds) => {
      if (!win.isMaximized() && !win.isFullScreen()) win.setContentBounds(bounds);
    });
    const { ipc } = win.webContents;
    if (mac) {
      ipc.on('viewer:buttons', (_sender, visible) => win.setWindowButtonVisibility(visible));
    } else {
      ipc.on('viewer:minimize', () => win.minimize());
      ipc.on('viewer:toggle-maximize', () => win.isMaximized() ? win.unmaximize() : win.maximize());
      const notify = () => win.webContents.send('viewer:maximized', win.isMaximized());
      ipc.on('viewer:caption-state', notify);
      win.on('maximize', notify);
      win.on('unmaximize', notify);
    }
  });
  const window = new BrowserWindow({ ...shell, show: false });
  return { window, updates };
}

async function showHome(window, address, server) {
  const mounted = once(window.webContents.ipc, 'viewer:content').then(([, ok]) => {
    if (!ok) throw new Error('Could not load the desktop frontend');
  });
  const painted = once(window, 'ready-to-show');
  await Promise.race([Promise.all([painted, mounted, window.loadURL(address)]), server.finished]);
  if (server.stopping) return;
  window.show();
  app.on('second-instance', () => {
    const target = BrowserWindow.getFocusedWindow() ?? BrowserWindow.getAllWindows()[0];
    if (target && !server.stopping) {
      if (target.isMinimized()) target.restore();
      target.show();
      target.focus();
    }
  });
}

async function launch(server, address) {
  try {
    const ready = server.ready();
    const { window, updates } = prepareDesktop(address, ready, server.shutdown);
    await Promise.all([showHome(window, address, server), ready]);
    if (!server.stopping) void updates.start();
    await server.finished;
    try {
      await updates.finish();
    } catch (error) {
      console.error('Could not apply desktop update', error);
    }
  } catch (error) {
    const quitting = server.stopping;
    // Pending data requests share this failure. Show the startup error alone.
    for (const win of BrowserWindow.getAllWindows()) win.hide();
    await server.stop();
    if (!quitting) throw error;
  }
  app.exit(0);
}

// Electron scopes the lock to the profile configured above. The Python
// directory lock also protects against a second, command-line owner.
if (app.requestSingleInstanceLock()) {
  const log = desktopLog(logs, app.getVersion());
  // Release top-level evaluation before waiting for Electron's ready event,
  // even when spawning Python failed before it could announce the port.
  await start(log).catch(error => { void fail(error, log); });
} else {
  app.quit();
}
