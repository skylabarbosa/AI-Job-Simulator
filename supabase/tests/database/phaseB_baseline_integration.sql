begin;

select plan(13);

select has_column('public', 'client_submission_extractions', 'source_baseline_id', 'extraction baseline link exists');
select has_column('public', 'requirement_analysis_runs', 'source_baseline_id', 'analysis baseline link exists');
select has_column('public', 'project_plans', 'source_baseline_id', 'plan baseline link exists');
select has_column('public', 'project_plan_generation_runs', 'source_baseline_id', 'generation baseline link exists');
select has_column('public', 'project_blueprint_versions', 'source_baseline_id', 'blueprint baseline link exists');
select has_column('public', 'project_plan_acceptance_criteria', 'requirement_ids', 'acceptance criteria trace to requirements');

select has_index('public', 'requirement_baselines', 'requirement_baselines_id_version_idx', 'baseline composite identity exists');

select has_function('public', 'assign_project_plan_confirmed_baseline', array[]::text[], 'validated plan baseline guard exists');
select has_function('public', 'assign_generation_confirmed_baseline', array[]::text[], 'generation baseline guard exists');
select has_function('public', 'assign_blueprint_confirmed_baseline', array[]::text[], 'blueprint baseline guard exists');
select has_function('public', 'mark_baseline_downstream_stale', array[]::text[], 'baseline stale propagation exists');
select has_function('public', 'mark_baseline_item_downstream_stale', array[]::text[], 'baseline item stale propagation exists');
select has_trigger('public', 'project_plans', 'project_plans_assign_confirmed_baseline', 'validated plan baseline trigger exists');

rollback;
