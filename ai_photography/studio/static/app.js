const studio = {
  state: null,
  selectedNodeId: null,
  activeSubstyleId: null,
  nodeParams: {},
  previewTimer: null,
  previewPayload: null,
  drawing: false,
  strokePoints: [],
  fileName: '',
};

const $ = (id) => document.getElementById(id);

function setStatus(message, isError = false) {
  const el = $('status');
  el.textContent = message;
  el.classList.toggle('error', isError);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const text = await response.text();
  let payload;
  try {
    payload = text ? JSON.parse(text) : {};
  } catch (error) {
    throw new Error(`服务器返回非 JSON 内容：${text.slice(0, 120)}`);
  }
  if (!response.ok || payload.ok === false) {
    throw new Error(payload.error || `请求失败（HTTP ${response.status}）`);
  }
  return payload;
}

async function runAction(description, fn) {
  setStatus(`${description}…`);
  try {
    const result = await fn();
    return result;
  } catch (error) {
    setStatus(error.message, true);
    return null;
  }
}

function formatNumber(value, digits = 3) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return Number(value).toFixed(digits);
}

function renderImageInfo() {
  if (!studio.state || !studio.state.loaded) {
    $('imageInfo').textContent = '未加载照片';
    $('emptyCanvas').style.display = 'flex';
    $('beforeImg').removeAttribute('src');
    $('afterImg').removeAttribute('src');
    $('maskOverlayImg').removeAttribute('src');
    return;
  }
  const original = studio.state.original;
  const preview = studio.state.preview;
  $('imageInfo').textContent =
    `${original.source_name || '本地图片'} · ${original.width}×${original.height} · ` +
    `预览代理 ${preview.width}×${preview.height}（长边 ≤ ${preview.max_edge}px）`;
  $('emptyCanvas').style.display = 'none';
  $('beforeImg').src = preview.original_data_url;
  $('afterImg').src = preview.data_url;
  updateCompareClip();
}

function updateCompareClip() {
  const value = Number($('compareRange').value);
  $('compareValue').textContent = `${value}%`;
  $('compareHandle').style.left = `${value}%`;
  $('afterImg').style.clipPath = `inset(0 0 0 ${value}%)`;
}

function renderSubstyles() {
  const list = $('substyleList');
  list.innerHTML = '';
  if (!studio.state) return;
  for (const spec of studio.state.substyles || []) {
    const button = document.createElement('button');
    button.className = 'chip';
    button.textContent = spec.display_name;
    button.title = `${spec.id}：${spec.summary || ''}`;
    if (studio.activeSubstyleId === spec.id) button.classList.add('selected');
    button.addEventListener('click', () => {
      studio.activeSubstyleId = spec.id;
      renderSubstyles();
    });
    list.appendChild(button);
  }
  if (!studio.activeSubstyleId && studio.state.substyles && studio.state.substyles.length) {
    studio.activeSubstyleId = studio.state.substyles[0].id;
    renderSubstyles();
  }
}

function renderLooks() {
  const select = $('lookSelect');
  const current = select.value;
  select.innerHTML = '';
  for (const preset of studio.state?.looks || []) {
    const option = document.createElement('option');
    option.value = preset.name;
    option.textContent = `${preset.name} · ${preset.display_name}`;
    select.appendChild(option);
  }
  if (current) select.value = current;
}

function renderOperations() {
  const select = $('addNodeType');
  const current = select.value;
  select.innerHTML = '';
  const operations = studio.state?.operations || [];
  for (const op of operations) {
    const option = document.createElement('option');
    option.value = op.type_name;
    option.textContent = `${op.display_name || op.type_name} (${op.type_name})`;
    select.appendChild(option);
  }
  if (current) select.value = current;
}

function renderCalibrations() {
  const select = $('checkSubstyleSelect');
  const current = select.value;
  select.innerHTML = '';
  const cals = studio.state?.calibrations || {};
  const keys = Object.keys(cals);
  for (const key of keys) {
    const option = document.createElement('option');
    option.value = key;
    option.textContent = `${key}（${cals[key].source_count} 张参考 · ${cals[key].coverage}）`;
    select.appendChild(option);
  }
  if (current && keys.includes(current)) select.value = current;
  else if (studio.state?.current_substyle_id && keys.includes(studio.state.current_substyle_id)) {
    select.value = studio.state.current_substyle_id;
  }
  $('calibrationHint').textContent = keys.length
    ? `已加载校准：${keys.join('、')}（本地参考集观测包络，不是审美评分）`
    : '尚未加载本地校准 JSON（不会伪造校准数据）';
}

