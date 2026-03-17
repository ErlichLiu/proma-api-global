-- Add welcome bonus tracking field to User table
-- Date: 2026-02-01
-- Description: Add hasReceivedWelcomeBonus field to track new user bonus eligibility

ALTER TABLE `User`
ADD COLUMN `hasReceivedWelcomeBonus` TINYINT(1) DEFAULT 0 NOT NULL
COMMENT '是否已获得新手奖励' AFTER `vipSourceKey`;

-- Set existing users as already received to prevent duplicate bonus
UPDATE `User` SET `hasReceivedWelcomeBonus` = 1;

-- Note: New users registered after this migration will have hasReceivedWelcomeBonus = 0
-- and will receive the bonus on their first login.
