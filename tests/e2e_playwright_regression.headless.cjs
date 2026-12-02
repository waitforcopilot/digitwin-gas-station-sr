'use strict';

const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const BASE_URL = (process.env.BASE_URL || 'http://127.0.0.1:8080').replace(/\/+$/, '');
const ARTIFACTS_DIR = path.join(__dirname, 'artifacts');
const LOCAL_VIDEO_FILE = path.resolve(__dirname, '../web/videos/3777657-hd_1280_720_60fps.mp4');
const DEFAULT_ENV_SUMMARY =
  'v3.14 已移除 HSV 盲猜黑箱子与照片贴地。请先点击「① 连接抓首帧」，再点击「② 4 点地面快标 H」完成米制透视标定。';

function isIgnoredConsoleError(text) {
  const msg = String(text || '');
  return (
    msg.includes('favicon.ico') ||
    msg.includes('fonts.googleapis.com') ||
    msg.includes('fonts.gstatic.com')
  );
}

async function getCanvasSize(page, selector) {
  return page.locator(selector).first().evaluate((el) => {
    const rect = el.getBoundingClientRect();
    return {
      width: el.width || Math.round(rect.width),
      height: el.height || Math.round(rect.height),
      rectWidth: rect.width,
      rectHeight: rect.height,
    };
  });
}

function parseIntSafe(val) {
  const n = Number.parseInt(String(val || '').trim(), 10);
  return Number.isFinite(n) ? n : 0;
}

async function safeScreenshot(page, filename, summary) {
  const shotPath = path.join(ARTIFACTS_DIR, filename);
  try {
    await page.screenshot({ path: shotPath, fullPage: false });
    if (!summary.screenshots.includes(shotPath)) {
      summary.screenshots.push(shotPath);
    }
  } catch (err) {
    summary.screenshotErrors = summary.screenshotErrors || [];
    summary.screenshotErrors.push(`${filename}: ${err.message || err}`);
  }
  return shotPath;
}

async function runCase1Index(page, summary) {
  const caseResult = { name: 'index.html', passed: false, details: {} };
  let shotTaken = false;
  try {
    await page.goto(`${BASE_URL}/index.html`, { waitUntil: 'domcontentloaded', timeout: 30000 });

    await page.waitForSelector('#scene-list .scene-card', { timeout: 20000 });
    const sceneCount = await page.locator('#scene-list .scene-card').count();
    assert(sceneCount >= 1, `Expected at least 1 scene card, got ${sceneCount}`);
    caseResult.details.sceneCount = sceneCount;

    await page.waitForSelector('#canvas-wrap canvas', { timeout: 15000 });
    const canvasSize = await getCanvasSize(page, '#canvas-wrap canvas');
    assert(
      canvasSize.width > 0 && canvasSize.height > 0,
      `Expected #canvas-wrap canvas dimensions > 0, got ${JSON.stringify(canvasSize)}`
    );
    caseResult.details.canvasSize = canvasSize;

    for (const btnId of ['btn-cam-sr', 'btn-cam-top', 'btn-cam-ipc']) {
      await page.click(`#${btnId}`);
      const hasActive = await page.locator(`#${btnId}`).evaluate((el) => el.classList.contains('active'));
      assert(hasActive, `Expected #${btnId} to have .active class after click`);
    }

    await page.click('#btn-open-upload');
    await page.waitForSelector('#upload-modal', { state: 'visible', timeout: 5000 });
    const modalText = await page.locator('#upload-modal').innerText();
    assert(
      modalText.includes('YOLO11 + ByteTrack'),
      `Expected #upload-modal to contain "YOLO11 + ByteTrack", got: ${modalText.slice(0, 200)}`
    );
    assert(
      !modalText.includes('Gemini'),
      `Expected #upload-modal NOT to contain outdated "Gemini" copy`
    );
    await page.click('#btn-close-upload');

    await safeScreenshot(page, 'e2e_index.png', summary);
    shotTaken = true;
    caseResult.passed = true;
  } catch (err) {
    caseResult.error = err ? String(err.stack || err.message || err) : String(err);
  } finally {
    if (!shotTaken) {
      await safeScreenshot(page, 'e2e_index.png', summary);
    }
  }
  return caseResult;
}