function buildNodeCard(node) {
  const card = document.createElement('div');
  card.className = 'node-card';
  if (studio.selectedNodeId === node.id) card.classList.add('selected');
  card.addEventListener('click', (event) => {
    if (event.target.closest('input,button,select,label')) return;
    studio.selectedNodeId = node.id;
    renderNodes();
    refreshOverlay();
  });

  const head = document.createElement('div');
  head.className = 'node-head';
  const title = document.createElement('span');
  title.className = 'node-title';
  title.textContent = node.display_name || node.type;
  const controls = document.createElement('span');
  const enabled = document.createElement('input');
  enabled.type = 'checkbox';
  enabled.checked = node.enabled;
  enabled.title = '启用 / 停用';
  enabled.addEventListener('change', async () => {
    const result = await runAction('切换节点启停', () =>
      api('/api/node/enable', {
        method: 'POST',
        body: JSON.stringify({ node_id: node.id, enabled: enabled.checked }),
      })
    );
    if (result) renderState(result.state);
  });
  const remove = document.createElement('button');
  remove.textContent = '删除';
  remove.addEventListener('click', async () => {
    const result = await runAction('删除节点', () =>
      api('/api/node/delete', {
        method: 'POST',
        body: JSON.stringify({ node_id: node.id }),
      })
    );
    if (result) renderState(result.state);
  });
  controls.appendChild(enabled);
  controls.appendChild(remove);
  head.appendChild(title);
  head.appendChild(controls);
  card.appendChild(head);

  if (node.mask) {
    const badge = document.createElement('div');
    badge.className = 'mask-badge';
    badge.textContent = `蒙版：${node.mask.name || '未命名'} · 覆盖 ${(node.mask.coverage * 100).toFixed(1)}%`;
    card.appendChild(badge);
  }

  studio.nodeParams[node.id] = { ...node.params };
  const properties = node.edit_schema?.properties || {};
  for (const [paramName, schema] of Object.entries(properties)) {
    if (schema.type !== 'number' && schema.type !== 'integer') continue;
    const min = schema.minimum ?? (schema.exclusiveMinimum !== undefined ? schema.exclusiveMinimum : 0);
    const max = schema.maximum ?? (schema.exclusiveMaximum !== undefined ? schema.exclusiveMaximum : 1);
    const wrapper = document.createElement('div');
    wrapper.className = 'node-slider';
    const label = document.createElement('label');
    const name = document.createElement('span');
    name.textContent = paramName;
    name.style.minWidth = '110px';
    const range = document.createElement('input');
    range.type = 'range';
    range.min = min;
    range.max = max;
    range.step = schema.type === 'integer' ? 1 : Math.max((max - min) / 200, 0.001);
    const currentValue = studio.nodeParams[node.id][paramName] ?? schema.default ?? 0;
    range.value = currentValue;
    const valueLabel = document.createElement('span');
    valueLabel.className = 'val';
    valueLabel.textContent = formatNumber(Number(currentValue), 3);
    range.addEventListener('input', () => {
      const value = Number(range.value);
      studio.nodeParams[node.id][paramName] = value;
      valueLabel.textContent = formatNumber(value, 3);
      schedulePreview(node.id);
    });
    range.addEventListener('change', async () => {
      const value = Number(range.value);
      studio.nodeParams[node.id][paramName] = value;
      await commitNode(node.id);
    });
    label.appendChild(name);
    label.appendChild(range);
    label.appendChild(valueLabel);
    wrapper.appendChild(label);
    card.appendChild(wrapper);
  }
  return card;
}

