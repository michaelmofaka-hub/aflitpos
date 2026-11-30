import { copyFile, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const projectDirectory = path.dirname(fileURLToPath(import.meta.url));
const outputDirectory = path.join(projectDirectory, 'www');
const webFiles = [
  'index.html',
  'style.css',
  'index.css',
  'app.css',
  'app.js',
  'data-api.js',
  'offline-store.js',
  'pos-data.js',
  'socket.io.min.js',
  'validate.js',
  'script.js',
];

await mkdir(outputDirectory, { recursive: true });

for (const file of webFiles) {
  await copyFile(
    path.join(projectDirectory, file),
    path.join(outputDirectory, file),
  );
}
