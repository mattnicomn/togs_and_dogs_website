import fs from 'fs';
import path from 'path';
import { visitActionState } from '../src/utils/visitExecution';

// B2: the same case table drives the mobile helper, the web helper and the backend rules.
const fixture = JSON.parse(fs.readFileSync(
  path.resolve(__dirname, '../../shared/fixtures/visit-execution-ui-cases.json'), 'utf8'));

describe('B2 visit execution state (mobile)', () => {
  it('has the shared case table', () => {
    expect(fixture.cases.length).toBeGreaterThanOrEqual(10);
  });

  (fixture.cases as any[]).forEach((c: any) => it(c.name, () => {
    const state = visitActionState(c.job, Date.parse(c.now));
    expect({ canStart: state.canStart, canComplete: state.canComplete, notice: state.notice }).toEqual(c.expected);
    if (c.expected.notice === 'NOT_YET') expect(state.message).toContain(c.job.execution.start_available_label);
    if (c.expected.notice === 'LATE') expect(state.message).toContain('late start');
  }));

  it('matches the web helper message text exactly', () => {
    const web = fs.readFileSync(path.resolve(__dirname, '../../web/src/utils/visitExecution.js'), 'utf8');
    const strings = (src: string) => (src.match(/'This visit[^']*'|`This visit[^`]*`/g) || []).map((s) => s.replace(/ex\?\./g, 'ex.'));
    const mobile = fs.readFileSync(path.resolve(__dirname, '../src/utils/visitExecution.ts'), 'utf8');
    expect(strings(mobile)).toEqual(strings(web));
  });
});
