import { defineConfig } from 'vite';
import { contenido } from './tools/vite/contenido.ts';

export default defineConfig({
  // Rutas relativas: la carpeta dist/ funciona en cualquier subdirectorio del servidor.
  base: './',
  plugins: [contenido()],
  build: { target: 'es2022', assetsInlineLimit: 2048, chunkSizeWarningLimit: 900 },
  worker: { format: 'es' },
});
