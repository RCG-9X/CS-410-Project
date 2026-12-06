import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Workbook, SpreadsheetFile } from '@oai/artifact-tool';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dataDir = path.join(root, 'data', 'career_opportunities_2026-11-20');
const outputDir = path.join(root, 'outputs', 'careerlens_2026-11-20');
const previewDir = path.join(root, 'tmp', 'career_dataset_previews');
const records = JSON.parse(await fs.readFile(path.join(dataDir, 'opportunities.json'), 'utf8'));
const manifest = JSON.parse(await fs.readFile(path.join(dataDir, 'collection_manifest.json'), 'utf8'));
await fs.mkdir(outputDir, { recursive: true });
await fs.mkdir(previewDir, { recursive: true });

const wb = Workbook.create();
const sheet = wb.worksheets.add('Opportunities');
const notes = wb.worksheets.add('Collection notes');
sheet.showGridLines = false;
notes.showGridLines = false;
sheet.tabColor = '#234761';
notes.tabColor = '#A6ADB4';

const dateValue = value => value ? new Date(`${value}T00:00:00Z`) : null;
const headers = [
  'ID', 'Company', 'Opportunity', 'Type', 'Location', 'Published date',
  'Applications open', 'Deadline', 'Status', 'Chinese summary', 'Skills mentioned',
  'Eligibility', 'Programme period', 'Work mode', 'Work authorization',
  'Source URL', 'Date evidence', 'Date and source notes', 'Supporting sources',
];
const rows = records.map(r => [
  r.doc_id, r.company, r.title, r.opportunity_type, r.locations.join('; ') || 'Not stated',
  dateValue(r.published_date), dateValue(r.application_open_date), dateValue(r.application_deadline),
  r.application_status, r.summary_zh, r.skills_explicit.join(', ') || 'Not specified',
  r.eligibility, r.program_period, r.work_mode || 'Not stated', r.work_authorization || 'Not stated',
  r.source_url, r.date_evidence_type, `${r.date_note} ${r.status_note}`,
  r.supporting_sources.map(s => `${s.purpose}: ${s.url}`).join('\n'),
]);

sheet.getRange('A2').values = [['CareerLens opportunity corpus']];
sheet.getRange('A2').format.font = { name: 'Arial', size: 14, bold: true, color: '#152F43' };
sheet.getRange('A3').values = [[`Collected 2026-11-20. ${manifest.record_count} opportunities from ${manifest.company_count} companies.`]];
sheet.getRange('A3').format.font = { name: 'Arial', size: 10, color: '#596775' };
sheet.getRange('A4:S4').format.borders = { bottom: { style: 'thin', color: '#234761' } };
const last = 5 + rows.length;
sheet.getRange(`A5:S${last}`).values = [headers, ...rows];
sheet.getRange(`A5:S${last}`).format.font = { name: 'Arial', size: 10, color: '#172B3A' };
sheet.getRange(`A5:S${last}`).format.verticalAlignment = 'center';
sheet.getRange(`A6:S${last}`).format.wrapText = true;
sheet.getRange(`A6:S${last}`).format.rowHeight = 72;
sheet.getRange('A5:S5').format = {
  fill: '#234761', font: { name: 'Arial', size: 10, bold: true, color: '#FFFFFF' },
  horizontalAlignment: 'center', verticalAlignment: 'center', wrapText: true, rowHeight: 34,
};
const widths = [11, 24, 56, 27, 36, 15, 16, 15, 22, 48, 32, 60, 42, 22, 58, 80, 42, 115, 110];
for (let c = 0; c < widths.length; c++) {
  sheet.getRangeByIndexes(4, c, rows.length + 1, 1).format.columnWidth = widths[c];
}
sheet.getRange(`F6:H${last}`).setNumberFormat('yyyy-mm-dd');
sheet.getRange(`F6:H${last}`).format.horizontalAlignment = 'right';
sheet.getRange(`P6:P${last}`).format.font = { name: 'Arial', size: 10, color: '#175C9C' };
for (let i = 0; i < records.length; i++) {
  if (i % 2) sheet.getRange(`A${i + 6}:S${i + 6}`).format.fill = '#F2F5F8';
}
const table = sheet.tables.add(`A5:S${last}`, true, 'CareerOpportunities');
table.style = 'TableStyleMedium2';
table.showFilterButton = true;
for (let i = 0; i < records.length; i++) {
  sheet.getRange(`A${i + 6}:S${i + 6}`).format.fill = i % 2 ? '#F2F5F8' : '#FFFFFF';
}
sheet.getRange('A5:S5').format.fill = '#234761';
sheet.freezePanes.freezeRows(5);
sheet.freezePanes.freezeColumns(2);
const statusRange = sheet.getRange(`I6:I${last}`);
statusRange.conditionalFormats.add('containsText', { text: 'closed_confirmed', format: { fill: '#FBE5E3', font: { color: '#9C2F25' } } });
statusRange.conditionalFormats.add('containsText', { text: 'deadline_passed', format: { fill: '#FBE5E3', font: { color: '#9C2F25' } } });
statusRange.conditionalFormats.add('containsText', { text: 'not_live_verified', format: { fill: '#FFF0CB', font: { color: '#805A0B' } } });
statusRange.conditionalFormats.add('containsText', { text: 'deadline_today', format: { fill: '#FFF0CB', font: { color: '#805A0B' } } });

