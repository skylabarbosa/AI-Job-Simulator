begin;

select plan(12);

select has_table('public', 'requirement_baselines', 'requirement baselines table exists');
select has_table('public', 'requirement_baseline_items', 'requirement baseline items table exists');
select has_table('public', 'requirement_baseline_change_history', 'requirement baseline change history exists');
select has_table('public', 'requirement_baseline_confirmations', 'requirement baseline confirmations exists');

select has_index('public', 'requirement_baselines', 'requirement_baselines_one_current_submission_version_idx', 'only one current baseline is constrained');
select has_index('public', 'requirement_baseline_items', 'requirement_baseline_items_baseline_state_idx', 'baseline item state index exists');
select has_index('public', 'requirement_baseline_change_history', 'requirement_baseline_change_history_baseline_created_idx', 'change history index exists');

select has_function('public', 'sync_requirement_baseline', array['uuid','uuid','uuid','jsonb'], 'baseline sync RPC exists');
select has_function('public', 'apply_requirement_baseline_change', array['uuid','integer','uuid','jsonb'], 'baseline mutation RPC exists');
select has_function('public', 'confirm_requirement_baseline', array['uuid','integer','uuid','jsonb'], 'baseline confirmation RPC exists');

select col_is_pk('public', 'requirement_baselines', 'id', 'baseline primary key exists');
select col_is_pk('public', 'requirement_baseline_items', 'id', 'baseline item primary key exists');

rollback;
