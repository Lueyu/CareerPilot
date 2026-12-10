import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { MemoryRouter } from "react-router-dom";
import { IngestProgressCard } from "../src/interview/chat/IngestProgressCard.tsx";
import { PolicyDecisionCard } from "../src/interview/chat/PolicyDecisionCard.tsx";

function collectText(node) {
  if (!node) return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(collectText).join(" ");
  if (node.children) return node.children.map(collectText).join(" ");
  return "";
}

test("IngestProgressCard renders awaiting_user_auth code & safe link, Top-3 repo picker, queued_offline, and login_wall", async (t) => {
  const prevNav = globalThis.navigator;
  const copied = [];
  Object.defineProperty(globalThis, "navigator", {
    configurable: true,
    value: {
      clipboard: {
        writeText: async (text) => {
          copied.push(text);
        },
      },
    },
  });
  t.after(() => {
    if (prevNav === undefined) delete globalThis.navigator;
    else Object.defineProperty(globalThis, "navigator", { configurable: true, value: prevNav });
  });

  // 1. awaiting_user_auth via PolicyDecisionCard dispatch + string DeviceTask ID polling via IngestProgressCard
  let authTree;
  await act(async () => {
    authTree = create(
      h(
        MemoryRouter,
        null,
        h(PolicyDecisionCard, {
          card: {
            card_kind: "ingest_progress",
            stage: "awaiting_user_auth",
            title: "GitHub 设备码授权",
            url: "https://github.com/Lueyu/private-repo",
            task_id: "dt_test_poll_99",
            user_code: "WDJB-MJHT",
            verification_uri: "https://github.com/login/device",
          },
        }),
      ),
    );
  });
  const authText = collectText(authTree.toJSON());
  assert.match(authText, /WDJB-MJHT/);
  assert.match(authText, /打开授权页/);
  assert.match(authText, /刷新进度/);

  const polledIds = [];
  let directAuthTree;
  await act(async () => {
    directAuthTree = create(
      h(
        MemoryRouter,
        null,
        h(IngestProgressCard, {
          card: {
            card_kind: "ingest_progress",
            stage: "awaiting_user_auth",
            title: "GitHub 设备码授权",
            url: "https://github.com/Lueyu/private-repo",
            task_id: "dt_test_poll_99",
            user_code: "WDJB-MJHT",
            verification_uri: "https://github.com/login/device",
          },
          onPollTask: async (tid) => {
            polledIds.push(tid);
          },
        }),
      ),
    );
  });
  const pollBtn = directAuthTree.root.find((n) => n.type === "button" && collectText(n).includes("刷新"));
  await act(async () => {
    await pollBtn.props.onClick();
  });
  assert.deepEqual(polledIds, ["dt_test_poll_99"]);
  const authLink = authTree.root.find((n) => n.type === "a" && collectText(n).includes("打开授权页"));
  assert.equal(authLink.props.href, "https://github.com/login/device");
  assert.equal(authLink.props.target, "_blank");
  assert.equal(authLink.props.rel, "noopener noreferrer");

  const copyBtn = authTree.root.find((n) => n.type === "button" && collectText(n).includes("复制"));
  await act(async () => {
    await copyBtn.props.onClick();
  });
  assert.equal(copied[0], "WDJB-MJHT");

  // 2. code_profile Top-3 repo picker triggers onSelectRepos
  const pickedCalls = [];
  let pickerTree;
  await act(async () => {
    pickerTree = create(
      h(
        MemoryRouter,
        null,
        h(IngestProgressCard, {
          card: {
            card_kind: "ingest_progress",
            stage: "shallow_ready",
            link_type: "code_profile",
            title: "选择要导入的仓库（Top 3）",
            repo_choices: [
              { full_name: "Lueyu/repo-1", html_url: "https://github.com/Lueyu/repo-1", language: "Python", stars: 42 },
              { full_name: "Lueyu/repo-2", html_url: "https://github.com/Lueyu/repo-2", language: "TypeScript", stars: 25 },
              { full_name: "Lueyu/repo-3", html_url: "https://github.com/Lueyu/repo-3", language: "Go", stars: 10 },
            ],
          },
          onSelectRepos: async (urls) => {
            pickedCalls.push(urls);
          },
        }),
      ),
    );
  });
  const importOneBtn = pickerTree.root.find((n) => n.type === "button" && collectText(n).includes("Lueyu/repo-1"));
  await act(async () => {
    await importOneBtn.props.onClick();
  });
  assert.deepEqual(pickedCalls[0], ["https://github.com/Lueyu/repo-1"]);

  const importAllBtn = pickerTree.root.find((n) => n.type === "button" && collectText(n).includes("Top 3"));
  await act(async () => {
    await importAllBtn.props.onClick();
  });
  assert.deepEqual(pickedCalls[1], [
    "https://github.com/Lueyu/repo-1",
    "https://github.com/Lueyu/repo-2",
    "https://github.com/Lueyu/repo-3",
  ]);

  // 3. queued_offline renders device queue status and /settings/devices link
  let offlineTree;
  await act(async () => {
    offlineTree = create(
      h(
        MemoryRouter,
        null,
        h(IngestProgressCard, {
          card: {
            card_kind: "ingest_progress",
            stage: "queued_offline",
            title: "设备离线排队中",
            url: "https://github.com/Lueyu/CareerPilot",
            queued_offline: true,
            ui_navigate: "/settings/devices",
          },
        }),
      ),
    );
  });
  assert.match(collectText(offlineTree.toJSON()), /离线|排队/);

  // 4. login_wall renders friendly extension & screenshot guidance without password input
  let lwTree;
  await act(async () => {
    lwTree = create(
      h(
        MemoryRouter,
        null,
        h(IngestProgressCard, {
          card: {
            card_kind: "ingest_progress",
            stage: "login_wall",
            title: "需要本人浏览器抓取或截图导入",
            platform_label: "Boss直聘",
            guidance_zh: "请使用浏览器插件在已登录页面一键抓取，或上传手机截图提取经历。",
          },
        }),
      ),
    );
  });
  const lwText = collectText(lwTree.toJSON());
  assert.match(lwText, /浏览器插件/);
  assert.match(lwText, /截图/);
  assert.equal(lwTree.root.findAll((n) => n.type === "input" && n.props.type === "password").length, 0);
});
