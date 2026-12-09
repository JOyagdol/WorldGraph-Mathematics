'use strict';

const viewControls = document.querySelector('#view-switch');
const building = document.querySelector('.crop.building');
const observation = document.querySelector('.crop.observation');
const figureNote = document.querySelector('#figure-note');
const sceneNote = figureNote.innerHTML;
viewControls.hidden = false;
for (const button of viewControls.querySelectorAll('button')) {
  button.addEventListener('click', () => {
    const graphs = button.dataset.view === 'graph';
    document.querySelector('.rooms').classList.toggle('graphs', graphs);
    building.setAttribute('aria-label', graphs ? 'Building World Graph with a room linked to building objects and geometry' : 'Cutaway illustration of a furnished 3D building model');
    observation.setAttribute('aria-label', graphs ? 'Prepared observation graph of objects and structural elements in an indoor view' : 'Illustrative indoor view in the public framework diagram');
    for (const control of viewControls.querySelectorAll('button')) {
      control.setAttribute('aria-pressed', String(control === button));
    }
    figureNote.innerHTML = graphs
      ? 'A room-centered subgraph provides candidate evidence. A view graph records the cues to match. In the separate shared-wall example, both finalists tied on the exact score before the secondary rule ranked the open-plan space first.'
      : sceneNote;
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
