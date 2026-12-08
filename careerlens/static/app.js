'use strict';

const $ = id => document.getElementById(id);
const state = { mode: 'resume', profile: null, retrievalProfile: null, resultsQuery: '', details: {}, aiAvailable: false, busy: false };
const list = text => [...new Set(String(text || '').split(/[,，、;；\n]+/).map(s => s.trim()).filter(Boolean))];
const fieldLabels = { skills: 'Skills', interests: 'Interests', target_roles: 'Target roles', locations: 'Preferred locations', availability: 'Availability' };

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
    if (!response.ok) throw new Error(result.error || 'Something went wrong. Please try again.');
    return result;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('The request timed out. Try again or enter your details manually.');
    if (error instanceof TypeError) throw new Error('Could not connect to the local server. Make sure CareerLens is running.');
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
  $('create-button').textContent = manual ? 'Draft my profile' : 'Draft my profile with AI';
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
    showError(error.message || 'Something went wrong. Please try again.');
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
  document.title = ['Build your profile', 'Review your profile', 'Explore opportunities'][step - 1] + ' · CareerLens';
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
  education: { title: 'Education', add: 'Add education', fields: [
    ['institution', 'School', false], ['degree', 'Degree', false], ['field_of_study', 'Field of study', false], ['graduation', 'Graduation date', false],
  ] },
  projects: { title: 'Projects', add: 'Add project', fields: [
    ['title', 'Project name', false, true], ['description', 'Description', true], ['skills', 'Skills used', false],
  ] },
  experience: { title: 'Work and other experience', add: 'Add experience', fields: [
    ['organization', 'Organization or company', false], ['title', 'Role', false], ['description', 'Description', true],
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
    if (!items.length) section.append(node('p', 'No entries yet.', 'detail-empty'));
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
      const remove = node('button', 'Remove this entry', 'text-button muted');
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
  if (profile.missing_fields.length) messages.push('Optional details to add: ' + profile.missing_fields.map(x => fieldLabels[x] || x).join(', ') + '.');
  $('review-notice').textContent = messages.join('\n');
  $('review-notice').hidden = !messages.length;
  $('evidence-list').replaceChildren();
  for (const evidence of profile.evidence) {
    const item = node('div', undefined, 'evidence-item');
    item.append(node('b', evidence.value), node('p', evidence.quote));
    $('evidence-list').append(item);
  }
  if (!profile.evidence.length) $('evidence-list').append(node('p', 'No excerpts are available for this profile.', 'helper'));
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
    ['Name', profile.display_name || 'Not provided'], ['Skills', profile.skills.join(', ') || 'Not provided'],
    ['Interests', profile.interests.join(', ') || 'Not provided'], ['Target roles', profile.preferences.target_roles.join(', ') || 'Not provided'],
    ['Preferred locations', profile.preferences.locations.join(', ') || 'Not provided'], ['Availability', profile.preferences.availability || 'Not provided'],
  ];
  values.forEach(([label, value]) => {
    const row = node('div', undefined, 'summary-row');
    row.append(node('strong', label), node('span', value));
    $('complete-summary').append(row);
  });
  if (profile.provenance.method === 'example') {
    const row = node('div', undefined, 'summary-row');
    row.append(node('strong', 'About this sample'), node('span', 'This fictional profile is prefilled and does not use an AI request.'));
    $('complete-summary').append(row);
  }
  showStep(3);
}

const opportunityTypes = {
  internship: 'Internship', research_internship: 'Research internship',
  early_talent_program: 'Student development program', graduate_development_program: 'Graduate development program',
};

function opportunityCard(result) {
  const card = node('article', undefined, 'opportunity-card');
  const locations = result.locations.map(({ country, region }) => [country, region].filter(Boolean).join(' · '));
  const metadata = [
    result.company || 'Company not listed',
    locations.join(' / ') || 'Location not listed',
    opportunityTypes[result.opportunity_type] || result.opportunity_type || 'Opportunity type not listed',
  ];
  card.append(node('h4', result.title), node('p', metadata.join(' | '), 'opportunity-meta'),
    node('p', result.summary, 'opportunity-summary'));
  if (typeof result.source_url === 'string' && /^https?:\/\//i.test(result.source_url)) {
    const link = node('a', 'View original posting', 'text-button');
    link.href = result.source_url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.setAttribute('aria-label', 'View original posting for ' + result.title);
    card.append(link);
  }
  return card;
}

