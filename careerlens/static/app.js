'use strict';

const $ = id => document.getElementById(id);
const STORAGE_KEY = 'careerlens.confirmed-profile.v1';
const state = { mode: 'resume', profile: null, details: {}, aiAvailable: false, busy: false };
const list = text => [...new Set(String(text || '').split(/[,，、;；\n]+/).map(s => s.trim()).filter(Boolean))];
const fieldLabels = { skills: '技能', interests: '兴趣', target_roles: '目标方向', locations: '地点', availability: '时间安排' };

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

async function api(path, payload) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 65000);
  try {
    const response = await fetch(path, {
      method: payload === undefined ? 'GET' : 'POST',
      headers: payload === undefined ? {} : { 'Content-Type': 'application/json' },
      body: payload === undefined ? undefined : JSON.stringify(payload),
      signal: controller.signal,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '暂时无法完成，请稍后重试。');
    return result;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('处理超时，请重试或先手动填写。');
    if (error instanceof TypeError) throw new Error('无法连接本机服务，请确认 CareerLens 正在运行。');
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

function showError(message) {
  $('error').textContent = message;
  $('error').hidden = false;
  $('error').scrollIntoView({ behavior: 'smooth', block: 'center' });
}

function availability() {
  const manual = state.mode === 'manual';
  $('create-button').disabled = state.busy || (!manual && !state.aiAvailable);
  $('create-button').textContent = manual ? '整理我的画像' : '用 AI 整理画像';
  $('consent-row').hidden = manual;
  $('ai-notice').hidden = state.aiAvailable || manual;
}

async function task(message, callback) {
  if (state.busy) return;
  state.busy = true;
  $('error').hidden = true;
  $('busy-message').textContent = message;
  $('busy-message').hidden = false;
  document.querySelectorAll('button, input, textarea').forEach(x => { x.disabled = true; });
  try {
    await callback();
  } catch (error) {
    showError(error.message || '处理失败，请重试。');
  } finally {
    state.busy = false;
    $('busy-message').hidden = true;
    document.querySelectorAll('button, input, textarea').forEach(x => { x.disabled = false; });
    availability();
  }
}

function switchMode(mode) {
  state.mode = mode;
  for (const candidate of ['resume', 'introduction', 'manual']) {
    $(`${candidate}-input`).hidden = candidate !== mode;
    const button = document.querySelector(`[data-mode="${candidate}"]`);
    button.classList.toggle('selected', candidate === mode);
    button.setAttribute('aria-pressed', String(candidate === mode));
  }
  availability();
}

function showStep(step) {
  $('error').hidden = true;
  ['step-one', 'step-two', 'step-three'].forEach((id, index) => { $(id).hidden = step !== index + 1; });
  document.querySelectorAll('[data-step]').forEach(element => {
    const number = Number(element.dataset.step);
    element.classList.toggle('active', number === step);
    element.classList.toggle('done', number < step);
    if (number === step) element.setAttribute('aria-current', 'step');
    else element.removeAttribute('aria-current');
  });
  document.title = ['认识你', '确认画像', '准备就绪'][step - 1] + ' · CareerLens';
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function inputPreferences() {
  const preferences = {};
  const roles = list($('input-roles').value), locations = list($('input-locations').value);
  if (roles.length) preferences.target_roles = roles;
  if (locations.length) preferences.locations = locations;
  if ($('input-availability').value.trim()) preferences.availability = $('input-availability').value.trim();
  return preferences;
}

const detailDefinitions = {
  education: { title: '教育背景', add: '添加教育经历', fields: [
    ['institution', '学校', false], ['degree', '学位', false], ['field_of_study', '专业', false], ['graduation', '毕业时间', false],
  ] },
  projects: { title: '项目经历', add: '添加项目', fields: [
    ['title', '项目名称', false, true], ['description', '项目内容', true], ['skills', '用到的技能', false],
  ] },
  experience: { title: '工作与其他经历', add: '添加经历', fields: [
    ['organization', '组织或公司', false], ['title', '角色', false], ['description', '经历内容', true],
  ] },
};

function collectDetails() {
  const output = {};
  for (const key of Object.keys(detailDefinitions)) {
    output[key] = [...document.querySelectorAll(`[data-detail-section="${key}"] .detail-card`)].map(card => {
      const result = {};
      card.querySelectorAll('[data-detail-field]').forEach(input => {
        const field = input.dataset.detailField;
        const value = input.value.trim();
        result[field] = field === 'skills' ? list(value) : value || (['institution', 'degree', 'field_of_study', 'graduation', 'organization'].includes(field) ? null : '');
      });
      return result;
    }).filter(item => Object.values(item).some(value => Array.isArray(value) ? value.length : value));
  }
  return output;
}

function renderDetails() {
  $('detail-sections').replaceChildren();
  for (const [key, definition] of Object.entries(detailDefinitions)) {
    const section = node('section', undefined, 'detail-section');
    section.dataset.detailSection = key;
    const heading = node('div', undefined, 'detail-heading');
    heading.append(node('h4', definition.title));
    const addButton = node('button', definition.add, 'text-button');
    addButton.type = 'button';
    addButton.addEventListener('click', () => {
      state.details = collectDetails();
      state.details[key].push(Object.fromEntries(definition.fields.map(([field]) => [field, field === 'skills' ? [] : ''])));
      renderDetails();
      document.querySelector(`[data-detail-section="${key}"] .detail-card:last-child input`)?.focus();
    });
    heading.append(addButton);
    section.append(heading);
    const items = state.details[key] || [];
    if (!items.length) section.append(node('p', '暂未填写，可以稍后补充。', 'detail-empty'));
    items.forEach((item, index) => {
      const card = node('div', undefined, 'detail-card');
      for (const [field, labelText, multiline, required] of definition.fields) {
        const label = node('label', labelText);
        const input = node(multiline ? 'textarea' : 'input');
        input.dataset.detailField = field;
        input.value = Array.isArray(item[field]) ? item[field].join(', ') : item[field] || '';
        input.maxLength = multiline ? 3000 : (field === 'skills' ? 6000 : 200);
        if (multiline) input.rows = 2;
        if (required) input.required = true;
        label.append(input);
        card.append(label);
      }
      const remove = node('button', '移除这条经历', 'text-button muted');
      remove.type = 'button';
      remove.addEventListener('click', () => {
        // Read every card before removing, preserving other unsaved edits.
        const cards = [...section.querySelectorAll('.detail-card')];
        card.remove();
        state.details = collectDetails();
        if (cards.length === 1) state.details[key] = [];
        renderDetails();
      });
      card.append(remove);
      section.append(card);
    });
    $('detail-sections').append(section);
  }
}

function showReview(profile) {
  state.profile = structuredClone(profile);
  $('review-name').value = profile.display_name || '';
  $('review-skills').value = profile.skills.join(', ');
  $('review-interests').value = profile.interests.join(', ');
  $('review-roles').value = profile.preferences.target_roles.join(', ');
  $('review-locations').value = profile.preferences.locations.join(', ');
  $('review-availability').value = profile.preferences.availability || '';
  $('review-constraints').value = profile.preferences.constraints.join('\n');
  document.querySelectorAll('#opportunity-options input').forEach(x => { x.checked = profile.preferences.opportunity_types.includes(x.value); });
  document.querySelectorAll('#work-options input').forEach(x => { x.checked = profile.preferences.work_modes.includes(x.value); });
  state.details = structuredClone({ education: profile.education, projects: profile.projects, experience: profile.experience });
  renderDetails();
  const messages = [...profile.provenance.warnings];
  if (profile.missing_fields.length) messages.push('可以补充：' + profile.missing_fields.map(x => fieldLabels[x] || x).join('、') + '。');
  $('review-notice').textContent = messages.join('\n');
  $('review-notice').hidden = !messages.length;
  $('evidence-list').replaceChildren();
  for (const evidence of profile.evidence) {
    const item = node('div', undefined, 'evidence-item');
    item.append(node('b', evidence.value), node('p', evidence.quote));
    $('evidence-list').append(item);
  }
  if (!profile.evidence.length) $('evidence-list').append(node('p', '当前信息由你直接填写，没有 AI 提取的原文依据。', 'helper'));
  $('evidence-details').open = false;
  showStep(2);
}

function collectReview() {
  const profile = structuredClone(state.profile);
  const preferences = {
    target_roles: list($('review-roles').value), locations: list($('review-locations').value),
    opportunity_types: [...document.querySelectorAll('#opportunity-options input:checked')].map(x => x.value),
    work_modes: [...document.querySelectorAll('#work-options input:checked')].map(x => x.value),
    availability: $('review-availability').value.trim() || null,
    constraints: list($('review-constraints').value),
  };
  const changes = { display_name: $('review-name').value.trim() || null,
    skills: list($('review-skills').value), interests: list($('review-interests').value), ...collectDetails() };
  const edited = [];
  for (const [key, value] of Object.entries(changes)) {
    if (JSON.stringify(value) !== JSON.stringify(profile[key])) edited.push(key);
    profile[key] = value;
  }
  for (const [key, value] of Object.entries(preferences)) {
    if (JSON.stringify(value) !== JSON.stringify(profile.preferences[key])) edited.push('preferences.' + key);
    profile.preferences[key] = value;
  }
  return { profile, edited_fields: edited };
}

function showComplete(profile) {
  state.profile = structuredClone(profile);
  $('complete-summary').replaceChildren();
  const values = [
    ['称呼', profile.display_name || '尚未填写'], ['技能与特长', profile.skills.join('、') || '尚未填写'],
    ['兴趣方向', profile.interests.join('、') || '尚未填写'], ['目标方向', profile.preferences.target_roles.join('、') || '尚未填写'],
    ['期望地点', profile.preferences.locations.join('、') || '尚未填写'], ['参与时间', profile.preferences.availability || '尚未填写'],
  ];
  values.forEach(([label, value]) => {
    const row = node('div', undefined, 'summary-row');
    row.append(node('strong', label), node('span', value));
    $('complete-summary').append(row);
  });
  if (profile.provenance.method === 'example') {
    const row = node('div', undefined, 'summary-row');
    row.append(node('strong', '示例说明'), node('span', '这是虚构示例画像，未进行真实 LLM 调用。'));
    $('complete-summary').append(row);
  }
  showStep(3);
}

document.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', () => switchMode(button.dataset.mode)));
$('input-form').addEventListener('submit', event => {
  event.preventDefault();
  task(state.mode === 'manual' ? '正在整理你填写的信息…' : '正在由 AI 整理画像，请稍候…', async () => {
    const preferences = inputPreferences();
    if (state.mode === 'manual') {
      const result = await api('/api/profiles/manual', { display_name: $('manual-name').value.trim() || null,
        skills: list($('manual-skills').value), interests: list($('manual-interests').value), preferences });
      showReview(result.profile);
    } else {
      if (!$('ai-consent').checked) throw new Error('请先勾选同意使用 AI 整理文字，或选择直接填写。');
      const text = $(state.mode === 'resume' ? 'resume-text' : 'intro-text').value.trim();
      if (text.length < 12) throw new Error('请先补充至少 12 个字符的简历或自我介绍。');
      const result = await api('/api/profiles/extract', { text, input_kind: state.mode, preferences, consent: true });
      showReview(result.profile);
    }
  });
});

$('resume-file').addEventListener('change', event => {
  const file = event.target.files[0];
  if (!file) return;
  task('正在本机提取简历文字…', async () => {
    if (file.size > 5 * 1024 * 1024) throw new Error('文件不能超过 5 MB。');
    const encoded = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(',')[1]);
      reader.onerror = () => reject(new Error('无法读取文件，请重新选择。'));
      reader.readAsDataURL(file);
    });
    const result = await api('/api/resume/text', { filename: file.name, content_base64: encoded });
    $('resume-text').value = result.text;
    $('file-label').textContent = file.name + ' · 已提取文字';
  });
});

