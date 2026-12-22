-- ============================================================================
-- Vijay TradeLab — Migration 006: Revoke public RPC execution on trigger fn
-- ============================================================================
-- `handle_new_user()` is a SECURITY DEFINER trigger function used only by
-- `on_auth_user_created`. Revoking EXECUTE from PUBLIC/anon/authenticated
-- prevents direct invocation via PostgREST `/rest/v1/rpc/handle_new_user`.
-- ============================================================================

REVOKE EXECUTE ON FUNCTION public.handle_new_user() FROM PUBLIC, anon, authenticated;
