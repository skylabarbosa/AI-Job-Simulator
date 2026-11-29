import assert from 'node:assert/strict'
import test from 'node:test'

import {
  eligiblePlanningAnalyses,
  planningRunStatus,
  tasksByModule,
} from './projectPlanning.ts'

test('only the newest completed Phase 4 analysis is selectable', () => {
  const completed = { id: 'completed-1', analysis_status: 'completed' }
  const previous = { id: 'completed-2', analysis_status: 'completed' }

  assert.deepEqual(
    eligiblePlanningAnalyses([
      { id: 'processing', analysis_status: 'processing' },
      completed,
      previous,
      { id: 'failed', analysis_status: 'failed' },
    ]),
    [completed],
  )
})

test('planning status prioritizes failed generation and stale/invalid plan lifecycle', () => {
  assert.equal(planningRunStatus({ status: 'failed', plan_status: null }), 'failed')
  assert.equal(planningRunStatus({ status: 'processing', plan_status: null }), 'processing')
  assert.equal(planningRunStatus({ status: 'completed', plan_status: 'stale' }), 'stale')
  assert.equal(planningRunStatus({ status: 'completed', plan_status: 'invalid' }), 'invalid')
})

test('plan display groups task details under their permanent module identifiers', () => {
  const plan = {
    modules: [{ id: 'module-1' }, { id: 'module-2' }],
    tasks: [
      { id: 'task-1', module_id: 'module-1' },
      { id: 'task-2', module_id: 'module-2' },
      { id: 'orphan', module_id: null },
    ],
  }
  const groups = tasksByModule(plan)

  assert.deepEqual(groups.get('module-1').map((task) => task.id), ['task-1'])
  assert.deepEqual(groups.get('module-2').map((task) => task.id), ['task-2'])
})
