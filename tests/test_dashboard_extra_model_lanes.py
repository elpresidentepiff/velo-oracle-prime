from pathlib import Path
import shutil
import subprocess

import pytest


def test_extra_model_lanes_use_only_unambiguous_current_race_rows():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required to exercise dashboard JavaScript")
    page = (Path(__file__).resolve().parents[1] / "app/static/dashboard/index.html").read_text(encoding="utf-8")
    start = page.index("    const strictRaceRows = canonicalModelsByRaceId")
    end = page.index("    // ── PRIME and Market Blind Core lanes", start)
    snippet = page[start:end]
    js = r'''
const assert = require('assert');
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
const normalizeCourseKey = x => x.toLowerCase();
const nbTimeKey = x => x;
function render(idRows, courseRows) {
  let html = '';
  const rid = '42', r0 = {course:'Ascot', off_time:'12.00'};
  const canonicalModelsByRaceId = new Map(idRows.length ? [['42',idRows]] : []);
  const canonicalModelsByCourseTime = new Map([['ascot::12.00',courseRows]]);
  SNIPPET
  return html;
}
const pick = (race, model, horse) => ({race_id:race, model_label:model, rank:1, horse});
const a = pick('42', 'MDS_HEAVY_SHADOW_V1', '<Runner>');
assert(render([a], []).includes('&lt;Runner>'));
assert(render([], [a]).includes('&lt;Runner>'));
assert(!render([], [a, pick('other', 'MIDPRICE_SPECIALIST_SHADOW', 'Wrong')]).includes('&lt;Runner>'));
assert(render([], []).includes('No verified capture for this race and date'));
for (const name of ['NEW BUILD · LANE B', 'MDS HEAVY', 'MIDPRICE SPECIALIST']) assert(render([], []).includes(name));
'''.replace("SNIPPET", snippet)
    subprocess.run([node, "-e", js], check=True, capture_output=True, text=True)