function renderNodes() {
  const list = $('nodeList');
  list.innerHTML = '';
  if (!studio.state?.loaded) {
    $('undoBtn').disabled = true;
    $('redoBtn').disabled = true;
    return;
  }
  if (studio.state.nodes.length && !studio.state.nodes.some((n) => n.id === studio.selectedNodeId)) {
    studio.selectedNodeId = studio.state.nodes[0].id;
  }
  for (const node of studio.state.nodes) list.appendChild(buildNodeCard(node));
  $('undoBtn').disabled = !studio.state.history.can_undo;
  $('redoBtn').disabled = !studio.state.history.can_redo;
}

function schedulePreview(nodeId) {
  studio.previewPayload = { node_id: nodeId, params: { ...studio.nodeParams[nodeId] } };
  if (studio.previewTimer) clearTimeout(studio.previewTimer);
  studio.previewTimer = setTimeout(async () => {
    const payload = studio.previewPayload;
    if (!payload) return;
    try {
      const data = await api('/api/preview', {
        method: 'POST',
        body: JSON.stringify({ node_id: payload.node_id, params: payload.params }),
      });
      if (studio.previewPayload !== payload) return;
      if (data.preview) $('afterImg').src = data.preview.data_url;
      renderProfile(data.profile, data.summary);
      renderCheck(data.check);
      setStatus(`实时预览 ${studio.state.preview.width}×${studio.state.preview.height}（未写历史 / 审计）`);
    } catch (error) {
      setStatus(error.message, true);
    }
  }, 70);
}

async function commitNode(nodeId) {
  if (studio.previewTimer) clearTimeout(studio.previewTimer);
  const payload = { node_id: nodeId, params: { ...studio.nodeParams[nodeId] } };
  const result = await runAction('提交节点参数', () =>
    api('/api/commit', { method: 'POST', body: JSON.stringify(payload) })
  );
  if (result) {
    renderState(result.state);
    setStatus(`已提交一次历史与审计（节点 ${nodeId}）`);
  }
}

function renderProfile(profile, summary) {
  const container = $('profileSummary');
  container.innerHTML = '';
  if (!profile || !summary) {
    container.textContent = '尚无度量';
    return;
  }
  const rows = [
    ['平均亮度', formatNumber(summary['tone.mean_luminance'])],
    ['P05 / P95', `${formatNumber(summary['tone.luminance_p05'])} / ${formatNumber(summary['tone.luminance_p95'])}`],
    ['死黑占比', formatNumber(summary['tone.deep_shadow_fraction'])],
    ['暗部 / 高光', `${formatNumber(summary['tone.shadow_fraction'])} / ${formatNumber(summary['tone.highlight_fraction'])}`],
    ['细细节能量', formatNumber(summary['clarity.detail_energy_fine'], 5)],
    ['中央/外围', formatNumber(summary['clarity.center_periphery_detail_ratio'])],
    ['平均彩度', formatNumber(summary['color.mean_chroma'])],
    ['黑白', String(summary['color.monochrome'])],
    ['暖 / 冷面积', `${formatNumber(summary['color.warm_area_fraction'])} / ${formatNumber(summary['color.cool_area_fraction'])}`],
    ['冷暖平衡', formatNumber(summary['color.warm_cool_balance'])],
  ];
  for (const [key, value] of rows) {
    const div = document.createElement('div');
    div.innerHTML = `<span class="k">${key}</span><span>${value}</span>`;
    container.appendChild(div);
  }
}