async function runCase2Preview(page, summary) {
  const caseResult = { name: 'v3.12-preview.html', passed: false, details: {} };
  let shotTaken = false;
  try {
    await page.goto(`${BASE_URL}/v3.12-preview.html`, { waitUntil: 'domcontentloaded', timeout: 30000 });

    await page.waitForSelector('#canvas-wrap canvas', { timeout: 15000 });
    const canvasSize = await getCanvasSize(page, '#canvas-wrap canvas');
    assert(
      canvasSize.width > 0 && canvasSize.height > 0,
      `Expected #canvas-wrap canvas dimensions > 0 on v3.12-preview.html, got ${JSON.stringify(canvasSize)}`
    );
    caseResult.details.canvasSize = canvasSize;

    await page.waitForFunction(
      () => {
        const badge = document.getElementById('ai-status-badge');
        return badge && badge.textContent.trim() === '运行中';
      },
      null,
      { timeout: 90000 }
    );
    caseResult.details.cocoSsdReady = true;

    const localVideoUrl = `${BASE_URL}/videos/3777657-cloud-e2e.webm`;
    await page.evaluate((url) => {
      const v = document.getElementById('ref-video');
      if (!v) throw new Error('ref-video missing');
      v.src = url;
      v.load();
    }, localVideoUrl);

    await page.waitForFunction(
      () => {
        const v = document.getElementById('ref-video');
        return v && v.readyState >= 2;
      },
      null,
      { timeout: 45000 }
    );

    const isPaused = await page.evaluate(() => {
      const v = document.getElementById('ref-video');
      return v ? v.paused : true;
    });
    if (isPaused) {
      await page.click('#btn-play');
    }

    let sampledMaxVeh = 0;
    let sampledMaxPed = 0;
    let lastVeh = 0;
    let lastPed = 0;
    const sampleCount = 10;
    for (let i = 0; i < sampleCount; i += 1) {
      await page.waitForTimeout(500);
      const counts = await page.evaluate(() => ({
        veh: document.getElementById('stat-vehicles')?.textContent || '0',
        ped: document.getElementById('stat-peds')?.textContent || '0',
      }));
      lastVeh = parseIntSafe(counts.veh);
      lastPed = parseIntSafe(counts.ped);
      if (lastVeh > sampledMaxVeh) sampledMaxVeh = lastVeh;
      if (lastPed > sampledMaxPed) sampledMaxPed = lastPed;
    }

    assert(
      sampledMaxVeh > 0 || sampledMaxPed > 0,
      `Expected COCO-SSD on v3.12-preview.html to detect vehicle or pedestrian (> 0), got sampledMaxVeh=${sampledMaxVeh}, sampledMaxPed=${sampledMaxPed}`
    );

    await safeScreenshot(page, 'e2e_v312_preview.png', summary);
    shotTaken = true;

    const shotCounts = await page.evaluate(() => ({
      veh: document.getElementById('stat-vehicles')?.textContent || '0',
      ped: document.getElementById('stat-peds')?.textContent || '0',
    }));
    const screenshotVeh = parseIntSafe(shotCounts.veh);
    const screenshotPed = parseIntSafe(shotCounts.ped);

    caseResult.details.previewDetection = {
      sampleCount,
      sampledMaxVeh,
      sampledMaxPed,
      lastVeh,
      lastPed,
      screenshotVeh,
      screenshotPed,
    };

    caseResult.passed = true;
  } catch (err) {
    caseResult.error = err ? String(err.stack || err.message || err) : String(err);
  } finally {
    if (!shotTaken) {
      await safeScreenshot(page, 'e2e_v312_preview.png', summary);
    }
  }
  return caseResult;
}