async function loadOpportunities(query = '') {
  state.resultsQuery = query;
  $('results-title').textContent = query ? 'Search results' : 'Recommended for you';
  $('results-status').textContent = '';
  $('opportunity-results').replaceChildren();
  const profile = state.retrievalProfile;
  const result = query
    ? await api('/api/opportunities/search', { query, profile })
    : await api('/api/opportunities/recommend', { profile });
  const empty = {
    empty_profile: 'We couldn’t match the interests in your profile. Edit your profile or try a search.',
    no_topic_match: 'No recommendations match your interests and current preferences. Edit your preferences or try a search.',
    unrecognized_location: 'Unrecognized preferred locations: ' + result.unresolved_locations?.join(', ') + '. Enter countries or regions in your profile, or try a search.',
  };
  $('results-status').textContent = result.total
    ? `Showing ${result.results.length} of ${result.total} opportunities`
    : empty[result.reason] || 'No opportunities found. Try a different search.';
  $('opportunity-results').replaceChildren(...result.results.map(opportunityCard));
}

document.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', () => switchMode(button.dataset.mode)));
$('input-form').addEventListener('submit', event => {
  event.preventDefault();
  task(state.mode === 'manual' ? 'Drafting your profile…' : 'Drafting your profile with AI…', async () => {
    const preferences = inputPreferences();
    if (state.mode === 'manual') {
      const result = await api('/api/profiles/manual', { display_name: $('manual-name').value.trim() || null,
        skills: list($('manual-skills').value), interests: list($('manual-interests').value), preferences });
      showReview(result.profile);
    } else {
      if (!$('ai-consent').checked) throw new Error('Agree to send your text to the AI service or choose manual entry.');
      const text = $(state.mode === 'resume' ? 'resume-text' : 'intro-text').value.trim();
      if (text.length < 12) throw new Error('Enter at least 12 characters about your experience or interests.');
      const result = await api('/api/profiles/extract', { text, input_kind: state.mode, preferences, consent: true });
      showReview(result.profile);
    }
  });
});

$('resume-file').addEventListener('change', event => {
  const file = event.target.files[0];
  if (!file) return;
  task('Reading your résumé locally…', async () => {
    if (file.size > 5 * 1024 * 1024) throw new Error('The file must be 5 MB or smaller.');
    const encoded = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(',')[1]);
      reader.onerror = () => reject(new Error('Could not read the file. Choose another file.'));
      reader.readAsDataURL(file);
    });
    const result = await api('/api/resume/text', { filename: file.name, content_base64: encoded });
    $('resume-text').value = result.text;
    $('file-label').textContent = file.name + ' · Text extracted';
  });
});

$('example-button').addEventListener('click', () => task('Loading the sample profile…', async () => {
  const result = await api('/api/example');
  $('resume-text').value = result.source_text;
  showReview(result.profile);
}));
$('back-button').addEventListener('click', () => showStep(1));
$('review-form').addEventListener('submit', event => {
  event.preventDefault();
  task('Confirming your profile…', async () => {
    const result = await api('/api/profiles/confirm', collectReview());
    state.retrievalProfile = result.retrieval_profile;
    $('search-form').reset();
    showComplete(result.profile);
    await loadOpportunities();
  });
});
$('search-form').addEventListener('submit', event => {
  event.preventDefault();
  const query = $('opportunity-query').value.trim();
  task(query ? 'Searching…' : 'Loading recommendations…', () => loadOpportunities(query));
});
$('clear-search').addEventListener('click', () => task('Loading recommendations…', async () => {
  $('search-form').reset();
  await loadOpportunities();
}));
$('opportunity-query').addEventListener('input', () => {
  if (state.resultsQuery && !$('opportunity-query').value.trim()) {
    task('Loading recommendations…', () => loadOpportunities());
  }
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
  state.profile = null;
  state.retrievalProfile = null;
  state.resultsQuery = '';
  state.details = {};
  $('input-form').reset();
  $('search-form').reset();
  $('complete-summary').replaceChildren();
  $('opportunity-results').replaceChildren();
  $('file-label').textContent = 'Choose a résumé';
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
})();