function renderCheck(check) {
  const panel = $('checkPanel');
  panel.innerHTML = '';
  if (!check) {
    panel.textContent = '尚未加载对应子风格的本地校准 JSON；可加载后运行双层软 IQR 检查。';
    return;
  }
  const overall = document.createElement('div');
  overall.innerHTML =
    `<strong>${check.display_name || check.substyle_id}</strong> · 状态 <strong>${check.status}</strong>` +
    ` · deviation_score ${formatNumber(check.deviation_score)}`;
  panel.appendChild(overall);
  const tiers = check.tiers || {};
  for (const [key, label] of [
    ['scene_admission', '① 场景准入'],
    ['adjustable_targets', '② 后期可调目标'],
  ]) {
    const tier = tiers[key];
    if (!tier) continue;
    const box = document.createElement('div');
    box.className = 'tier-box';
    const counts = tier.counts || {};
    const total = counts.total || 0;
    const passPercent = total ? (counts.pass / total) * 100 : 0;
    const deviation = tier.mean_deviation_score;
    const barClass = tier.status === 'pass' ? '' : tier.status === 'fail' ? 'bad' : 'warn';
    box.innerHTML =
      `<div class="tier-title"><span>${label}</span><span>${tier.status} · ${counts.pass || 0}/${total}</span></div>` +
      `<div class="bar ${barClass}"><span style="width:${passPercent.toFixed(1)}%"></span></div>` +
      `<div class="hint">pass ${counts.pass || 0} / fail ${counts.fail || 0} / unknown ${counts.unknown || 0} · ` +
      `层内 deviation ${formatNumber(deviation)} · 核心 IQR ${tier.soft_counts?.core_iqr || 0} 项</div>`;
    panel.appendChild(box);
  }
  const calibration = check.calibration || {};
  const note = document.createElement('div');
  note.className = 'hint';
  note.textContent = `参考样本 ${calibration.source_count || 0} 张 · 覆盖率 ${calibration.coverage || '—'} · ` +
    '检查是统计代理，不是审美评分，也不能证明像某位摄影师。';
  panel.appendChild(note);
}

function renderCandidates() {
  const list = $('candidateList');
  list.innerHTML = '';
  for (const candidate of studio.state?.candidates || []) {
    const card = document.createElement('div');
    card.className = 'candidate-card';
    const img = document.createElement('img');
    img.src = candidate.preview;
    img.alt = candidate.name;
    card.appendChild(img);
    const title = document.createElement('div');
    title.textContent = `${candidate.name}${candidate.substyle_id ? ` · ${candidate.substyle_id}` : ''}`;
    card.appendChild(title);
    const stars = document.createElement('div');
    stars.className = 'stars';
    for (let value = 1; value <= 5; value += 1) {
      const button = document.createElement('button');
      button.textContent = '★';
      if (candidate.rating === value) button.classList.add('active');
      button.addEventListener('click', async () => {
        const result = await runAction('保存候选评分', () =>
          api('/api/candidate/rate', {
            method: 'POST',
            body: JSON.stringify({ candidate_id: candidate.candidate_id, rating: value }),
          })
        );
        if (result) renderState(result.state);
      });
      stars.appendChild(button);
    }
    card.appendChild(stars);
    const rankRow = document.createElement('div');
    rankRow.className = 'row';
    const rankInput = document.createElement('input');
    rankInput.type = 'number';
    rankInput.min = '1';
    rankInput.style.width = '56px';
    rankInput.value = candidate.rank ?? '';
    rankInput.placeholder = '名次';
    const rankButton = document.createElement('button');
    rankButton.textContent = '保存名次';
    rankButton.addEventListener('click', async () => {
      const result = await runAction('保存候选名次', () =>
        api('/api/candidate/rank', {
          method: 'POST',
          body: JSON.stringify({
            candidate_id: candidate.candidate_id,
            rank: Number(rankInput.value),
          }),
        })
      );
      if (result) renderState(result.state);
    });
    const remove = document.createElement('button');
    remove.textContent = '移除';
    remove.addEventListener('click', async () => {
      const result = await runAction('移除候选', () =>
        api('/api/candidate/delete', {
          method: 'POST',
          body: JSON.stringify({ candidate_id: candidate.candidate_id }),
        })
      );
      if (result) renderState(result.state);
    });
    rankRow.appendChild(rankInput);
    rankRow.appendChild(rankButton);
    rankRow.appendChild(remove);
    card.appendChild(rankRow);
    list.appendChild(card);
  }
}

async function refreshOverlay() {
  if (!studio.state?.loaded) return;
  const targetParam = $('maskTarget').value;
  let query = '';
  if (targetParam === 'selected_node' && studio.selectedNodeId) {
    query = `node_id=${encodeURIComponent(studio.selectedNodeId)}`;
  } else {
    query = 'target=defined_region';
  }
  try {
    const data = await api(`/api/mask/overlay?${query}`);
    if (data.overlay) {
      $('maskOverlayImg').src = data.overlay;
      $('maskOverlayImg').style.display = $('overlayToggle').checked ? 'block' : 'none';
    } else {
      $('maskOverlayImg').removeAttribute('src');
    }
  } catch (error) {
    setStatus(error.message, true);
  }
}

