-- The writer already sends this field. Do not assign a version to legacy rows.
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.velo_model_comparison_ledger
    ADD COLUMN IF NOT EXISTS truth_contract_version text;

NOTIFY pgrst, 'reload schema';
