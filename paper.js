'use strict';

const rankingSwitch = document.querySelector('#ranking-switch');
const caseRanking = document.querySelector('#case-ranking');
const caseCaption = document.querySelector('#rank-caption');
const caseOutcomes = {
  objects: {
    rows: [['1–10', 'All ten candidate spaces']],
    caption: 'Object evidence leaves all ten spaces tied.'
  },
  exact: {
    rows: [['1–2', 'Open-plan living / kitchen'], ['1–2', 'E201']],
    caption: 'Two candidates share first place.'
  },
  full: {
    rows: [['1', 'Open-plan living / kitchen'], ['2', 'E201']],
    caption: 'The shared-wall cue breaks the tie.'
  }
};

rankingSwitch.hidden = false;
for (const button of rankingSwitch.querySelectorAll('button')) {
  button.addEventListener('click', () => {
    const outcome = caseOutcomes[button.dataset.stage];
    const rows = outcome.rows.map(([rank, room]) => {
      const line = document.createElement('div');
      line.className = 'rank-line';
      const position = document.createElement('b');
      position.textContent = rank;
      const name = document.createElement('span');
      name.textContent = room;
      line.append(position, name);
      return line;
    });
    caseRanking.replaceChildren(...rows);
    caseCaption.textContent = outcome.caption;
    for (const control of rankingSwitch.querySelectorAll('button')) {
      control.setAttribute('aria-pressed', String(control === button));
    }
  });
}

const metric = document.querySelector('#metric');
const chart = document.querySelector('#chart');
const rows = [...document.querySelectorAll('#rankings tbody tr')];
function drawMetric() {
  const selected = Number(metric.value);
  const isTime = selected === 5;
  const values = rows.map((row) => Number.parseFloat(row.cells[selected].textContent));
  const maximum = isTime ? Math.ceil(Math.max(...values) / 5) * 5 : 100;
  chart.replaceChildren();
  rows.forEach((row, index) => {
    const line = document.createElement('div');
    line.className = 'bar-row';
    const name = document.createElement('span');
    name.textContent = row.cells[0].textContent;
    const track = document.createElement('div');
    track.className = 'bar-track';
    const bar = document.createElement('div');
    bar.className = 'bar';
    bar.style.width = (values[index] * 100 / maximum) + '%';
    track.append(bar);
    const value = document.createElement('strong');
    value.textContent = isTime ? values[index].toFixed(3) + ' ms' : values[index].toFixed(2) + '%';
    line.append(name, track, value);
    chart.append(line);
  });
  document.querySelector('#chart-readout').textContent = 'Showing ' + metric.selectedOptions[0].textContent + ' for all five settings on 304 queries.';
}
metric.parentElement.hidden = false;
chart.hidden = false;
metric.addEventListener('change', drawMetric);
drawMetric();

const copy = document.querySelector('#copy');
const citation = document.querySelector('#bib');
copy.hidden = false;
copy.addEventListener('click', async () => {
  const status = document.querySelector('#copy-status');
  try {
    await navigator.clipboard.writeText(citation.textContent);
    status.textContent = 'BibTeX copied.';
  } catch {
    const range = document.createRange();
    range.selectNodeContents(citation);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    status.textContent = 'Citation selected. Use your device’s Copy command.';
  }
});