function renderState(state) {
  studio.previewPayload = null;
  clearTimeout(studio.previewTimer);
  studio.state = state;
  renderImageInfo();
  renderSubstyles();
  renderLooks();
  renderOperations();
  renderCalibrations();
  if (state.loaded) {
    renderProfile(state.profile, state.summary);
    renderCheck(state.check);
    renderNodes();
  } else {
    renderProfile(null, null);
    renderCheck(null);
    renderNodes();
  }
  renderCandidates();
  renderQuick(state);
  refreshOverlay();
}

async function loadInitialState() {
  const state = await runAction('读取调色台状态', () => api('/api/state'));
  if (state) renderState(state);
  const projects = await runAction('读取工程列表', () => api('/api/projects'));
  if (projects) renderProjectList(projects.projects || []);
  if (state && projects) setStatus(state.loaded ? '继续本机当前会话' : '就绪');
}

function renderQuick(state) {
  const { loaded, original, history } = state;
  $('quickPhotoInfo').textContent = loaded
    ? `${original.source_name || studio.fileName || '当前照片'}　${original.width} × ${original.height}`
    : '还没有打开照片';
  $('quickMessage').textContent = loaded
    ? state.recommendation || '可以直接点“帮我优化”。'
    : '打开一张照片后再开始。';
  $('quickLimits').textContent = state.limits?.length
    ? `本次优化会记住：${state.limits.join('、')}。恢复原图可清除。` : '';
  $('quickUndo').disabled = !history?.can_undo;
  $('quickRedo').disabled = !history?.can_redo;
  document.querySelectorAll('#feedback button, #optimizeBtn, #saveCopyBtn, #holdOriginalBtn, #quickReset')
    .forEach(button => { button.disabled = !loaded; });
}

async function quickAction(label, fn) {
  const workspace = document.querySelector('.workspace');
  if (workspace.inert) return;
  workspace.inert = true;
  $('modeBtn').disabled = true;
  setStatus(`${label}…`);
  try {
    setStatus(await fn());
  } catch (error) {
    $('quickMessage').textContent = error.message;
    setStatus(error.message, true);
  } finally {
    workspace.inert = false;
    $('modeBtn').disabled = false;
  }
}

function optimize(text) {
  quickAction('正在试调', async () => {
    const result = await api('/api/optimize', { method: 'POST', body: JSON.stringify({ text }) });
    renderState(result.state);
    $('quickMessage').textContent = result.message;
    if (!result.clarify) $('requestText').value = '';
    return result.changed ? '已更新 · 可撤销' : '画面未变';
  });
}

function bindQuickEvents() {
  $('modeBtn').addEventListener('click', () => {
    const simple = document.body.classList.toggle('simple');
    $('modeBtn').textContent = simple ? '自己细调' : '返回简易模式';
    $('modeBtn').setAttribute('aria-pressed', String(!simple));
    if (simple && studio.state) {
      studio.previewPayload = null;
      clearTimeout(studio.previewTimer);
      renderImageInfo();
    }
    setStatus(simple ? '简易模式' : '自己细调');
  });
  for (const id of ['openPhotoBtn', 'emptyOpenBtn']) {
    $(id).addEventListener('click', () => $('filePicker').click());
  }
  $('filePicker').addEventListener('change', () => {
    const file = $('filePicker').files[0];
    if (!file) return;
    $('filePicker').value = '';
    quickAction('正在打开照片', async () => {
      if (file.size > 32 * 1024 * 1024) throw new Error('照片不能超过 32 MiB。');
      const state = await api('/api/upload', {
        method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file,
      });
      studio.fileName = file.name;
      $('requestText').value = '';
      renderState(state);
      return '照片已打开';
    });
  });
  $('requestForm').addEventListener('submit', event => {
    event.preventDefault();
    optimize($('requestText').value);
  });
  $('feedback').addEventListener('click', event => {
    if (event.target.tagName === 'BUTTON') {
      optimize([$('requestText').value.trim(), event.target.textContent].filter(Boolean).join('，'));
    }
  });
  for (const [id, action] of [['quickUndo', 'undo'], ['quickRedo', 'redo'], ['quickReset', 'reset']]) {
    $(id).addEventListener('click', () => quickAction($(id).textContent, async () => {
      const result = await api(`/api/${action}`, { method: 'POST', body: '{}' });
      renderState(result.state);
      return `已${$(id).textContent}`;
    }));
  }
  const hold = $('holdOriginalBtn');
  const showOriginal = enabled => $('canvasWrap').classList.toggle('original-only', enabled);
  hold.addEventListener('pointerdown', event => {
    hold.setPointerCapture(event.pointerId);
    showOriginal(true);
  });
  hold.addEventListener('keydown', event => {
    if (event.key === ' ' || event.key === 'Enter') showOriginal(true);
  });
  for (const event of ['pointerup', 'lostpointercapture', 'pointercancel', 'blur', 'keyup']) {
    hold.addEventListener(event, () => showOriginal(false));
  }
  window.addEventListener('blur', () => showOriginal(false));
  $('saveCopyBtn').addEventListener('click', () => quickAction('正在按原尺寸渲染', async () => {
    const response = await fetch('/api/download', { method: 'POST', body: '{}' });
    if (!response.ok) throw new Error((await response.json()).error || '另存失败');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(await response.blob());
    link.download = `成片-${Date.now()}.png`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    return '已开始下载原尺寸成片';
  }));
}

