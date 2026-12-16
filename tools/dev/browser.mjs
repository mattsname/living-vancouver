/** Headed Chromium with the real GPU. On WSL it routes GL through d3d12; LB_LIBS adds a folder of shared libraries if needed. */
import { chromium } from 'playwright';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
const wsl = existsSync('/dev/dxg'), libs = process.env.LB_LIBS ?? fileURLToPath(new URL('../../.geo/chromelibs/usr/lib/x86_64-linux-gnu', import.meta.url));
// ANGLE over desktop GL is what works on Linux and WSL; on macOS that backend reports itself as
// a software renderer and the engine refuses to start, so leave the default (Metal) alone there.
const angle = process.platform === 'darwin' ? [] : ['--use-angle=gl'];
const opts = (w, h, extra) => ({ headless: false, args: [...angle, '--ignore-gpu-blocklist', '--no-sandbox', `--window-size=${w},${h}`, ...extra], env: { ...process.env, ...(wsl ? { GALLIUM_DRIVER: 'd3d12', MESA_D3D12_DEFAULT_ADAPTER_NAME: 'NVIDIA', MESA_LOADER_DRIVER_OVERRIDE: 'd3d12' } : {}), LD_LIBRARY_PATH: [existsSync(libs) ? libs : '', wsl ? '/usr/lib/wsl/lib' : '', process.env.LD_LIBRARY_PATH ?? ''].filter(Boolean).join(':') } });
/** Playwright ships no chromium build for macOS 13, so fall back to the Chrome that is installed. */
export const launch = async (w = 1600, h = 900, extra = []) => {
  const want = process.env.LB_CHANNEL;
  for (const channel of want ? [want] : ['chromium', 'chrome', 'msedge']) {
    try { return await chromium.launch({ channel, ...opts(w, h, extra) }); }
    catch (e) { if (channel === (want ?? 'msedge')) throw e; console.warn(`${channel} unavailable (${String(e.message).split('\n')[0]}); trying the next browser`); }
  }
  throw new Error('no usable browser');
};