async function runCase3LiveM3u8(page, summary) {
  const caseResult = { name: 'live-m3u8.html', passed: false, details: {} };
  let liveShotTaken = false;
  try {
    await page.goto(`${BASE_URL}/live-m3u8.html`, { waitUntil: 'domcontentloaded', timeout: 30000 });

    await page.waitForSelector('#canvas-wrap canvas', { timeout: 15000 });
    const canvasSize = await getCanvasSize(page, '#canvas-wrap canvas');
    assert(
      canvasSize.width > 0 && canvasSize.height > 0,
      `Expected #canvas-wrap canvas dimensions > 0 on live-m3u8.html, got ${JSON.stringify(canvasSize)}`
    );
    caseResult.details.canvasSize = canvasSize;

    const presetCount = await page.locator('#preset-select option').count();
    assert.equal(presetCount, 4, `Expected #preset-select option count to be 4, got ${presetCount}`);
    caseResult.details.presetCount = presetCount;

    const localStreamUrl = `${BASE_URL}/videos/3777657-hd_1280_720_60fps.mp4`;
    await page.fill('#url-input', localStreamUrl);

    const connectRespPromise = page.waitForResponse(
      (resp) => resp.url().includes('/api/live/connect') && resp.request().method() === 'POST',
      { timeout: 20000 }
    );
    await page.click('#btn-connect');
    const connectResp = await connectRespPromise;
    assert.equal(connectResp.status(), 200, `Expected /api/live/connect 200, got ${connectResp.status()}`);
    const connectData = await connectResp.json();
    const sid = connectData.sessionId;
    assert(sid && typeof sid === 'string', `Expected valid sessionId from /api/live/connect, got ${sid}`);
    caseResult.details.sessionId = sid;

    await page.waitForFunction(
      () => {
        const pill = document.getElementById('stage1-pill');
        return pill && pill.textContent.trim() === '待 4 点快标';
      },
      null,
      { timeout: 20000 }
    );

    const thumbVisible = await page.locator('#frame0-thumb').isVisible();
    assert(thumbVisible, 'Expected #frame0-thumb to be visible after connect');
    assert.equal(await page.locator('#btn-calib').isDisabled(), false, 'Expected #btn-calib to be enabled');
    assert.equal(await page.locator('#btn-start').isDisabled(), false, 'Expected #btn-start to be enabled');

    await page.click('#btn-calib');
    await page.waitForSelector('#calib-backdrop.open', { state: 'visible', timeout: 5000 });

    await page.waitForFunction(
      () => {
        const c = document.getElementById('calib-canvas');
        if (!c) return false;
        const r = c.getBoundingClientRect();
        return c.width > 0 && c.height > 0 && r.width > 0 && r.height > 0;
      },
      null,
      { timeout: 10000 }
    );

    const calibBox = await page.locator('#calib-canvas').boundingBox();
    assert(
      calibBox && calibBox.width > 0 && calibBox.height > 0,
      `Expected #calib-canvas boundingBox > 0, got ${JSON.stringify(calibBox)}`
    );

    const calibPoints = [
      [0.15, 0.90],
      [0.85, 0.90],
      [0.72, 0.45],
      [0.28, 0.45],
    ];
    for (const [rx, ry] of calibPoints) {
      await page.mouse.click(calibBox.x + calibBox.width * rx, calibBox.y + calibBox.height * ry);
      await page.waitForTimeout(100);
    }

    const ptPillText = (await page.locator('#calib-pt-pill').innerText()).trim();
    assert.equal(ptPillText, '已选 4 / 4 点', `Expected #calib-pt-pill to be "已选 4 / 4 点", got "${ptPillText}"`);
    assert.equal(await page.locator('#btn-calib-apply').isDisabled(), false, 'Expected #btn-calib-apply to be enabled');

    await safeScreenshot(page, 'e2e_calib_modal.png', summary);

    await page.click('#btn-calib-apply');
    await page.waitForFunction(
      () => {
        const pill = document.getElementById('stage1-pill');
        return pill && pill.textContent.trim() === '4 点 H 已标定';
      },
      null,
      { timeout: 15000 }
    );

    const envSummary = await page.locator('#env-summary').innerText();
    assert(
      envSummary.includes('重投影残差'),
      `Expected #env-summary to contain "重投影残差", got: ${envSummary}`
    );
    caseResult.details.calibrationNote = envSummary;

    await page.click('#btn-start');
    await page.waitForFunction(
      () => {
        const pill = document.getElementById('stage2-pill');
        return pill && pill.textContent.trim() === 'YOLO11 运行中';
      },
      null,
      { timeout: 15000 }
    );

    const samples = [];
    let maxVeh = 0;
    let maxPed = 0;
    let maxInf = 0;
    let maxFps = 0;

    for (let i = 0; i < 12; i += 1) {
      await page.waitForTimeout(500);
      const snap = await page.evaluate(() => ({
        veh: document.getElementById('st-veh')?.textContent || '0',
        ped: document.getElementById('st-ped')?.textContent || '0',
        inf: document.getElementById('st-inf')?.textContent || '0',
        fps: document.getElementById('st-fps')?.textContent || '0',
      }));
      const sample = {
        tMs: (i + 1) * 500,
        veh: parseIntSafe(snap.veh),
        ped: parseIntSafe(snap.ped),
        inf: parseIntSafe(snap.inf),
        fps: parseIntSafe(snap.fps),
      };
      samples.push(sample);
      if (sample.veh > maxVeh) maxVeh = sample.veh;
      if (sample.ped > maxPed) maxPed = sample.ped;
      if (sample.inf > maxInf) maxInf = sample.inf;
      if (sample.fps > maxFps) maxFps = sample.fps;
    }

    const lastSample = samples[samples.length - 1] || { veh: 0, ped: 0, inf: 0, fps: 0 };
    summary.metrics = {
      maxVeh,
      maxPed,
      maxInf,
      maxFps,
      lastVeh: lastSample.veh,
      lastPed: lastSample.ped,
      lastInf: lastSample.inf,
      lastFps: lastSample.fps,
      samples,
    };

    assert(
      maxVeh > 0 || maxPed > 0,
      `Expected at least one detection during 6s polling, got maxVeh=${maxVeh}, maxPed=${maxPed}`
    );
    assert(maxInf > 0, `Expected maxInf > 0 during 6s polling, got maxInf=${maxInf}`);

    await page.click('#btn-pip-ann');
    await page.waitForTimeout(400);

    await safeScreenshot(page, 'e2e_live_m3u8.png', summary);
    liveShotTaken = true;

    const disconnectRespPromise = page.waitForResponse(
      (resp) => resp.url().includes(`/api/live/${sid}/disconnect`) && resp.request().method() === 'POST',
      { timeout: 10000 }
    );
    await page.click('#btn-disconnect');
    const disconnectResp = await disconnectRespPromise;
    assert.equal(disconnectResp.status(), 200, `Expected disconnect 200, got ${disconnectResp.status()}`);
    const disconnectData = await disconnectResp.json();
    assert.equal(
      disconnectData.threadExited,
      true,
      `Expected disconnect response threadExited === true, got ${JSON.stringify(disconnectData)}`
    );
    caseResult.details.disconnectResult = disconnectData;

    await page.waitForFunction(
      () => {
        const s1 = document.getElementById('stage1-pill')?.textContent.trim();
        const s2 = document.getElementById('stage2-pill')?.textContent.trim();
        return s1 === '已断开' && s2 === '已停止';
      },
      null,
      { timeout: 10000 }
    );

    assert.equal(await page.locator('#btn-calib').isDisabled(), true, 'Expected #btn-calib to be disabled after disconnect');
    assert.equal(await page.locator('#btn-start').isDisabled(), true, 'Expected #btn-start to be disabled after disconnect');

    const postDisconnectUi = await page.evaluate(() => ({
      stVeh: document.getElementById('st-veh')?.textContent.trim(),
      stPed: document.getElementById('st-ped')?.textContent.trim(),
      stInf: document.getElementById('st-inf')?.textContent.trim(),
      stage1: document.getElementById('stage1-pill')?.textContent.trim(),
      stage2: document.getElementById('stage2-pill')?.textContent.trim(),
      envSummary: document.getElementById('env-summary')?.textContent.trim() || '',
    }));
    assert.equal(postDisconnectUi.stVeh, '0', `Expected #st-veh === '0', got ${postDisconnectUi.stVeh}`);
    assert.equal(postDisconnectUi.stPed, '0', `Expected #st-ped === '0', got ${postDisconnectUi.stPed}`);
    assert.equal(postDisconnectUi.stInf, '-', `Expected #st-inf === '-', got ${postDisconnectUi.stInf}`);
    assert.equal(postDisconnectUi.stage1, '已断开');
    assert.equal(postDisconnectUi.stage2, '已停止');
    assert.strictEqual(
      postDisconnectUi.envSummary,
      DEFAULT_ENV_SUMMARY,
      `Expected #env-summary to match DEFAULT_ENV_SUMMARY after disconnect, got: ${postDisconnectUi.envSummary}`
    );
    caseResult.details.postDisconnectUi = postDisconnectUi;
    assert.equal(await page.locator('#mjpeg-img').isVisible(), false, 'Expected #mjpeg-img to be hidden after disconnect');
    assert.equal(await page.locator('#pip-placeholder').isVisible(), true, 'Expected #pip-placeholder to be visible after disconnect');

    const stateStatusAfterDisconnect = await page.evaluate(async (sessionId) => {
      const r = await fetch(`/api/live/${sessionId}/state`);
      return r.status;
    }, sid);
    assert.equal(
      stateStatusAfterDisconnect,
      404,
      `Expected GET /api/live/${sid}/state to return 404 after disconnect, got ${stateStatusAfterDisconnect}`
    );
    caseResult.details.stateStatusAfterDisconnect = stateStatusAfterDisconnect;

    await safeScreenshot(page, 'e2e_disconnected.png', summary);

    const presetResults = [];
    for (let idx = 0; idx < presetCount; idx += 1) {
      await page.evaluate((i) => {
        const sel = document.getElementById('preset-select');
        sel.selectedIndex = i;
        sel.dispatchEvent(new Event('change', { bubbles: true }));
      }, idx);

      const presetConnectPromise = page.waitForResponse(
        (resp) => resp.url().includes('/api/live/connect') && resp.request().method() === 'POST',
        { timeout: 45000 }
      );
      await page.click('#btn-connect');
      const presetResp = await presetConnectPromise;

      if (idx === 3) {
        assert.equal(
          presetResp.status(),
          200,
          `Expected preset #${idx} (路口 D 新 auth_key) /api/live/connect to return 200, got ${presetResp.status()}`
        );
        const presetData = await presetResp.json();
        assert.equal(presetData.ok, true);
        assert(presetData.sessionId, 'Expected sessionId for preset D connect');
        await page.waitForFunction(
          () => {
            const pill = document.getElementById('stage1-pill');
            const t = pill ? pill.textContent.trim() : '';
            return t === '待 4 点快标' || /首帧|就绪/.test(t);
          },
          null,
          { timeout: 45000 }
        );
        await safeScreenshot(page, 'e2e_preset_d_m3u8.png', summary);
        await page.click('#btn-disconnect');
        await page.waitForFunction(
          () => document.getElementById('stage1-pill')?.textContent.trim() === '已断开',
          null,
          { timeout: 20000 }
        );
        presetResults.push({
          index: idx,
          status: presetResp.status(),
          ui: await page.evaluate(() => ({
            stage1: document.getElementById('stage1-pill')?.textContent.trim(),
            stVeh: document.getElementById('st-veh')?.textContent.trim(),
            stPed: document.getElementById('st-ped')?.textContent.trim(),
          })),
        });
        continue;
      }

      assert.equal(
        presetResp.status(),
        502,
        `Expected preset #${idx} /api/live/connect to return 502, got ${presetResp.status()}`
      );

      await page.waitForFunction(
        () => {
          const pill = document.getElementById('stage1-pill');
          return pill && pill.textContent.trim() === '连接失败';
        },
        null,
        { timeout: 20000 }
      );

      const uiAfterFail = await page.evaluate(() => ({
        stage1: document.getElementById('stage1-pill')?.textContent.trim(),
        stVeh: document.getElementById('st-veh')?.textContent.trim(),
        stPed: document.getElementById('st-ped')?.textContent.trim(),
        envSummary: document.getElementById('env-summary')?.textContent.trim() || '',
      }));
      assert.equal(uiAfterFail.stage1, '连接失败');
      assert.equal(uiAfterFail.stVeh, '0');
      assert.equal(uiAfterFail.stPed, '0');
      assert.strictEqual(
        uiAfterFail.envSummary,
        DEFAULT_ENV_SUMMARY,
        `Expected #env-summary to match DEFAULT_ENV_SUMMARY after preset #${idx} connect fail, got: ${uiAfterFail.envSummary}`
      );
      assert.equal(await page.locator('#mjpeg-img').isVisible(), false, `Expected #mjpeg-img hidden after preset #${idx} connect fail`);
      assert.equal(await page.locator('#pip-placeholder').isVisible(), true, `Expected #pip-placeholder visible after preset #${idx} connect fail`);
      presetResults.push({ index: idx, status: presetResp.status(), ui: uiAfterFail });
    }

    caseResult.details.presetFallbackResults = presetResults;
    caseResult.passed = true;
  } catch (err) {
    caseResult.error = err ? String(err.stack || err.message || err) : String(err);
  } finally {
    if (!liveShotTaken) {
      await safeScreenshot(page, 'e2e_live_m3u8.png', summary);
    }
  }
  return caseResult;
}

