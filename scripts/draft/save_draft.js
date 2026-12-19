// 保存草稿 + 直接取草稿 ID（0.3.12）
// 用法：browser_run_code_unsafe { filename: "output/skill/doudian-listing-api/scripts/draft/save_draft.js" }
// 返回：{ ok, draft_id, id_source, save_api, modal, modal_ok, modal_failed, api_failed, clicks, url }
//   id_source = save_api | url | none
//   none 时回退到草稿箱按最新一条取 ID（见 browser-draft.md「保存时」）
// 0.3.12 两处改动（第九轮实测）：
//   1. 保存接口可能 errno:0 但 msg 是失败原因（如「白底图比例要求1:1」），按失败处理。
//   2. 点击被残留遮罩挡住时既无请求也无弹窗：先清场（关 AI 素材抽屉、遮罩放行、隐藏空 modal-root）再点一次。
async (page) => {
  const posts = [];
  const onResp = async (r) => {
    try {
      const req = r.request();
      if (req.method() !== 'POST') return;
      const u = req.url();
      if (!/jinritemai\.com/.test(u)) return;
      if (!/(tproduct|product|draft|publish|save)/i.test(u)) return;
      const ct = r.headers()['content-type'] || '';
      if (!/json/i.test(ct)) return;
      const t = await r.text();
      if (!t) return;
      let j = null;
      try { j = JSON.parse(t); } catch (e) {}
      const raw = j && j.errno !== undefined ? j.errno : (j ? j.code : null);
      const m = t.match(/"product_?[iI]d"\s*:\s*"?(\d{15,20})"?/) || t.match(/"draft_?[iI]d"\s*:\s*"?(\d{15,20})"?/);
      posts.push({
        path: u.split('?')[0].replace(/^https?:\/\/[^/]+/, ''),
        status: r.status(),
        errno: raw === undefined ? null : raw,
        msg: (j && j.msg) || '',
        id: m ? m[1] : null,
      });
    } catch (e) {}
  };
  page.on('response', onResp);
  const isSaveReq = (req) => {
    try {
      if (req.method() !== 'POST') return false;
      const u = req.url();
      if (!/jinritemai\.com/.test(u)) return false;
      if (!/(tproduct|product|draft|publish|save)/i.test(u)) return false;
      const ct = req.headers()['content-type'] || '';
      return /json/i.test(ct);
    } catch (e) { return false; }
  };
  let saveRequested = false;
  const onReq = (req) => { if (isSaveReq(req)) saveRequested = true; };
  page.on('request', onReq);

  const clearOverlays = () => page.evaluate(() => {
    const close = document.querySelector('button[aria-label="关闭AI素材工具"]');
    if (close && close.offsetParent !== null) close.click();
    document.querySelectorAll('.ecom-g-modal-mask, .ecom-g-drawer-mask')
      .forEach((m) => { m.style.pointerEvents = 'none'; });
    [...document.querySelectorAll('.ecom-g-modal-root')].forEach((r) => {
      if (r.getBoundingClientRect().width > 0 && !r.querySelector('.ecom-g-modal:not([class*="leave"])')) {
        r.style.display = 'none';
      }
    });
  });

  const clickSave = async () => {
    const btn = page.locator('button, div[role=button], span').filter({ hasText: /^保存草稿$/ }).last();
    await btn.scrollIntoViewIfNeeded().catch(() => {});
    const box = await btn.boundingBox();
    if (!box) throw new Error('找不到「保存草稿」按钮，本次未点击（不要重复调用，先查遮罩/页签）');
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  };

  let modal = '';
  let modalFailed = false;
  let apiFailed = null;
  let clicks = 0;
  const deadline = Date.now() + 70000;
  await clickSave();
  clicks += 1;
  let lastActivity = Date.now();

  while (Date.now() < deadline) {
    await page.waitForTimeout(1000);
    const m = page.locator('.ecom-g-modal-root, .ecom-g-modal').filter({ hasText: /保存成功|保存失败|请完善|商品已删除/ }).last();
    if (await m.count()) {
      modal = (await m.innerText().catch(() => '')).replace(/\s+/g, ' ').slice(0, 300);
      modalFailed = /保存失败|请完善|商品已删除/.test(modal);
      break;
    }
    const bad = posts.find((p) => (p.errno && p.errno !== 0)
      || (/addWithSchema|editWithSchema/.test(p.path) && p.msg && /要求|失败|不符合|请|不能/.test(p.msg)));
    if (bad) { apiFailed = bad; break; }
    if (posts.length || saveRequested) lastActivity = Date.now();
    // 10 秒内既没有请求也没有弹窗 = 点击被遮罩吃掉：清场后重试一次。
    // 已发出保存请求（即使在途）时绝不再次点击，避免重复保存。
    if (!saveRequested && !posts.length && clicks < 2 && Date.now() - lastActivity > 10000) {
      await clearOverlays();
      await page.waitForTimeout(500);
      await clickSave();
      clicks += 1;
      lastActivity = Date.now();
    }
  }
  const okBtn = page.getByText('我知道了', { exact: true }).last();
  if (await okBtn.count()) { await okBtn.click({ force: true }).catch(() => {}); }
  await page.waitForTimeout(1500);
  page.off('response', onResp);
  page.off('request', onReq);

  const urlId = (page.url().match(/[?&]product_id=(\d{15,20})/) || [])[1] || null;
  const apiOk = posts.filter((p) => p.id && (!p.errno || p.errno === 0)).pop();
  const draft_id = (apiOk && apiOk.id) || urlId || null;
  const modalOk = /保存成功/.test(modal) && !modalFailed;
  return {
    ok: !apiFailed && !modalFailed && !!draft_id,
    draft_id,
    id_source: apiOk ? 'save_api' : (urlId ? 'url' : 'none'),
    save_api: posts.slice(-6),
    modal,
    modal_ok: modalOk,
    modal_failed: modalFailed,
    api_failed: apiFailed,
    clicks,
    url: page.url(),
  };
}
