// 上传图片前的清场：关掉挡在上面的「AI 素材工具」抽屉、让残留遮罩不拦点击。
// 用法：browser_run_code_unsafe { filename: "output/skill/doudian-listing-api/scripts/draft/close_overlays.js" }
// 返回：{closed_ai, masks, modal_roots, blockers, ai_tool}
//   点击「批量上传规格图」「上传白底图」「上传主图」之前先跑一次；返回 blockers 为空才点。
// 注意：只关 AI 素材工具，不点「规格图设置」抽屉的取消（取消会把已传的图一起丢掉）。
async (page) => {
  const before = await page.evaluate(() => {
    const close = document.querySelector('button[aria-label="关闭AI素材工具"]');
    const visible = (e) => e && e.offsetParent !== null && e.getBoundingClientRect().width > 0;
    const masks = [...document.querySelectorAll('.ecom-g-modal-mask, .ecom-g-drawer-mask')];
    return {
      ai_tool: visible(close),
      masks: masks.length,
      modal_roots: [...document.querySelectorAll('.ecom-g-modal-root')]
        .filter((r) => r.getBoundingClientRect().width > 0).length,
    };
  });

  if (before.ai_tool) {
    await page.evaluate(() => document.querySelector('button[aria-label="关闭AI素材工具"]')?.click());
    await page.waitForTimeout(600);
  }

  await page.evaluate(() => {
    // 遮罩只取消拦截，不删节点（平台自己的关闭流程还要用）。
    document.querySelectorAll('.ecom-g-modal-mask, .ecom-g-drawer-mask')
      .forEach((m) => { m.style.pointerEvents = 'none'; });
    // 只剩空壳的 modal root（没有 .ecom-g-modal 子节点）会以整屏层挡住点击。
    [...document.querySelectorAll('.ecom-g-modal-root')].forEach((r) => {
      if (r.getBoundingClientRect().width > 0 && !r.querySelector('.ecom-g-modal:not([class*="leave"])')) {
        r.style.display = 'none';
      }
    });
  });
  await page.waitForTimeout(300);

  const after = await page.evaluate(() => {
    const visible = (e) => e && e.offsetParent !== null && e.getBoundingClientRect().width > 0;
    const close = document.querySelector('button[aria-label="关闭AI素材工具"]');
    // 页面中线与底部保存区各取一点，看最上层是什么：出现 mask / 素材工具容器即为拦截。
    const probes = [[0.5, 0.5], [0.5, 0.95]];
    const blockers = probes.map(([x, y]) => {
      const el = document.elementFromPoint(window.innerWidth * x, window.innerHeight * y);
      const tag = el ? `${el.tagName.toLowerCase()}.${String(el.className || '').split(' ')[0] || ''}` : 'null';
      return /mask|drawer|popup-container|素材/.test(tag) ? tag : null;
    }).filter(Boolean);
    return { ai_tool: visible(close), blockers };
  });

  return {
    closed_ai: before.ai_tool && !after.ai_tool,
    ai_tool: after.ai_tool,
    masks: before.masks,
    modal_roots: before.modal_roots,
    blockers: after.blockers,
  };
}