$('example-button').addEventListener('click', () => task('正在载入虚构示例…', async () => {
  const result = await api('/api/example');
  $('resume-text').value = result.source_text;
  showReview(result.profile);
}));
$('back-button').addEventListener('click', () => showStep(1));
$('review-form').addEventListener('submit', event => {
  event.preventDefault();
  task('正在确认画像…', async () => {
    const result = await api('/api/profiles/confirm', collectReview());
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(result.profile));
      $('save-state').textContent = '已保存在当前浏览器，可随时清除或导出。';
    } catch {
      $('save-state').textContent = '画像已确认，但浏览器未能保存。请先导出，避免刷新后丢失。';
    }
    showComplete(result.profile);
  });
});
$('edit-button').addEventListener('click', () => showReview(state.profile));
$('export-button').addEventListener('click', () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(state.profile, null, 2)], { type: 'application/json;charset=utf-8' }));
  const link = node('a');
  link.href = url;
  link.download = 'careerlens-profile.json';
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
$('clear-button').addEventListener('click', () => {
  try { localStorage.removeItem(STORAGE_KEY); } catch { showError('浏览器未能清除保存内容，请检查浏览器存储设置。'); return; }
  state.profile = null;
  state.details = {};
  $('input-form').reset();
  $('file-label').textContent = '选择一份简历';
  switchMode('resume');
  showStep(1);
});

(async () => {
  try {
    const config = await api('/api/config');
    state.aiAvailable = config.ai_available;
    availability();
  } catch (error) {
    availability();
    showError(error.message);
  }
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
    if (saved?.schema_version === '1.0' && saved.status === 'confirmed' && saved.provenance && saved.preferences && Array.isArray(saved.skills) && Array.isArray(saved.interests)) showComplete(saved);
  } catch {
    // A malformed or unavailable browser store does not block a new profile.
  }
})();
