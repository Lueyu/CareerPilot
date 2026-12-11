import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { runWave5WorkspaceSuite } from "../src/interview/__tests__/Wave5WorkspaceOverhaul.test.tsx";

runWave5WorkspaceSuite({ test, assert });

test("Wave 5 CSS & AuthStage enforce Xuan-Paper/Pine-Soot tokens, 100% opaque modals/VoiceCallPod, 1220px AuthStage normal flex flow, and 390px mobile zero-code-editor invariants", async () => {
  const tokensV4 = await readFile(new URL("../src/interview/styles/tokens-v4.css", import.meta.url), "utf8");
  const voiceCss = await readFile(new URL("../src/interview/voice/voice.css", import.meta.url), "utf8");
  const editorialV5Css = await readFile(new URL("../src/interview/styles/editorial-v5.css", import.meta.url), "utf8");
  const authCss = await readFile(new URL("../src/interview/auth/auth.css", import.meta.url), "utf8");
  const mobileCss = await readFile(new URL("../src/interview/mobile/mobile-native.css", import.meta.url), "utf8");

  // Warm Xuan-Paper Day & Pine-Soot Chalk Night tokens
  assert.match(tokensV4, /--cp-bg-canvas:\s*#f6f3ec/i);
  assert.match(tokensV4, /--cp-bg-surface:\s*#faf8f3/i);
  assert.match(tokensV4, /--text-accent:\s*#2a5568/i);
  assert.match(tokensV4, /--text-seal:\s*#a8382b/i);
  assert.match(tokensV4, /--cp-bg-canvas:\s*#141311/i);
  assert.match(tokensV4, /--cp-accent-text:\s*#7ab0c7/i);

  // 100% opaque full-viewport VoiceCallPod & drawers/cards
  assert.match(voiceCss, /\.cp-voice-pod\s*\{[\s\S]*?position:\s*fixed;[\s\S]*?inset:\s*0;[\s\S]*?z-index:\s*1200;[\s\S]*?background-color:\s*var\(--bg-paper\);/);
  assert.match(editorialV5Css, /\.ib-v5-opaque-modal,[\s\S]*?background-color:\s*var\(--bg-surface,\s*#fffefa\)\s*!important;/);

  // AuthStage 1220x900 fix: normal flex flow with flex: 0 0 auto; height: auto on .cp-auth-brand-row
  assert.match(authCss, /\.cp-auth-brand-row\s*\{[\s\S]*?flex:\s*0\s+0\s+auto;[\s\S]*?height:\s*auto;/);

  // Mobile <=768px strict 0-code-editor & 5-column bottom nav
  assert.match(mobileCss, /\.interview-app\s+\.cp-mini-ide\s*\{[\s\S]*?display:\s*none\s*!important;/);
});
