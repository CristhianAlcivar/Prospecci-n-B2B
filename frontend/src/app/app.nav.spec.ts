import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import * as fc from 'fast-check';

import { App } from './app';
import { routes } from './app.routes';

/**
 * Navigation correctness tests for the reorganized sidebar `groups` field.
 *
 * This file is the setup skeleton (task 2.1): it wires up the frontend's existing
 * Angular/Jasmine (Karma) test harness, imports the `App` component so its `groups`
 * field is reachable, and imports `fast-check` for the property tests added later
 * (tasks 2.2-2.5). The four property tests, the group-order example test, and the
 * shallow render check are intentionally not implemented here.
 */
describe('App navigation groups', () => {
  let app: App;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [provideRouter(routes), provideHttpClient(), provideHttpClientTesting()],
    });
    app = TestBed.createComponent(App).componentInstance;
  });

  it('exposes a non-empty groups field', () => {
    // Trivial placeholder assertion so the suite runs green. `fast-check` is
    // referenced here only to confirm the dependency resolves at test time.
    expect(typeof fc.assert).toBe('function');
    expect(Array.isArray(app.groups)).toBe(true);
    expect(app.groups.length).toBeGreaterThan(0);
  });
});
