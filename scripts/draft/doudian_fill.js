async (page) => {
  // Rendered by fill_plan.py. One call: precheck -> fill (mode=fill only) -> one readback.
  // It never submits the form. Image upload is not handled here.
  const JOB = __JOB__;
  const MODE = __MODE__;
  const URL_PART = __URL_PART__;
  const started = Date.now();
  // 动态文本进入正则/CSS 属性前转义，保持按字面精确匹配（不做模糊）。
  const escRe = (s) => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const escCss = (s) => String(s).replace(/\\/g, '\\\\').replace(/"/g, '\\"');

  const pages = page.context().pages();
  let targets = pages.filter((x) => x.url() === URL_PART);
  if (!targets.length) targets = pages.filter((x) => x.url().includes(URL_PART));
  if (targets.length !== 1 || !targets[0].url().includes('/ffa/g/create')) {
    return { aborted: '目标标签页不唯一或不是商品编辑页', matched: targets.map((x) => x.url()) };
  }
  const p = targets[0];
  await p.bringToFront();
  // 不改调用方视口：新 UI 右栏字段在 CSS x≈1800，缩视口曾导致点击全部超时（2026-12-02/03 两次实测）。

  const field = (label) => p.locator(`[attr-field-id="${escCss(label)}"]`).first();
  const dropdown = () => p.locator('.ecom-g-select-dropdown:not(.ecom-g-select-dropdown-hidden)').last();
  // 每个 ecom select 的弹层都常驻 DOM，class 带 auto-dropdown-id-<字段名>：按字段名精确取，别用 last()。
  // 例外（2026-12-03 实测）：风格/图案/里料材质 是 tree-select，弹层没有 auto-dropdown-id-*，
  // 列表还虚拟化（只渲染约 10 项），必须退回可见的 .ecom-g-tree-select-dropdown 再靠打字过滤。
  const dropdownFor = async (label) => {
    const byId = p.locator(`[class~="auto-dropdown-id-${escCss(label)}"]`);
    if (await byId.count()) return byId.first();
    return p.locator('.ecom-g-tree-select-dropdown:visible').last();
  };
  const pause = (ms = 300) => p.waitForTimeout(ms);
  const quick = { timeout: 20000 };
  // 2026-12-03 实测：AI 智能填写助手出现后，页面滚动容器会让 Playwright 的 scrollIntoViewIfNeeded 永久卡住
  // （click 日志停在 "scrolling into view if needed"，20s 超时，整页所有字段都点不动）。
  // 统一用 DOM 事件点击绕过可操作性/滚动检查；文本输入仍用 fill()（不受影响）。
  // 2026-12-03 补充实测：有些控件（尺码表「上移」、列表末尾的「+新建<字段名>」）只认 pointer 事件序列，
  // 只派发 mousedown/mouseup/click 时点击无效但不报错，必须带上 pointerdown/pointerup。
  const jsClick = async (loc) => {
    const el = await loc.first().elementHandle(quick);
    if (!el) throw new Error('元素不存在');
    await el.evaluate((n) => {
      const opts = { bubbles: true, cancelable: true, view: window };
      [n, n.querySelector('span,svg')].filter(Boolean).forEach((el) => {
        el.dispatchEvent(new PointerEvent('pointerdown', opts));
        el.dispatchEvent(new MouseEvent('mousedown', opts));
        el.dispatchEvent(new PointerEvent('pointerup', opts));
        el.dispatchEvent(new MouseEvent('mouseup', opts));
        el.dispatchEvent(new MouseEvent('click', opts));
      });
    });
  };
  // 2026-12-03 实测：本页把 CSS 过渡全禁用了（transition-duration 恒为 0s），rc-motion 等不到
  // transitionend 就一直停在 enter/leave 首帧——弹层 width/opacity 为 0 且 pointer-events:none，
  // 人眼看是「弹层打开了」，脚本却点不到；遮罩则整屏拦截点击。每次开弹层后强制去掉动画类并置为终态。
  const forcePopup = async () => {
    await p.evaluate(() => {
      document.querySelectorAll('[class*="-enter"], [class*="-leave"], [class*="-appear"]').forEach((e) => {
        e.classList.remove(...[...e.classList].filter((c) => /-(enter|leave|appear)(-active)?$/.test(c)));
        if (/select-dropdown|modal|drawer/.test(e.className)) {
          e.style.opacity = '1';
          e.style.transform = 'none';
          e.style.pointerEvents = 'auto';
        }
      });
      // 残留遮罩会挡住后续所有点击（实测底部保存按钮曾被 .ecom-g-drawer-mask 拦截）。
      document.querySelectorAll('.ecom-g-modal-mask, .ecom-g-drawer-mask').forEach((m) => { m.style.pointerEvents = 'none'; });
    });
  };
  const unstick = () => p.evaluate(() => {
    [...document.querySelectorAll('.ecom-g-modal-root')].forEach((r) => {
      if (r.getBoundingClientRect().width > 0 && !r.querySelector('.ecom-g-modal:not([class*="leave"])')) r.style.display = 'none';
    });
    document.querySelectorAll('.ecom-g-modal-mask, .ecom-g-drawer-mask').forEach((m) => { m.style.pointerEvents = 'none'; });
    const close = document.querySelector('button[aria-label="关闭AI素材工具"]');
    if (close && close.offsetParent !== null) close.click();
  });
  // 元素被 aria-disabled 祖先或浮层挡住时，按坐标点（不经过 Playwright 的可操作性检查）。
  const mouseClick = async (loc) => {
    const box = await loc.first().boundingBox();
    if (!box || !box.width) throw new Error('元素不可见');
    await p.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  };
  const same = (a, b) => JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());
  // 2026-12-03 实测：级联的「确定 (N)」不在 `.ecom-g-cascader-menus`（那是左右两列菜单）里，
  // 而在它的父容器 `.styles_popupFooter` 中；用 `pop.getByText(/^确定/)` 会等满 20 秒超时，
  // 整步失败后按 Escape 关掉，尺码会以平台默认顺序(L/M/S/XS)落库、排序也没执行。按含按钮的外层容器取。
  const cascaderConfirm = async () => {
    const root = p.locator('.ecom-g-cascader-menus').filter({ has: p.locator('button') }).last();
    const btn = root.locator('button').filter({ hasText: /^确定/ }).last();
    await jsClick(btn);
  };
  const selected = (label) => field(label).evaluate((el) =>
    [...el.querySelectorAll('.ecom-g-select-selection-item')].map((e) => (e.getAttribute('title') || e.innerText).trim()));

  const readback = () => p.evaluate((jobColors) => {
    const escAttr = (s) => String(s).replace(/\\/g, '\\\\').replace(/"/g, '\\"');
    const first = (label) => document.querySelector(`[attr-field-id="${escAttr(label)}"]`);
    const textInputs = (el) => [...el.querySelectorAll('input,textarea')].filter((i) =>
      !['file', 'search', 'radio', 'checkbox'].includes(i.type) && i.getAttribute('role') !== 'combobox');
    const stripRemark = (t) => (t || '').replace(/（.*）$/, ''); // a filled 备注 shows as "XS（80-95斤 …）"
    // 多色时第 1 列是颜色、第 2 列是尺码；单色时颜色列可能不渲染，退回第 1 列当尺码。
    const rowSpec = (tr) => {
      const cells = [...tr.children].map((td) => td.innerText.trim());
      if (jobColors.includes(cells[0])) return { color: cells[0], size: stripRemark(cells[1]) };
      return { color: jobColors.length === 1 ? jobColors[0] : '', size: stripRemark(cells[0]) };
    };
    const fields = {};
    for (const el of document.querySelectorAll('[attr-field-id]')) {
      const label = el.getAttribute('attr-field-id');
      if (!label || fields[label]) continue;
      fields[label] = {
        sel: [...el.querySelectorAll('.ecom-g-select-selection-item')].map((e) => (e.getAttribute('title') || e.innerText).trim()),
        inp: textInputs(el).map((i) => i.value).filter(Boolean),
        chk: [...el.querySelectorAll('input:checked')].map((i) => (i.closest('label') || i.parentElement).innerText.trim()),
      };
    }
    const material = first('面料材质')?.querySelector('.aurora-dorami-composition-select-wrapper')?.innerText || '';
    const composition = [...material.replace(/\s+/g, ' ').matchAll(/([^\s%]+) ([\d.]+)%/g)].map((m) => [m[1], m[2]]);
    const skus = [...document.querySelectorAll('input[placeholder="请输入erp编码"]')].map((code) => {
      const tr = code.closest('tr');
      const stock = tr.querySelector('input[placeholder="请输入库存"]');
      // A reopened draft shows stock as cell text ("0 增 减") and leaves the input empty.
      const shown = stock?.closest('td')?.innerText.trim().match(/^\d+/)?.[0] || '';
      return {
        ...rowSpec(tr),
        price: textInputs(tr)[0]?.value || '',
        stock: stock?.value || shown,
        code: code.value,
      };
    });
    const spec_remarks = {};
    for (const v of document.querySelectorAll('[attr-field-id="商品规格"] div[class*="style_skuValue__"]')) {
      const label = v.querySelector('.ecom-g-cascader-picker-label')?.innerText.trim();
      if (label) spec_remarks[label] = v.querySelector('input[placeholder="备注"]')?.value || '';
    }
    const size_rows = {};
    // 2026-12-02 新 UI: 尺码表没有 attr-field-id，按表头「身高(cm)」定位表格。
    const chartTable = [...document.querySelectorAll('table')].find((t) => t.innerText.includes('身高(cm)'));
    for (const tr of chartTable?.querySelectorAll('tbody tr') || []) {
      const cells = [...tr.children].slice(0, -1).map((c) => textInputs(c).map((i) => i.value));
      const name = cells[0]?.[0] || tr.children[0]?.innerText.trim();
      if (name) size_rows[name] = cells.slice(1).map((v) => v.filter(Boolean).join('~'));
    }
    const images = (label) => new Set([...(first(label)?.querySelectorAll('img') || [])]
      .map((i) => i.src.split('?')[0].split('/').pop().split('~')[0]).filter((s) => /^(jpe?g|png)_/.test(s))).size;
    return { url: location.href, fields, composition, skus, spec_remarks, size_rows, main_count: images('主图'), detail_count: images('商品详情') };
  }, JOB.colors);

  if (MODE === 'read') return { readback: await readback(), seconds: (Date.now() - started) / 1000 };

  // Precheck before the first write: every field we intend to fill must exist.
  const wanted = [...JOB.fields.map((f) => f.label), ...(JOB.material.length ? ['面料材质'] : [])];
  const absent = [];
  for (const label of wanted) if (!(await field(label).count())) absent.push(label);
  if (absent.length) return { aborted: '页面缺少字段，未做任何写入', absent };

  const failed = [];
  const uncleared = [];
  const step = async (name, fn) => {
    try {
      await fn();
    } catch (e) {
      failed.push({ field: name, error: String(e.message).split('\n')[0].slice(0, 200) });
      await p.keyboard.press('Escape');
    }
  };

  const open = async (label) => {
    await unstick();
    await jsClick(field(label).locator('.ecom-g-select-selector'));
    // JS 点击不一定给搜索框焦点；pick() 里要靠键盘输入过滤选项。
    await field(label).evaluate((el) => el.querySelector('input[role=combobox], input:not([type=file])')?.focus());
    await pause();
    await forcePopup();
  };

  // Option must match the dictionary value exactly; near synonyms are never picked.
  // create=true: when no exact option exists, click the platform's「新建」option for this value.
  const pick = async (label, value, create = false) => {
    const dd = await dropdownFor(label);
    const exact = dd.locator(`.ecom-g-select-item-option[title="${escCss(value)}"]`)
      .or(dd.locator('.ecom-g-select-tree-title').getByText(value, { exact: true }));
    if (!(await exact.count())) {
      // searchable and virtual lists render the option only after typing.
      // tree-select 上一次的搜索词会留在输入框里，先清空再打，避免拼成「休闲卡通动漫」。
      await field(label).locator('input[role=combobox], input:not([type=file])').first()
        .fill('', quick).catch(() => {});
      await p.keyboard.type(value);
      try {
        await exact.first().waitFor(create ? { timeout: 2000 } : quick); // create 字段没选项时别等满 20s
      } catch (e) {
        if (!create) throw e;
        // 2026-12-02 新 UI:「新建」是内联表单（输入框 + 确认图标）；2026-12-03 实测入口是列表末尾的
        // 叶子节点「+新建<字段名>」（div/span），button、[role=button]、option 都匹配不到。
        // 2026-12-03 第八轮实测：适用年龄搜到「暂无数据」时入口并不在列表里，第一次必失败，
        // 靠平台 AI 预填事后补上才蒙混过关。改成：扫一遍没入口就 Esc 重开再扫，仍没有才抛错。
        const openCustom = async () => {
          const box = dd.locator('input[placeholder="请输入自定义属性"]');
          if (await box.count()) return true;
          await dd.evaluate((ddEl) => {
            const nodes = [...ddEl.querySelectorAll('div,span,a,li')]
              .filter((e) => /^\s*\+?\s*新建/.test(e.textContent.trim()))
              .filter((e) => ![...e.children].some((c) => /新建/.test(c.textContent.trim())));
            const el = nodes[nodes.length - 1];
            if (!el) return;
            const o = { bubbles: true, cancelable: true, view: window };
            el.dispatchEvent(new PointerEvent('pointerdown', o));
            el.dispatchEvent(new MouseEvent('mousedown', o));
            el.dispatchEvent(new PointerEvent('pointerup', o));
            el.dispatchEvent(new MouseEvent('mouseup', o));
            el.dispatchEvent(new MouseEvent('click', o));
          });
          await pause(600);
          return !!(await box.count());
        };
        let ready = await openCustom();
        if (!ready) {
          // 列表可能还在加载或被搜索词过滤掉了入口：关掉重开一次再扫。
          await p.keyboard.press('Escape');
          await pause(400);
          await open(label);
          await field(label).locator('input[role=combobox], input:not([type=file])').first()
            .fill(value, quick).catch(() => {});
          await pause(1200);
          ready = await openCustom();
        }
        if (!ready) throw new Error(`没有「${value}」选项，新建入口也没出现`);
        await dd.locator('input[placeholder="请输入自定义属性"]').first().fill(value, quick);
        await jsClick(dd.locator('img[alt="确认"]'));
        await pause();
        const created = dd.locator(`.ecom-g-select-item-option[title="${escCss(value)}"]`)
          .or(dd.locator(`.ecom-g-select-tree-title`).getByText(value, { exact: true }));
        if (await created.count()) {
          await jsClick(created);
          await pause();
          return;
        }
        throw new Error(`新建「${value}」后选项仍未出现`);
      }
    }
    await jsClick(exact);
    await pause();
  };

  const removeTag = async (label, value) => {
    const tag = field(label).locator('.ecom-g-select-selection-item').filter({ hasText: value }).first();
    await jsClick(tag.locator('.ecom-g-select-selection-item-remove'));
    await pause();
  };

  const fillField = async ({ label, kind, values, create = false }) => {
    if (kind === 'text') {
      const input = field(label).locator('input:not([type=file]), textarea').first();
      if ((await input.inputValue(quick)) !== values[0]) {
        await input.fill(values[0], quick);
        await input.press('Tab');
      }
      return;
    }
    let current = await selected(label);
    if (same(current, values)) return;
    if (kind === 'multi') {
      for (const extra of current.filter((v) => !values.includes(v))) await removeTag(label, extra);
      for (const value of values.filter((v) => !current.includes(v))) {
        await open(label);
        await pick(label, value, create);
        await p.keyboard.press('Escape');
        await pause();
      }
    } else {
      await open(label);
      await pick(label, values[0], create);
    }
    current = await selected(label);
    if (!same(current, values)) throw new Error(`选择后回读为 ${current.join(',') || '空'}`);
  };

  const clearField = async (label) => {
    if (!(await field(label).count()) || !(await selected(label)).length) return;
    const removes = field(label).locator('.ecom-g-select-selection-item-remove');
    for (let n = await removes.count(); n > 0; n--) {
      await jsClick(removes);
      await pause();
    }
    if ((await selected(label)).length) {
      // 2026-12-03 第十轮实测：单选（如下摆设计）没有 remove 图标，clear 图标要 hover 才出现，
      // JS click 打不开。先 hover 选择器，再按坐标点 clear。
      const clear = field(label).locator('.ecom-g-select-clear').first();
      if (await clear.count()) {
        await field(label).locator('.ecom-g-select-selector').first().hover().catch(() => {});
        await pause(200);
        const box = await clear.boundingBox();
        if (box) await p.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
        else await clear.evaluate((n) => n.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })));
        await pause(400);
      }
    }
    if ((await selected(label)).length) uncleared.push(label);
  };

  // mode=clear：保存前的最后一道闸。AI 预填会在图片/属性交互后再次回填明确要求不填的字段，
  // 所以清空必须在所有交互之后、点保存之前单独跑一次，并回读确认真的为空。
  if (MODE === 'clear') {
    for (const label of JOB.clear) await step(label, () => clearField(label));
    await pause(1500);
    for (const label of JOB.clear) {
      if ((await selected(label)).length) await step(`${label}(复清)`, () => clearField(label));
    }
    const after = {};
    for (const label of JOB.clear) after[label] = await selected(label);
    return {
      mode: 'clear',
      after,
      still_filled: Object.keys(after).filter((k) => after[k].length),
      failed,
      uncleared,
      seconds: (Date.now() - started) / 1000,
    };
  }

  const fillMaterial = async () => {
    const now = (await readback()).composition;
    if (JSON.stringify(now) === JSON.stringify(JOB.material)) return;
    await unstick();
    // 2026-12-03 实测：点 wrapper / 点 .aurora-select 都不展开，只有 input.aurora-select-input 上的
    // 事件序列能打开；打开后弹层停在 slide-up-enter 首帧（宽高 0、pointer-events:none），需 forcePopup。
    await field('面料材质').evaluate((el) => {
      const inp = el.querySelector('input.aurora-select-input');
      const o = { bubbles: true, cancelable: true, view: window };
      inp.dispatchEvent(new MouseEvent('mousedown', o));
      inp.dispatchEvent(new MouseEvent('mouseup', o));
      inp.click();
      inp.focus();
    });
    await pause(800);
    await forcePopup();
    const pop = p.locator('.aurora-dorami-composition-select-dropdown').first();
    const rows = pop.locator('.aurora-dorami-composition-select-selected-row');
    const clear = pop.locator('.aurora-dorami-composition-select-clear');
    // 没有已选行时 clear 控件根本不存在，waitFor 会超时（2026-12-02 实测）。
    // A self-created material disappears from the option list once removed: rebuild only when the names differ.
    const keep = same(now.map(([name]) => name), JOB.material.map(([name]) => name));
    if (!keep && (await rows.count()) && (await clear.count())) { await jsClick(clear); await pause(); }
    for (const [name] of keep ? [] : JOB.material) {
      const search = pop.locator('input[placeholder="搜索材质"]');
      await search.fill(name, quick);
      await pause(800);
      const option = pop.locator('.aurora-dorami-composition-select-option-label').getByText(name, { exact: true });
      if (await option.count()) {
        await jsClick(option);
      } else { // source name verbatim through the normal create entry (references/material-parts.md)
        // 「新建材质」只在搜索无结果时出现，且普通 click 不触发：必须派发 pointer+mouse 事件序列。
        await pop.locator('.aurora-dorami-composition-select-create').evaluate((n) => {
          const o = { bubbles: true, cancelable: true, view: window };
          [n, n.querySelector('span')].filter(Boolean).forEach((el) => {
            el.dispatchEvent(new PointerEvent('pointerdown', o));
            el.dispatchEvent(new MouseEvent('mousedown', o));
            el.dispatchEvent(new PointerEvent('pointerup', o));
            el.dispatchEvent(new MouseEvent('mouseup', o));
            el.dispatchEvent(new MouseEvent('click', o));
          });
        });
        await pause(800);
        await pop.locator('input[placeholder="请输入材质"]').fill(name, quick);
        await jsClick(pop.locator('.aurora-dorami-composition-select-create [alt="确认"]'));
        await pause(800);
      }
      await search.fill('', quick);
      await pause(400);
    }
    for (const [name, percent] of JOB.material) {
      const idx = (await rows.evaluateAll((rs) => rs.map((r) => r.innerText.replace(/\s+/g, ' '))))
        .findIndex((t) => t.startsWith(name));
      if (idx < 0) throw new Error(`已选里没有「${name}」`);
      const spin = rows.nth(idx).locator('input').first();
      // 比例框只 fill 不聚焦时不提交：填完必须 Tab 提交，逐行串行。
      await spin.fill(percent, quick);
      await pause(300);
      await p.keyboard.press('Tab');
      await pause(300);
    }
    await p.keyboard.press('Escape');
    await pause(600);
    const after = (await readback()).composition;
    if (JSON.stringify(after) !== JSON.stringify(JOB.material)) throw new Error(`填写后回读为 ${JSON.stringify(after)}`);
  };

  // 2026-12-03 第九轮实测：`.ecom-g-cascader-menus:visible` 常匹配不到（页面禁用了动画，`getBoundingClientRect`
  // 为 0），`pop` 落到隐藏的旧容器里 → `li[title="XS"]` 不存在 → jsClick 等满 20 秒，整步失败，
  // 结果尺码少 XS、顺序没排、备注全空。改按「含确定按钮的那个弹层」定位，不用 :visible。
  const cascaderPopup = async () => {
    const roots = p.locator('.ecom-g-cascader-menus').filter({ has: p.locator('button') });
    if (await roots.count()) return roots.last();
    return p.locator('.ecom-g-cascader-menus').last();
  };
  // 双色拼接等自定义规格值：级联弹层里没有该选项时，点弹层内的「+新建<维度>」入口并输入值。
  // 入口/输入框沿用普通字段新建的 DOM 约定（2026-12-03 实测），规格级联内需实跑验证。
  const createCascaderValue = async (pop, dimension, value) => {
    const findBox = () => pop.locator('input[placeholder="请输入自定义属性"]');
    if (!(await findBox().count())) {
      await pop.evaluate((el, dim) => {
        const nodes = [...el.querySelectorAll('div,span,a,li,button')]
          .filter((e) => /^\s*\+?\s*新建/.test((e.textContent || '').trim()))
          .filter((e) => ![...e.children].some((c) => /新建/.test(c.textContent || '')));
        const target = nodes.find((e) => (e.textContent || '').includes(dim)) || nodes[nodes.length - 1];
        if (!target) return;
        const o = { bubbles: true, cancelable: true, view: window };
        target.dispatchEvent(new PointerEvent('pointerdown', o));
        target.dispatchEvent(new MouseEvent('mousedown', o));
        target.dispatchEvent(new PointerEvent('pointerup', o));
        target.dispatchEvent(new MouseEvent('mouseup', o));
        target.dispatchEvent(new MouseEvent('click', o));
      }, dimension);
      await pause(600);
    }
    const box = findBox().first();
    if (!(await box.count())) throw new Error(`级联里没有「+新建${dimension}」入口，无法新建自定义值「${value}」`);
    await box.fill(value, quick);
    await pause(300);
    const confirm = pop.locator('img[alt="确认"], button:has-text("确认"), button:has-text("确定")').first();
    if (await confirm.count()) await jsClick(confirm);
    else await p.keyboard.press('Enter');
    await pause(800);
  };

  const cascader = async (dimension, wantedValues, group, openWith = '', creatable = false) => {
    const picker = p.locator('[attr-field-id="商品规格"] .ecom-g-cascader-picker')
      .filter({ hasText: `请选择/输入${dimension}` });
    // 2026-12-04 实测：平台 AI 预填先一步建好了规格，占位「请选择/输入颜色分类」的入口就不存在了。
    // 老代码在这里 elementHandle 等满 20 秒，整个「商品规格」步骤失败，尺码排序和备注一起丢。
    // 多色补色时维度已有值，改点一个已选 chip 打开级联（openWith）；两者都没有才算没有入口。
    if (await picker.count()) {
      await jsClick(picker);
    } else if (openWith) {
      const chip = p.locator('[attr-field-id="商品规格"] .ecom-g-cascader-picker')
        .filter({ hasText: new RegExp(`^${escRe(openWith)}$`) }).first();
      if (!(await chip.count())) throw new Error(`找不到「${openWith}」的规格入口`);
      await jsClick(chip);
    } else {
      return; // 差异交给回读比对，不在这一步抛错
    }
    const pop = await cascaderPopup();
    // 2026-12-03 实测：级联会记住上次的分组，再次打开可能直接停在「中国码」层、没有分组列；
    // 这时硬点 li[title="中国码"] 抛「元素不存在」，整步静默失败（尺码一个都没加上）。分组列存在才点。
    const groupItem = pop.locator(`li[title="${escCss(group)}"]`);
    if (await groupItem.count()) {
      await jsClick(groupItem);
      await pause(600);
    }
    for (const value of wantedValues) {
      let item = pop.locator(`li[title="${escCss(value)}"]`);
      if (!(await item.count()) && creatable) {
        await createCascaderValue(pop, dimension, value);
        item = pop.locator(`li[title="${escCss(value)}"]`);
      }
      // 列是虚拟滚动的：目标项还没渲染时先等一会儿，再滚到它。
      if (!(await item.count())) {
        await pause(800);
        await pop.locator('li').last().evaluate((n) => n.scrollIntoView(false)).catch(() => {});
        await pause(400);
      }
      // 2026-12-03 实测：勾选框是 `<label><span class="ecom-g-checkbox"><input type=checkbox>…`，
      // jsClick 会在 label 和它内部的 span 上各派发一次 click，等于点两下——勾上又取消（弹窗底部显示「确定 (0)」，
      // 提交后什么都不落）。必须直接点内部 input[type=checkbox]，只触发一次。
      const input = item.locator('input[type=checkbox]').first();
      if (await input.count()) {
        if (!(await input.isChecked())) await input.evaluate((n) => n.click());
      } else {
        await jsClick(item); // 颜色是单选时没有 checkbox，点 li 即替换
      }
    }
    await cascaderConfirm();
    await pause(800);
    // 勾完必须回读：级联弹层能打开、checkbox 也点得上，但值不一定落进规格（2026-12-03 实测）。
    const rb2 = await readback();
    const landed = [...Object.keys(rb2.spec_remarks), ...rb2.skus.map((s) => s.size)];
    const lost = wantedValues.filter((v) => !landed.includes(v));
    if (lost.length) throw new Error(`级联后仍缺 ${lost.join('/')}`);
  };

  // AI 预填了别的颜色时，级联里取消旧色的勾选，再勾目标色（2026-12-03 实测颜色也是 checkbox）。
  const removeColor = async (color) => {
    const picker = p.locator('[attr-field-id="商品规格"] .ecom-g-cascader-picker')
      .filter({ hasText: new RegExp(`^${escRe(color)}$`) }).first();
    await jsClick(picker);
    const pop = await cascaderPopup();
    const group = (JOB.color_group_map || {})[color] || JOB.color_groups[color];
    const groupItem = pop.locator(`li[title="${escCss(group)}"]`);
    if (group && (await groupItem.count())) await jsClick(groupItem);
    await pause(500);
    const box = pop.locator(`li[title="${escCss(color)}"] input[type=checkbox]`).first();
    if (await box.count()) await box.evaluate((n) => { if (n.checked) n.click(); });
    else await jsClick(pop.locator(`li[title="${escCss(color)}"]`));
    await pause(600);
    await cascaderConfirm();
    await pause(800);
    const chips = Object.keys((await readback()).spec_remarks);
    if (chips.includes(color)) throw new Error(`颜色「${color}」未移除：规格值为 ${chips.join('/')}`);
  };

  // 页面颜色集合对齐 JOB.colors：多的删、缺的按色系分组补，最后回读确认。
  const syncColors = async () => {
    const rb = await readback();
    const sizeSet = new Set([...JOB.skus.map((s) => s.size), ...rb.skus.map((s) => s.size)]);
    const have = Object.keys(rb.spec_remarks).filter((k) => !sizeSet.has(k));
    for (const color of have.filter((c) => !JOB.colors.includes(c))) await removeColor(color);
    const now = Object.keys((await readback()).spec_remarks).filter((k) => !sizeSet.has(k));
    const missing = JOB.colors.filter((c) => !now.includes(c));
    const byGroup = {};
    for (const color of missing) (byGroup[JOB.color_groups[color] || ''] ||= []).push(color);
    const custom = new Set(JOB.custom_colors || []);
    for (const [group, values] of Object.entries(byGroup)) {
      const creatable = values.some((v) => custom.has(v));
      await cascader(JOB.spec_dims.color, values, group, now[0] || '', creatable);
    }
    const after = Object.keys((await readback()).spec_remarks).filter((k) => !sizeSet.has(k));
    const absent = JOB.colors.filter((c) => !after.includes(c));
    if (absent.length) throw new Error(`颜色未落库：${absent.join('/')}`);
    if (after.some((c) => !JOB.colors.includes(c))) throw new Error(`页面存在多余颜色：${after.join('/')}`);
  };

  // 2026-12-04 拆分：规格值、排序、备注各自独立 step。老代码把三者塞进一个 fillSpecs，
  // 任何一步抛错都会让后面的排序和备注一起丢（实测：尺码落了、顺序和备注全空）。
  const fillSpecValues = async () => {
    await syncColors();
    const rb = await readback();
    const sizes = rb.skus.map((s) => s.size);
    const wantedSizes = [...new Set(JOB.skus.map((s) => s.size))];
    const missing = wantedSizes.filter((s) => !sizes.includes(s));
    if (missing.length) await cascader(JOB.spec_dims.size, missing, '中国码');
  };

  const fillSpecRemarks = async () => {
    for (const [size, text] of Object.entries(JOB.size_remarks || {})) {
      const box = field('商品规格').locator('div[class*="style_skuValue__"]')
        .filter({ has: p.locator('.ecom-g-cascader-picker-label', { hasText: new RegExp(`^${escRe(size)}$`) }) })
        .locator('input[placeholder="备注"]');
      if (!(await box.count())) throw new Error(`规格行「${size}」没有备注输入框`);
      if ((await box.inputValue(quick)) !== text) {
        await box.fill(text, quick);
        await box.press('Tab');
      }
    }
  };

  // The platform keeps its own chip order: drag them into the Base/ERP order (JOB order, smallest first).
  // 按规格 chip 的顺序读，不按 SKU 行：多色时同一尺码会出现多次（每色一行），行序会一直判不等。
  const sortSizes = async (want) => {
    const order = async () => Object.keys((await readback()).spec_remarks).filter((k) => want.includes(k));
    if ((await order()).join() === want.join()) return;
    // 2026-12-03 实测：颜色、尺码各有一个「自定义排序」，带 data-kora 的是可点的那个容器
    // （颜色那个带 style_disabled）；点文本节点不触发，必须点这个 div 并派发 pointer 序列。
    const openSort = () => p.evaluate(() => {
      const el = [...document.querySelectorAll('[data-kora="自定义排序"]')]
        .filter((e) => !/disabled/.test(e.className) && e.getBoundingClientRect().width > 0).pop();
      if (!el) return;
      const o = { bubbles: true, cancelable: true, view: window };
      el.dispatchEvent(new PointerEvent('pointerdown', o));
      el.dispatchEvent(new MouseEvent('mousedown', o));
      el.dispatchEvent(new PointerEvent('pointerup', o));
      el.dispatchEvent(new MouseEvent('mouseup', o));
      el.dispatchEvent(new MouseEvent('click', o));
    });
    // 2026-12-03 实测：`.ecom-g-modal-root:visible` 在弹窗已打开时仍匹配不到（root 实测 rect 为 0），
    // 会导致 items 为空、boundingBox 等满 30 秒超时。改按弹窗内唯一文案定位，不用 :visible。
    const dlg = p.locator('.ecom-g-modal-root, .ecom-g-modal').filter({ hasText: '请拖动规格值进行排序' }).last();
    // 排序项是横向排列的 div（ul[class*=sortGround] > div），按 DOM 取，别用文本定位（会命中说明文字）。
    const items = dlg.locator('ul[class*="sortGround"] > div');
    // 2026-12-04 实测：点了「自定义排序」但弹窗没出来（上一层的级联/遮罩没收干净）时会静默失败，
    // 直接抛错会让整个排序步骤跳过。重开一次再判，仍没有才报错。
    await openSort();
    await pause(800);
    if (!(await items.count())) {
      await unstick();
      await openSort();
      await pause(1200);
    }
    if (!(await items.count())) throw new Error('尺码排序弹窗未打开');
    // 2026-12-03 第九轮实测：一趟 i=0..n 的拖拽会互相打乱（XS 从第 4 位拖到第 1 位，实际落在第 3 位），
    // 而且拖完不复查。改成「每次只修第一处不一致，拖完重新读，最多 3×n 次」，拖不到位就重来。
    for (let guard = 0; guard < want.length * 3; guard++) {
      const names = (await items.allInnerTexts()).map((t) => t.trim());
      if (names.join() === want.join()) break;
      const i = names.findIndex((n, idx) => n !== want[idx]);
      const from = names.indexOf(want[i]);
      if (i < 0 || from < 0) break;
      const a = await items.nth(from).boundingBox();
      const b = await items.nth(i).boundingBox();
      if (!a || !b) break;
      // 拖拽必须慢：快速 move+up 时平台不触发排序（2026-12-02 实测）；2026-12-03 复测 30 步 ×25ms 生效。
      await p.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
      await p.mouse.down();
      await pause(200);
      const steps = 30;
      const targetX = b.x + 6;
      for (let k = 1; k <= steps; k++) {
        await p.mouse.move(a.x + a.width / 2 + ((targetX - (a.x + a.width / 2)) * k) / steps, a.y + a.height / 2);
        await p.waitForTimeout(25);
      }
      await pause(400);
      await p.mouse.up();
      await pause(600);
    }
    // 确定按钮是 button.ecom-g-btn-primary（getByRole 命不中，直接按 class 取）。
    await dlg.locator('button.ecom-g-btn-primary').first().evaluate((n) => {
      const o = { bubbles: true, cancelable: true, view: window };
      n.dispatchEvent(new PointerEvent('pointerdown', o));
      n.dispatchEvent(new MouseEvent('mousedown', o));
      n.dispatchEvent(new PointerEvent('pointerup', o));
      n.dispatchEvent(new MouseEvent('mouseup', o));
      n.dispatchEvent(new MouseEvent('click', o));
    });
    await pause(1200);
    // 点确定后弹窗常停在 zoom-leave 首帧、仍以整屏遮罩挡住页面：强制移除残留根节点。
    await p.evaluate(() => {
      [...document.querySelectorAll('.ecom-g-modal-root')]
        .filter((r) => /请拖动规格值进行排序/.test(r.innerText || ''))
        .forEach((r) => { r.style.display = 'none'; });
    });
    if ((await order()).join() !== want.join()) throw new Error(`尺码顺序仍为 ${(await order()).join('/')}`);
  };

  const fillSkus = async () => {
    const rows = p.locator('tr').filter({ has: p.locator('input[placeholder="请输入erp编码"]') });
    for (let i = 0; i < (await rows.count()); i++) {
      const row = rows.nth(i);
      const cells = [
        (await row.locator('td').nth(0).innerText(quick)).trim(),
        (await row.locator('td').nth(1).innerText(quick)).trim(),
      ];
      const strip = (t) => t.replace(/（.*）$/, ''); // a filled 备注 shows as "XS（80-95斤 …）"
      const spec = JOB.colors.includes(cells[0])
        ? { color: cells[0], size: strip(cells[1]) }
        : { color: JOB.colors.length === 1 ? JOB.colors[0] : '', size: strip(cells[0]) };
      const sku = JOB.skus.find((s) => s.color === spec.color && s.size === spec.size);
      if (!sku) continue; // reported by compare as an extra combination
      const targets_ = [
        [row.locator('input:not([type=radio]):not([type=checkbox])').first(), sku.price],
        [row.locator('input[placeholder="请输入库存"]'), sku.stock],
        [row.locator('input[placeholder="请输入erp编码"]'), sku.code],
      ];
      for (const [input, value] of targets_) {
        // 库存 0 是合法值：必须严格判空，用 !value 会让 0 被跳过，页面残留的旧值（如 1）就留下来了
        if (value === '' || value === null || value === undefined) continue;
        if (!(await input.count()) || !(await input.isEditable())) continue;
        const text = String(value);
        if ((await input.inputValue(quick)) !== text) await input.fill(text, quick);
      }
    }
  };

  // Size chart inputs sit under aria-disabled ancestors: focus the element and type with the keyboard.
  const typeInto = async (input, value) => {
    if ((await input.inputValue(quick)) === value) return;
    await (await input.elementHandle(quick)).evaluate((e) => { e.focus(); e.select(); });
    if (value) await p.keyboard.type(value, { delay: 30 });
    else await p.keyboard.press('Backspace');
    await p.keyboard.press('Tab');
    await pause(120); // 逐格提交；连续写多格会丢值
    if ((await input.inputValue(quick)) === value) return;
    // 2026-12-03 实测：尺码名单元格对 JS focus+select 不敏感（X→XS 静默没写进去），
    // 必须按坐标真实点击再打一次；仍写不进就抛错，别让后面的删除/排序连带失败。
    const box = await input.boundingBox();
    if (box) {
      await p.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
      await p.keyboard.press('Control+A');
      if (value) await p.keyboard.type(value, { delay: 30 });
      else await p.keyboard.press('Backspace');
      await p.keyboard.press('Tab');
      await pause(200);
    }
    if ((await input.inputValue(quick)) !== value) throw new Error(`单元格写入失败：期望「${value}」实际「${await input.inputValue(quick)}」`);
  };

  const fillSizeChart = async () => {
    // 2026-12-02 新 UI: 尺码表是页签里的普通 table，没有 attr-field-id。
    await unstick();
    const tab = p.locator('[role="tab"]').filter({ hasText: /^尺码表$/ }).first();
    if (await tab.count()) await jsClick(tab).catch(() => {});
    const chart = p.locator('table').filter({ hasText: '身高(cm)' }).first();
    // 非当前页签时表格 display:none，rect 为 0：先滚进来并等它真的有布局。
    await chart.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await pause(800);
    const box = await chart.boundingBox();
    if (!box || !box.width) throw new Error('尺码表未渲染（页签未切换）');
    for (const title of ['身高(cm)', '体重(斤)']) { // interval toggle for the two sourced columns
      const cb = chart.locator('th').filter({ hasText: title }).locator('input[type=checkbox]');
      if ((await cb.count()) && !(await cb.isChecked())) await jsClick(cb);
      await pause();
    }
    const rowNames = () => chart.locator('tbody tr').evaluateAll((trs) => trs.map((tr) =>
      tr.children[0]?.querySelector('input')?.value || tr.children[0]?.innerText.trim()));
    const deleteRow = async (idx) => {
      // 2026-12-03 实测：这里的按钮也只认 pointer 事件序列，单个 click() 无反应。
      await chart.locator('tbody tr').nth(idx).getByText('删除', { exact: true })
        .evaluate((n) => {
          const b = n.closest('button') || n;
          const o = { bubbles: true, cancelable: true, view: window };
          b.dispatchEvent(new PointerEvent('pointerdown', o));
          b.dispatchEvent(new MouseEvent('mousedown', o));
          b.dispatchEvent(new PointerEvent('pointerup', o));
          b.dispatchEvent(new MouseEvent('mouseup', o));
          b.dispatchEvent(new MouseEvent('click', o));
        });
      await pause(600);
    };
    const order = Object.keys(JOB.size_rows);
    // AI 预填会补出重复行（2026-12-03 实测出现两行 XS）：同名只留第一行。
    for (let guard = 0; guard < 10; guard++) {
      const names = await rowNames();
      const dup = names.findIndex((n, i) => n && names.indexOf(n) !== i);
      if (dup < 0) break;
      await deleteRow(dup);
    }
    // 新增行的尺码名常被截断（XS→X）：按前缀补全一次；改名被拦下就删掉截断行，交给下面「添加行」重建。
    for (const size of order) {
      const names = (await rowNames()).filter(Boolean);
      if (names.includes(size)) continue;
      const near = names.find((n) => size.startsWith(n) && n.length < size.length);
      if (!near) continue;
      try {
        await typeInto(
          chart.locator('tbody tr').nth((await rowNames()).indexOf(near)).locator('td').first().locator('input').first(), size);
      } catch (e) {
        // 改名写不进去就删掉截断行，交给下面「添加行」重建（2026-12-03 实测 X→XS 两次都写失败）。
      }
      await pause(400);
      if (!(await rowNames()).includes(size)) {
        const still = (await rowNames()).indexOf(near);
        if (still >= 0) await deleteRow(still);
      }
    }
    // 仍不属于本次尺码的非空行（如 AI 补的 2XL）删掉。
    for (let guard = 0; guard < 10; guard++) {
      const names = await rowNames();
      const extra = names.findIndex((n) => n && !order.includes(n));
      if (extra < 0) break;
      await deleteRow(extra);
    }
    for (const [size, values] of Object.entries(JOB.size_rows)) {
      if (!(size in (await readback()).size_rows)) {
        // 添加行在表格外且被 aria-disabled 祖先挡住：Playwright click 报 element is not enabled，改 JS click。
        await p.evaluate(() => {
          const nodes = [...document.querySelectorAll('button, [role="button"], div, span')]
            .filter((e) => e.offsetParent && e.innerText && e.innerText.trim() === '添加行');
          const el = nodes[nodes.length - 1];
          if (!el) return;
          const o = { bubbles: true, cancelable: true, view: window };
          el.dispatchEvent(new PointerEvent('pointerdown', o));
          el.dispatchEvent(new MouseEvent('mousedown', o));
          el.dispatchEvent(new PointerEvent('pointerup', o));
          el.dispatchEvent(new MouseEvent('mouseup', o));
          el.dispatchEvent(new MouseEvent('click', o));
        });
        await pause(600);
        await typeInto(chart.locator('tbody tr').last().locator('td').first().locator('input').first(), size);
      }
      const names = await rowNames();
      const cells = chart.locator('tbody tr').nth(names.indexOf(size)).locator('td');
      const count = (await cells.count()) - 2; // minus name and action columns
      for (let c = 0; c < count; c++) {
        const inputs = cells.nth(c + 1).locator('input:not([type=checkbox])');
        const parts = (values[c] || '').split('~'); // no source -> clear the AI suggestion
        for (let k = 0; k < (await inputs.count()); k++) await typeInto(inputs.nth(k), parts[k] || '');
      }
    }
    // The platform keeps its own row order (new rows go last): move rows up into JOB order (XS first).
    for (let i = 0; i < order.length; i++) {
      for (let guard = 0; guard < 20; guard++) {
        const names = (await rowNames()).filter(Boolean); // drops the hidden measure row
        const at = names.indexOf(order[i]);
        if (at <= i) break;
        const row = chart.locator('tbody tr').nth((await rowNames()).indexOf(order[i]));
        await jsClick(row.getByText('上移', { exact: true }));
        await pause();
      }
    }
    const final = (await rowNames()).filter((n) => order.includes(n));
    if (final.join() !== order.join()) throw new Error(`尺码表顺序仍为 ${final.join('/')}`);
    await unstick();
  };

  if (JOB.material.length) await step('面料材质', fillMaterial);
  for (const f of JOB.fields) await step(f.label, () => fillField(f));
  await step('商品规格', fillSpecValues);
  await step('规格排序', () => sortSizes([...new Set(JOB.skus.map((s) => s.size))]));
  await step('规格备注', fillSpecRemarks);
  await step('价格与库存', fillSkus);
  await step('尺码表', fillSizeChart);
  if (JOB.shipping) {
    await step('现货发货时间', () => jsClick(field('现货发货时间').getByText(JOB.shipping, { exact: true })));
  }
  if (JOB.fulfillment) { // 库存扣减方式 + 初始上架状态（只存草稿，不发布）
    const { stock_count = '付款减库存', status = '下架' } = JOB.fulfillment;
    await unstick(); // 图片上传残留的素材抽屉遮罩会挡住底部 radio
    await step('订单库存计数', () => jsClick(field('订单库存计数').getByText(stock_count, { exact: true })));
    await step('商品状态', () => jsClick(field('商品状态').getByText(status, { exact: true })));
  }
  // Last: linked fields can re-run AI prefill after material, brand or code changes.
  for (const label of JOB.clear) await step(label, () => clearField(label));
  await pause(1500); // AI 预填会在后续交互后再跑一遍：清空后隔 1.5s 复查一次
  for (const label of JOB.clear) await step(label, () => clearField(label));
  // 2026-12-03 实测：AI 预填不只补空字段，还会改写已填好的值（风格「休闲风」→「可爱风」）。
  // 清空之后把非文本字段整体再核一遍，不一致就重填并回读；仍不一致由 fillField 抛错记进 failed。
  for (const f of JOB.fields) {
    if (f.kind === 'text') continue;
    if (!same(await selected(f.label), f.values)) await step(`${f.label}(复填)`, () => fillField(f));
  }
  // 需要新建选项的字段再补一次：此时 AI 预填已跑完，列表通常也加载齐了。
  for (const f of JOB.fields.filter((x) => x.create)) {
    if (same(await selected(f.label), f.values)) continue;
    await step(`${f.label}(新建补填)`, () => fillField(f));
  }
  // AI 预填事后把值补对了的字段不算失败（2026-12-03 第八轮适用年龄就是这样过关的）。
  for (let i = failed.length - 1; i >= 0; i--) {
    const hit = JOB.fields.find((x) => x.label === failed[i].field || `${x.label}(复填)` === failed[i].field);
    if (!hit || hit.kind === 'text') continue;
    if (same(await selected(hit.label), hit.values)) failed.splice(i, 1);
  }
  await unstick();

  return { failed, uncleared, readback: await readback(), seconds: (Date.now() - started) / 1000 };
}