function renderProjectList(projects) {
  const select = $('projectSelect');
  select.innerHTML = '';
  for (const project of projects) {
    const option = document.createElement('option');
    option.value = project.id;
    option.textContent = `${project.name}（${project.source_width}×${project.source_height}）`;
    select.appendChild(option);
  }
  if (!projects.length) {
    const option = document.createElement('option');
    option.value = '';
    option.textContent = '暂无工程';
    select.appendChild(option);
  }
}

function bindEvents() {
  $('compareRange').addEventListener('input', updateCompareClip);
  $('overlayToggle').addEventListener('change', () => {
    $('maskOverlayImg').style.display = $('overlayToggle').checked ? 'block' : 'none';
  });
  $('overlayOpacity').addEventListener('input', () => {
    $('maskOverlayImg').style.opacity = $('overlayOpacity').value;
  });
  $('substyleStrength').addEventListener('input', () => {
    $('strengthValue').textContent = Number($('substyleStrength').value).toFixed(2);
  });
  $('lookStrength').addEventListener('input', () => {
    $('lookStrengthValue').textContent = Number($('lookStrength').value).toFixed(2);
  });
  $('brushRadius').addEventListener('input', () => {
    $('brushRadiusValue').textContent = Number($('brushRadius').value).toFixed(2);
  });
  $('maskTarget').addEventListener('change', refreshOverlay);

  $('loadImageBtn').addEventListener('click', async () => {
    const path = $('imagePath').value.trim();
    if (!path) return setStatus('请输入本地图片路径', true);
    const result = await runAction('加载本地图片', () =>
      api('/api/load', { method: 'POST', body: JSON.stringify({ path }) })
    );
    if (result) {
      $('requestText').value = '';
      renderState(result);
      setStatus('已加载本地图片（原图只读，使用 1024px 预览代理）');
    }
  });
  $('refreshProjectsBtn').addEventListener('click', async () => {
    const result = await runAction('刷新工程列表', () => api('/api/projects'));
    if (result) renderProjectList(result.projects || []);
  });
  $('loadProjectBtn').addEventListener('click', async () => {
    const projectId = $('projectSelect').value;
    if (!projectId) return setStatus('请选择工程', true);
    const result = await runAction('加载本地工程', () =>
      api('/api/project/load', { method: 'POST', body: JSON.stringify({ project_id: projectId }) })
    );
    if (result) {
      $('requestText').value = '';
      renderState(result);
      setStatus('已加载本地工程');
    }
  });
  $('saveProjectBtn').addEventListener('click', async () => {
    const name = $('projectName').value.trim() || '未命名工程';
    const result = await runAction('保存工程', () =>
      api('/api/project/save', { method: 'POST', body: JSON.stringify({ name }) })
    );
    if (result) {
      renderState(result.state);
      setStatus(`已保存工程：${result.project.id}`);
      const projects = await api('/api/projects');
      renderProjectList(projects.projects || []);
    }
  });
  $('applySubstyleBtn').addEventListener('click', async () => {
    if (!studio.activeSubstyleId) return setStatus('请先选择一个子风格', true);
    const result = await runAction('应用子风格', () =>
      api('/api/style', {
        method: 'POST',
        body: JSON.stringify({
          kind: 'substyle',
          substyle_id: studio.activeSubstyleId,
          strength: Number($('substyleStrength').value),
        }),
      })
    );
    if (result) {
      renderState(result.state);
      setStatus('已应用子风格（旧 style:* 基底已自动替换）');
    }
  });
  $('applyLookBtn').addEventListener('click', async () => {
    const result = await runAction('应用风格预设', () =>
      api('/api/style', {
        method: 'POST',
        body: JSON.stringify({
          kind: 'look',
          look: $('lookSelect').value,
          strength: Number($('lookStrength').value),
        }),
      })
    );
    if (result) {
      renderState(result.state);
      setStatus('已应用风格预设（旧 style:* 基底已自动替换）');
    }
  });
  $('applyAutoBtn').addEventListener('click', async () => {
    const result = await runAction('自动蒙版规划', () =>
      api('/api/style', {
        method: 'POST',
        body: JSON.stringify({
          kind: 'auto',
          monochrome: $('autoMonochrome').checked ? true : null,
          bw_filter: $('autoBwFilter').value,
        }),
      })
    );
    if (result) {
      renderState(result.state);
      setStatus('已应用自动蒙版计划');
    }
  });
  $('addNodeBtn').addEventListener('click', async () => {
    const typeName = $('addNodeType').value;
    if (!typeName) return;
    const result = await runAction('添加节点', () =>
      api('/api/node/add', { method: 'POST', body: JSON.stringify({ type: typeName, params: {} }) })
    );
    if (result) {
      studio.selectedNodeId = result.node_id;
      renderState(result.state);
      setStatus(`已添加节点 ${result.node_id}`);
    }
  });
  $('undoBtn').addEventListener('click', async () => {
    const result = await runAction('撤销', () => api('/api/undo', { method: 'POST', body: '{}' }));
    if (result) renderState(result.state);
  });
  $('redoBtn').addEventListener('click', async () => {
    const result = await runAction('重做', () => api('/api/redo', { method: 'POST', body: '{}' }));
    if (result) renderState(result.state);
  });
  $('resetBtn').addEventListener('click', async () => {
    const result = await runAction('恢复原图', () => api('/api/reset', { method: 'POST', body: '{}' }));
    if (result) renderState(result.state);
  });
  $('clearMaskBtn').addEventListener('click', async () => {
    const target = $('maskTarget').value;
    const body = target === 'selected_node'
      ? { node_id: studio.selectedNodeId }
      : { target: 'defined_region' };
    const result = await runAction('清除蒙版', () =>
      api('/api/mask/clear', { method: 'POST', body: JSON.stringify(body) })
    );
    if (result) renderState(result.state);
  });
  $('loadCalibrationBtn').addEventListener('click', async () => {
    const path = $('calibrationPath').value.trim();
    if (!path) return setStatus('请输入校准 JSON 路径', true);
    const result = await runAction('加载校准 JSON', () =>
      api('/api/calibration', { method: 'POST', body: JSON.stringify({ path }) })
    );
    if (result) {
      renderState(result.state);
      setStatus(`已加载 ${result.substyle_id} 校准 JSON（本地参考集观测包络）`);
    }
  });
  $('checkBtn').addEventListener('click', async () => {
    const substyleId = $('checkSubstyleSelect').value;
    if (!substyleId) return setStatus('请先加载校准 JSON', true);
    const result = await runAction('双层软 IQR 检查', () =>
      api('/api/check', { method: 'POST', body: JSON.stringify({ substyle_id: substyleId }) })
    );
    if (result) {
      renderProfile(result.profile, result.summary);
      renderCheck(result.check);
      setStatus(`检查完成：${result.check.status}，deviation_score ${formatNumber(result.check.deviation_score)}`);
    }
  });
  $('saveCandidateBtn').addEventListener('click', async () => {
    const result = await runAction('保存候选方案', () =>
      api('/api/candidate/save', {
        method: 'POST',
        body: JSON.stringify({ name: $('candidateName').value.trim() || null }),
      })
    );
    if (result) {
      renderState(result.state);
      setStatus(`已保存候选：${result.candidate.name}`);
    }
  });
  $('clearCandidatesBtn').addEventListener('click', async () => {
    const result = await runAction('清空候选', () =>
      api('/api/candidates/clear', { method: 'POST', body: '{}' })
    );
    if (result) renderState(result.state);
  });
  $('exportComparisonBtn').addEventListener('click', async () => {
    const result = await runAction('导出成对训练样本', () =>
      api('/api/comparison/export', {
        method: 'POST',
        body: JSON.stringify({ split: $('comparisonSplit').value }),
      })
    );
    if (result) {
      renderState(result.state);
      setStatus(`已导出对比组 ${result.comparison_group_id}（${result.samples.length} 条 TrainingSample 1.1）`);
    }
  });
  $('exportBtn').addEventListener('click', async () => {
    const [format, bitDepth] = $('exportFormat').value.split(':');
    let filename = $('exportFilename').value.trim();
    if (!filename) return setStatus('请输入导出文件名', true);
    if (!/\.[A-Za-z0-9]+$/.test(filename)) {
      const ext = format === 'jpg' ? '.jpg' : format === 'tiff' ? '.tiff' : '.png';
      filename += ext;
    }
    const result = await runAction('导出全尺寸成片', () =>
      api('/api/export', {
        method: 'POST',
        body: JSON.stringify({
          filename,
          format,
          bit_depth: Number(bitDepth),
          quality: Number($('exportQuality').value),
        }),
      })
    );
    if (result) {
      $('exportResult').textContent =
        `已导出：${result.path}（${result.width}×${result.height}，${result.bit_depth}-bit，${result.format}）`;
      setStatus('导出完成（全尺寸原图渲染，原图未被修改）');
    }
  });

  const wrap = $('canvasWrap');
  const relativePoint = (event) => {
    const rect = $('afterImg').getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (event.clientX - rect.left) / Math.max(1, rect.width)));
    const y = Math.min(1, Math.max(0, (event.clientY - rect.top) / Math.max(1, rect.height)));
    return [Number(x.toFixed(4)), Number(y.toFixed(4))];
  };
  wrap.addEventListener('pointerdown', (event) => {
    if (document.body.classList.contains('simple') || !studio.state?.loaded || !$('brushMode').checked) return;
    const rect = $('afterImg').getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) return;
    studio.drawing = true;
    studio.strokePoints = [relativePoint(event)];
    wrap.setPointerCapture(event.pointerId);
  });
  wrap.addEventListener('pointermove', (event) => {
    if (!studio.drawing) return;
    studio.strokePoints.push(relativePoint(event));
  });
  wrap.addEventListener('pointerup', async (event) => {
    if (!studio.drawing) return;
    studio.drawing = false;
    studio.strokePoints.push(relativePoint(event));
    const points = studio.strokePoints;
    studio.strokePoints = [];
    const target = $('maskTarget').value;
    const payload = {
      kind: 'brush',
      points,
      radius: Number($('brushRadius').value),
      feather: Number($('brushFeather').value),
      normalized: true,
      target: target === 'selected_node' ? 'node' : 'defined_region',
    };
    if (target === 'selected_node') {
      if (!studio.selectedNodeId) return setStatus('请先选择节点', true);
      payload.node_id = studio.selectedNodeId;
    }
    const result = await runAction('绘制归一化蒙版', () =>
      api('/api/mask', { method: 'POST', body: JSON.stringify(payload) })
    );
    if (result) {
      renderState(result.state);
      refreshOverlay();
      setStatus('蒙版已应用（归一化 [0,1] 坐标映射到全尺寸原图）');
    }
  });
}

window.addEventListener('DOMContentLoaded', () => {
  bindEvents();
  bindQuickEvents();
  updateCompareClip();
  loadInitialState().catch((error) => setStatus(error.message, true));
});
