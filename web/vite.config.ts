import { defineConfig } from 'vite';
import { createReadStream, existsSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
const root = fileURLToPath(new URL('.', import.meta.url));
export default defineConfig({
  root,
  publicDir: join(root, 'static'),
  build: { outDir: join(root, '../dist'), emptyOutDir: true, target: 'es2022', chunkSizeWarningLimit: 1200 },
  // the API goes wherever the server was told to listen, so a second copy on another port
  // (a worktree, a second branch) is reachable without editing this file
  server: { port: 5173, host: true, proxy: { '/api': `http://localhost:${process.env.PORT ?? 8787}` } },
  plugins: [{
    name: 'city-gz',
    configureServer(s) {
      s.middlewares.use('/city', (req, res, next) => {
        const p = join(root, 'public/city', (req.url ?? '').split('?')[0]);
        const z = p + '.gz';
        if (existsSync(z)) { res.setHeader('content-encoding', 'gzip'); res.setHeader('content-type', 'application/octet-stream'); createReadStream(z).pipe(res); }
        else if (existsSync(p) && p.includes('.')) { res.setHeader('content-type', p.endsWith('.json') ? 'application/json' : 'application/octet-stream'); createReadStream(p).pipe(res); }
        else { res.statusCode = 404; res.end(); }
      });
    },
  }],
});
