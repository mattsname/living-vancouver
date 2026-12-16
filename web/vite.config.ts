import { defineConfig } from 'vite';
import { createReadStream, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const root = fileURLToPath(new URL('.', import.meta.url));
// Which baked city to serve. Defaults to the one the bake writes, so nothing changes unless
// somebody asks: CITY_DIR points a dev server at a different bake, which is how two of them
// serve the same code over two different cities at once -- one plain, one BAKE_TIERS=1 -- and
// the difference can be looked at rather than argued about. Relative paths resolve against the
// repository root, not web/.
const city = process.env.CITY_DIR
  ? resolve(root, '..', process.env.CITY_DIR)
  : join(root, 'public/city');
export default defineConfig({
  root,
  publicDir: join(root, 'static'),
  build: { outDir: join(root, '../dist'), emptyOutDir: true, target: 'es2022', chunkSizeWarningLimit: 1200 },
  server: { port: 5173, host: true, proxy: { '/api': 'http://localhost:8787' } },
  plugins: [{
    name: 'city-gz',
    configureServer(s) {
      s.httpServer?.once('listening', () => console.log('  ➜  City:     ' + city));
      s.middlewares.use('/city', (req, res, next) => {
        const p = join(city, (req.url ?? '').split('?')[0]);
        const z = p + '.gz';
        if (existsSync(z)) { res.setHeader('content-encoding', 'gzip'); res.setHeader('content-type', 'application/octet-stream'); createReadStream(z).pipe(res); }
        else if (existsSync(p) && p.includes('.')) { res.setHeader('content-type', p.endsWith('.json') ? 'application/json' : 'application/octet-stream'); createReadStream(p).pipe(res); }
        else { res.statusCode = 404; res.end(); }
      });
    },
  }],
});
