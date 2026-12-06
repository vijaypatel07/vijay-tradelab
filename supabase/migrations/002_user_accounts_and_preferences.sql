-- ============================================================================
-- NSE QuantLab — Migration 002: Per-User Saved Workspace Preferences
-- ============================================================================
-- Persists customizable, draggable tab layouts, pinned stock tabs, desk pane
-- arrangements, theme, and trading defaults directly on each user's `profiles`
-- row (protected by existing `profiles_self_all` RLS: `auth.uid() = id`).
-- ============================================================================

ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS preferences_json JSONB NOT NULL DEFAULT '{}'::jsonb;
