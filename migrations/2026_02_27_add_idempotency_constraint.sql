-- Add unique constraint on CreditTransaction to prevent duplicate recharge/subscription
-- transactions for the same order. This serves as a database-level idempotency guard.
--
-- externalOrderId stores the orderNo for RECHARGE/SUBSCRIPTION types.
-- Combined with type, this ensures at most one RECHARGE and one SUBSCRIPTION
-- transaction per orderNo.
-- NULL externalOrderId values (e.g. WELCOME_BONUS) are allowed to coexist
-- since MySQL unique indexes permit multiple NULLs.

ALTER TABLE CreditTransaction
    ADD UNIQUE INDEX idx_credit_transaction_order_type (externalOrderId, type);