notes.getRange('A2').values = [['Collection scope and definitions']];
notes.getRange('A2').format.font = { name: 'Arial', size: 14, bold: true, color: '#152F43' };
const noteRows = [
  ['Collection date', '2026-11-20, America/Chicago'],
  ['Size', '18 opportunities, 12 companies, 17 primary source documents'],
  ['Recent activity window', '2026-08-22 through 2026-11-20'],
  ['Recent evidence', '14 records have specific dated evidence; 2 have relative date labels; 2 HSBC records have unverified publication recency.'],
  ['Primary platforms', 'Company websites 10 records; employer ATS 4; LinkedIn 2; university-hosted employer flyer 2.'],
  ['X / Twitter', 'Public-index searches yielded no qualifying recent company opportunity that could be verified. No records included.'],
  ['Instagram', 'Public-index searches yielded no qualifying recent company opportunity that could be verified. No records included.'],
  ['Text preparation', 'English paraphrases and short Chinese summaries of observed sources. Not scraped full-text job descriptions.'],
  ['Publication vs opening', 'Published date, application opening and deadline are separate. Blank means unavailable. See date-evidence column for provenance.'],
  ['Relative dates', 'LinkedIn labels remain relative. Cached Posted Yesterday / Days Ago labels are not converted to exact dates.'],
  ['Listed', 'Readable description plus application link or instructions observed. Successful submission and continued availability are not guaranteed.'],
  ['Historical entries', 'The Hartford deadline has passed. NVIDIA Ignite is closed. Nordex deadline is the collection date.'],
  ['Unverified live entries', 'HSBC application pages were not verified. Dyson ATS text was unreadable; an indexed official posting and a mirror were used.'],
  ['HSBC date', 'Upload path includes 20261117, which is not proof of publication. Summer and graduate entries share one flyer.'],
  ['Dyson date', 'Secondary October 26 date and indexed relative date differ. Exact initial posting/reposting remains unresolved.'],
  ['Skills and categories', 'Skills are mentioned in sources. Role-family categories in JSON are manually assigned. Empty fields are not inferred.'],
  ['Evaluation scope', 'Development seed corpus, without relevance labels or evidence of personalized retrieval improvement.'],
  ['Shared announcements', 'Use parent_source_id from JSONL when splitting data to keep shared sources in the same partition.'],
];
notes.getRange(`A5:B${5 + noteRows.length}`).values = [['Field', 'Meaning'], ...noteRows];
notes.getRange(`A5:B${5 + noteRows.length}`).format.font = { name: 'Arial', size: 10, color: '#172B3A' };
notes.getRange(`A5:B${5 + noteRows.length}`).format.wrapText = true;
notes.getRange(`A5:B${5 + noteRows.length}`).format.verticalAlignment = 'center';
notes.getRange('A5:A23').format.columnWidth = 29;
notes.getRange('B5:B23').format.columnWidth = 115;
notes.getRange('A6:B23').format.rowHeight = 42;
notes.getRange('A5:B5').format = { fill: '#234761', font: { name: 'Arial', size: 10, bold: true, color: '#FFFFFF' }, rowHeight: 28 };
for (let i = 0; i < noteRows.length; i++) if (i % 2) notes.getRange(`A${i + 6}:B${i + 6}`).format.fill = '#F2F5F8';

wb.recalculate();
console.log((await wb.inspect({ kind: 'table', range: 'Opportunities!A5:I9', include: 'values,formulas', tableMaxRows: 5, tableMaxCols: 9 })).ndjson);
console.log((await wb.inspect({ kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!', options: { useRegex: true, maxResults: 20 }, summary: 'Final error scan' })).ndjson);
for (const [sheetName, range, filename] of [
  ['Opportunities', 'A1:I10', 'opportunities.png'],
  ['Opportunities', 'I14:M18', 'descriptions.png'],
  ['Collection notes', 'A1:B23', 'notes.png'],
]) {
  const preview = await wb.render({ sheetName, range, scale: 1.4, format: 'png' });
  await fs.writeFile(path.join(previewDir, filename), new Uint8Array(await preview.arrayBuffer()));
}
const workbook = await SpreadsheetFile.exportXlsx(wb);
const out = path.join(outputDir, 'career_opportunities.xlsx');
await workbook.save(out);
await fs.copyFile(out, path.join(dataDir, 'career_opportunities.xlsx'));
console.log(JSON.stringify({ workbook: out, records: records.length, sheets: ['Opportunities', 'Collection notes'] }));
