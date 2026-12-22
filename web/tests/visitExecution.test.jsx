import { describe, it, expect } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { visitActionState } from '../src/utils/visitExecution';

// B2: the same case table drives the web helper, the mobile helper and the backend rules.
const fixture = JSON.parse(fs.readFileSync(
  path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../shared/fixtures/visit-execution-ui-cases.json'), 'utf8'));

describe('B2 visit execution state (web)', () => {
  it('has the shared case table', () => {
    expect(fixture.cases.length).toBeGreaterThanOrEqual(10);
  });

  it.each(fixture.cases.map((c) => [c.name, c]))('%s', (_name, c) => {
    const state = visitActionState(c.job, Date.parse(c.now));
    expect({ canStart: state.canStart, canComplete: state.canComplete, notice: state.notice }).toEqual(c.expected);
    if (c.expected.notice === 'NOT_YET') expect(state.message).toContain(c.job.execution.start_available_label);
    if (c.expected.notice === 'LATE') expect(state.message).toContain('late start');
  });

  it('never uses the device timezone: only UTC instants are compared', () => {
    const c = fixture.cases.find((x) => x.name === 'window start boundary');
    const justBefore = Date.parse(c.now) - 1;
    expect(visitActionState(c.job, justBefore).canStart).toBe(false);
    expect(visitActionState(c.job, Date.parse(c.now)).canStart).toBe(true);
  });
});
