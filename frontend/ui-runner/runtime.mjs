import fs from 'node:fs/promises';
import path from 'node:path';
import { expect } from '@playwright/test';

const agentCache = new WeakMap();

async function findText(page, text) {
  const exact = page.getByText(text, { exact: true }).first();
  if (await exact.count()) return exact;
  return page.getByText(text).first();
}

function whitespaceFlexibleName(value) {
  const characters = Array.from(String(value || '').replace(/\s+/g, ''));
  const escaped = characters.map((character) => character.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  return new RegExp(`^${escaped.join('\\s*')}$`);
}

async function findByRole(page, role, name) {
  if (!name) {
    const locator = page.getByRole(role);
    const count = await locator.count();
    if (count !== 1) throw new Error(`Role-only locator must match exactly one control; found ${count}`);
    return locator.first();
  }
  const exact = page.getByRole(role, { name, exact: true }).first();
  if (await exact.count()) return exact;
  return page.getByRole(role, { name: whitespaceFlexibleName(name) }).first();
}

function screenshotMaskLocator(page, descriptor) {
  if (typeof descriptor === 'string' && descriptor.trim()) return page.locator(descriptor.trim());
  if (!descriptor || typeof descriptor !== 'object') return null;
  if (descriptor.selector) return page.locator(String(descriptor.selector));
  if (descriptor.test_id) return page.getByTestId(String(descriptor.test_id));
  if (descriptor.label) return page.getByLabel(String(descriptor.label), { exact: true });
  if (descriptor.role) {
    const options = descriptor.name ? { name: String(descriptor.name), exact: true } : undefined;
    return page.getByRole(String(descriptor.role), options);
  }
  if (descriptor.text) return page.getByText(String(descriptor.text), { exact: true });
  return null;
}

export async function resolveScreenshotTarget(page, checkpoint = {}) {
  const descriptor = checkpoint.target;
  if (!descriptor) return page;
  if (typeof descriptor === 'object' && descriptor.role) {
    return findByRole(page, String(descriptor.role), descriptor.name ? String(descriptor.name) : undefined);
  }
  const locator = screenshotMaskLocator(page, descriptor);
  if (!locator) throw new Error('Screenshot target must define selector, test_id, label, role, or text');
  const count = await locator.count();
  if (count !== 1) throw new Error(`Screenshot target must match exactly one control; found ${count}`);
  return locator.first();
}

export function buildScreenshotOptions(page, checkpoint = {}, target = page) {
  const options = { animations: 'disabled' };
  if (target === page) options.fullPage = checkpoint.full_page !== false;
  const maxDiffPixels = Number(checkpoint.pixel_threshold);
  if (Number.isInteger(maxDiffPixels) && maxDiffPixels > 0) options.maxDiffPixels = maxDiffPixels;

  const maxDiffPixelRatio = Number(checkpoint.max_diff_pixel_ratio ?? 0.01);
  if (!Number.isFinite(maxDiffPixelRatio) || maxDiffPixelRatio < 0 || maxDiffPixelRatio > 1) {
    throw new Error('Screenshot max_diff_pixel_ratio must be between 0 and 1');
  }
  options.maxDiffPixelRatio = maxDiffPixelRatio;

  const mask = (Array.isArray(checkpoint.mask) ? checkpoint.mask : [])
    .map((descriptor) => screenshotMaskLocator(page, descriptor))
    .filter(Boolean);
  if (mask.length) options.mask = mask;
  return options;
}

async function midsceneAgent(page) {
  if (process.env.MIDSCENE_ENABLE !== 'true') {
    throw new Error('Midscene requires MIDSCENE_ENABLE=true and model credentials');
  }
  if (!agentCache.has(page)) {
    const { PlaywrightPageAgent } = await import('@midscene/web/playwright');
    agentCache.set(page, new PlaywrightPageAgent(page, { generateReport: false }));
  }
  return agentCache.get(page);
}

function targetDescription(step) {
  return String(step.label || step.name || step.text || step.target || step.test_id || 'the intended control').slice(0, 500);
}

function isSensitiveFill(step) {
  const target = targetDescription(step);
  return /password|passwd|passcode|token|secret|api.?key|authorization|密码|口令|密钥/i.test(target);
}

function healingPrompt(step) {
  const target = targetDescription(step);
  if (step.action === 'click') {
    return `Perform exactly one action: click the visible control described as "${target}". Do not perform any other action.`;
  }
  if (step.action === 'fill') {
    return `Perform exactly one action: fill the visible field described as "${target}" with "${String(step.value || '').slice(0, 1000)}". Do not submit the form.`;
  }
  return `Perform exactly one action: select "${String(step.value || '').slice(0, 500)}" in the visible control described as "${target}".`;
}

async function executeDeterministicAction(page, step) {
  if (step.action === 'click') {
    let target;
    if (step.test_id) target = page.getByTestId(step.test_id).first();
    else if (step.label) target = page.getByLabel(step.label, { exact: true }).first();
    else if (step.role) target = await findByRole(page, step.role, step.name || step.text);
    else target = await findText(page, step.text || step.name);
    await target.click();
    return;
  }
  if (step.action === 'fill') {
    let locator;
    if (step.test_id) locator = page.getByTestId(step.test_id).first();
    else if (step.label || step.target) locator = page.getByLabel(step.label || step.target, { exact: true }).first();
    else if (step.role) locator = await findByRole(page, step.role, step.name);
    else throw new Error('Fill action has no stable locator');
    await locator.fill(step.value || '');
    return;
  }
  let locator;
  if (step.test_id) locator = page.getByTestId(step.test_id).first();
  else if (step.label || step.target) locator = page.getByLabel(step.label || step.target, { exact: true }).first();
  else if (step.role) locator = await findByRole(page, step.role, step.name);
  else throw new Error('Select action has no stable locator');
  await locator.selectOption({ label: step.value });
}

async function executeStep(page, step, context) {
  const getMidsceneAgent = context.midsceneFactory || midsceneAgent;
  switch (step.action) {
    case 'goto':
      await page.goto(step.url, { waitUntil: 'domcontentloaded' });
      return;
    case 'click':
    case 'fill':
    case 'select':
      try {
        await executeDeterministicAction(page, step);
      } catch (playwrightError) {
        if (process.env.MIDSCENE_ENABLE !== 'true' || (step.action === 'fill' && isSensitiveFill(step))) {
          throw playwrightError;
        }
        const prompt = healingPrompt(step);
        const started = Date.now();
        try {
          await (await getMidsceneAgent(page)).aiAct(prompt);
          context.healing.push({
            step_index: context.stepIndex,
            action: step.action,
            target: targetDescription(step),
            healed: true,
            duration_ms: Date.now() - started,
            original_error: String(playwrightError?.message || playwrightError).slice(0, 1000),
          });
        } catch (midsceneError) {
          const error = new Error(
            `Playwright action failed: ${String(playwrightError?.message || playwrightError)}\nMidscene healing failed: ${String(midsceneError?.message || midsceneError)}`,
          );
          error.cause = playwrightError;
          throw error;
        }
      }
      return;
    case 'wait':
      if (step.value === 'networkidle') await page.waitForLoadState('networkidle');
      else await page.waitForTimeout(Number(step.value) || 500);
      return;
    case 'assert_visible': {
      let target;
      if (step.test_id) target = page.getByTestId(step.test_id).first();
      else if (step.label) target = page.getByLabel(step.label, { exact: true }).first();
      else if (step.role) target = await findByRole(page, step.role, step.name || step.text);
      else target = await findText(page, step.text || step.name);
      await target.waitFor({ state: 'visible' });
      return;
    }
    case 'assert_semantic':
      await (await getMidsceneAgent(page)).aiAssert(step.prompt);
      return;
    case 'midscene_act':
      await (await getMidsceneAgent(page)).aiAct(step.prompt);
      return;
    case 'observe':
      return;
    case 'review':
      throw new Error(`Step requires human review: ${step.instruction}`);
    default:
      throw new Error(`Unsupported UI test action: ${step.action}`);
  }
}

export async function executeManifest(page, manifest, artifactDir, options = {}) {
  const { baselines = {}, testInfo, midsceneFactory, skipInitialGoto = false } = options;
  const checkpoints = [];
  const healing = [];
  try {
    for (const [index, step] of manifest.steps.entries()) {
      if (!(skipInitialGoto && index === 0 && step.action === 'goto')) {
        await executeStep(page, step, { healing, stepIndex: index, midsceneFactory });
      }
      for (const checkpoint of (manifest.checkpoints || []).filter((item) => item.step_index === index)) {
        const filename = `${String(checkpoint.name).replace(/[^a-zA-Z0-9._-]/g, '_')}.png`;
        const screenshot = path.join(artifactDir, filename);
        const fullScreenshot = path.join(artifactDir, `${String(checkpoint.name).replace(/[^a-zA-Z0-9._-]/g, '_')}-full.png`);
        let status = 'captured';
        let screenshotTarget = page;
        try {
          screenshotTarget = await resolveScreenshotTarget(page, checkpoint);
          const screenshotOptions = buildScreenshotOptions(page, checkpoint, screenshotTarget);
          if (baselines[checkpoint.name]) {
            if (!testInfo) throw new Error('Playwright Test context is required for screenshot baseline assertions');
            const expectedPath = testInfo.snapshotPath(filename);
            await fs.mkdir(path.dirname(expectedPath), { recursive: true });
            await fs.copyFile(baselines[checkpoint.name], expectedPath);
            await expect(screenshotTarget).toHaveScreenshot(filename, screenshotOptions);
            status = 'matched';
          }
          await screenshotTarget.screenshot({
            path: screenshot,
            animations: 'disabled',
            ...(screenshotTarget === page ? { fullPage: checkpoint.full_page !== false } : {}),
            ...(screenshotOptions.mask ? { mask: screenshotOptions.mask } : {}),
          });
          if (screenshotTarget !== page) {
            await page.screenshot({ path: fullScreenshot, fullPage: true, animations: 'disabled' });
          }
          checkpoints.push({ name: checkpoint.name, type: checkpoint.assertion_type, status, path: screenshot });
        } catch (error) {
          await screenshotTarget.screenshot({
            path: screenshot,
            animations: 'disabled',
            ...(screenshotTarget === page ? { fullPage: checkpoint.full_page !== false } : {}),
          }).catch(() => {});
          if (screenshotTarget !== page) {
            await page.screenshot({ path: fullScreenshot, fullPage: true, animations: 'disabled' }).catch(() => {});
          }
          checkpoints.push({ name: checkpoint.name, type: checkpoint.assertion_type, status: 'mismatched', path: screenshot });
          error.checkpoints = checkpoints;
          throw error;
        }
      }
    }
    if (!(manifest.checkpoints || []).length) {
      const screenshot = path.join(artifactDir, 'final.png');
      await page.screenshot({ path: screenshot, fullPage: true, animations: 'disabled' });
      checkpoints.push({ name: 'final', type: 'screenshot', status: 'captured', path: screenshot });
    }
  } catch (error) {
    error.checkpoints ||= checkpoints;
    error.healing = healing;
    throw error;
  }
  return { checkpoints, healing };
}

export async function loadInput() {
  const inputFile = process.env.UI_TEST_TASK_FILE;
  if (!inputFile) throw new Error('UI_TEST_TASK_FILE is required');
  return JSON.parse(await fs.readFile(inputFile, 'utf8'));
}