async function main() {
  fs.mkdirSync(ARTIFACTS_DIR, { recursive: true });

  const summary = {
    baseUrl: BASE_URL,
    headless: true,
    cases: [],
    metrics: {},
    screenshots: [],
    trace: null,
    pageErrors: [],
    consoleErrors: [],
    passed: false,
  };

  let browser;
  let context;
  try {
    try {
      browser = await chromium.launch({
        headless: true,
        args: [
          '--use-gl=angle',
          '--use-angle=swiftshader',
          '--autoplay-policy=no-user-gesture-required',
          '--allow-file-access-from-files',
        ],
      });
    } catch (_err) {
      browser = await chromium.launch({ headless: true });
    }

    context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    await context.tracing.start({ screenshots: true, snapshots: true });

    const page = await context.newPage();

    page.on('pageerror', (err) => {
      summary.pageErrors.push(err ? String(err.stack || err.message || err) : 'Unknown pageerror');
    });

    page.on('console', (msg) => {
      if (msg.type() === 'error') {
        const text = msg.text();
        if (!isIgnoredConsoleError(text)) {
          summary.consoleErrors.push(text);
        }
      }
    });

    summary.cases.push(await runCase1Index(page, summary));
    summary.cases.push(await runCase2Preview(page, summary));
    summary.cases.push(await runCase3LiveM3u8(page, summary));

    const allCasesPassed = summary.cases.length === 3 && summary.cases.every((c) => c.passed === true);
    const noPageErrors = summary.pageErrors.length === 0;
    summary.passed = allCasesPassed && noPageErrors;

    if (!summary.passed) {
      process.exitCode = 1;
    }
  } catch (err) {
    summary.error = err ? String(err.stack || err.message || err) : String(err);
    summary.passed = false;
    process.exitCode = 1;
  } finally {
    if (context) {
      const tracePath = path.join(ARTIFACTS_DIR, 'trace.zip');
      try {
        await context.tracing.stop({ path: tracePath });
        summary.trace = tracePath;
      } catch (_traceErr) {
        // ignore tracing stop failure
      }
    }
    if (browser) {
      await browser.close().catch(() => {});
    }
    console.log(JSON.stringify(summary, null, 2));
  }
}

main();
