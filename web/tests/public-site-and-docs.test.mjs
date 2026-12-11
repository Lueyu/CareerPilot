import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { runPublicSiteAndDocsSuite } from '../src/public/__tests__/PublicSiteAndDocs.test.tsx';

runPublicSiteAndDocsSuite({ test, assert });

test('public.css and EditorialArtwork.tsx enforce Xuan-Paper/Pine-Soot tokens, 100% opaque navbar/modal, atomic -4deg lens transform, and 390px zero-overflow rules', async () => {
  const publicCss = await readFile(new URL('../src/public/public.css', import.meta.url), 'utf8');
  const artworkTsx = await readFile(new URL('../src/public/EditorialArtwork.tsx', import.meta.url), 'utf8');

  // Day & Night exact palette tokens
  assert.match(publicCss, /--bg-paper:\s*#F6F3EC/i);
  assert.match(publicCss, /--text-seal:\s*#A8382B/i);
  assert.match(publicCss, /--bg-paper:\s*#141311/i);
  assert.match(publicCss, /--text-accent:\s*#7AB0C7/i);

  // 100% opaque sticky navbar and Cmd+K modal (zero translucent surface bleed)
  assert.match(publicCss, /\.ib-ed-navbar\s*\{[\s\S]*?background-color:\s*var\(--bg-paper\);/);
  assert.match(publicCss, /\.ib-cmdk-modal\s*\{[\s\S]*?background-color:\s*var\(--bg-surface\);/);

  // 390px zero-overflow rules
  assert.match(publicCss, /\.ib-docs-table\s*\{[\s\S]*?display:\s*block;[\s\S]*?overflow-x:\s*auto;/);
  assert.match(publicCss, /scrollbar-width:\s*none;/);

  // SVG pathLength={1}, non-scaling-stroke, and single atomic -4deg calibration lens transform
  assert.match(artworkTsx, /pathLength=\{1\}/);
  assert.match(artworkTsx, /vectorEffect="non-scaling-stroke"/);
  assert.match(artworkTsx, /preserveAspectRatio="none"/);
  assert.match(artworkTsx, /translate\(\$\{lensPos\.x\.toFixed\(1\)\} \$\{lensPos\.y\.toFixed\(1\)\}\) rotate\(-4 116 96\)/);
});
