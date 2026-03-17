-- =============================================
-- Proma Payment Integration Migration
-- Date: 2026-01-05
-- Description: Add payment functionality with WeChat Pay and Stripe
-- =============================================

-- 1. User 表添加 VIP 折扣字段
-- =============================================

ALTER TABLE `User`
ADD COLUMN `discountLevel` INT NOT NULL DEFAULT 0;

ALTER TABLE `User`
ADD COLUMN `vipVerifiedAt` DATETIME NULL;

ALTER TABLE `User`
ADD COLUMN `vipSourceKey` VARCHAR(128) NULL;


-- 2. 创建 PaymentOrder 支付订单表
-- =============================================

CREATE TABLE `PaymentOrder` (
  `id` VARCHAR(30) NOT NULL,
  `userId` VARCHAR(30) NOT NULL,
  `orderNo` VARCHAR(64) NOT NULL,
  `amount` INT NOT NULL COMMENT '金额（分）',
  `credits` DECIMAL(10,2) NOT NULL COMMENT '对应额度（USD）',
  `tier` VARCHAR(20) NOT NULL COMMENT 'basic/standard/premium',
  `paymentChannel` VARCHAR(20) NOT NULL COMMENT 'WECHAT/STRIPE',
  `externalOrderId` VARCHAR(128) NULL COMMENT '第三方订单号',
  `status` VARCHAR(20) NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/PAID/COMPLETED/FAILED/EXPIRED/REFUNDED',
  `createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `paidAt` DATETIME NULL,
  `completedAt` DATETIME NULL,
  `expiresAt` DATETIME NULL,
  PRIMARY KEY (`id`),
  UNIQUE INDEX `idx_orderNo` (`orderNo`),
  INDEX `idx_userId` (`userId`),
  INDEX `idx_externalOrderId` (`externalOrderId`),
  INDEX `idx_createdAt` (`createdAt`),
  INDEX `idx_status` (`status`),
  CONSTRAINT `fk_payment_order_user` FOREIGN KEY (`userId`) REFERENCES `User` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- =============================================
-- 验证（执行后检查）
-- =============================================

-- SHOW COLUMNS FROM `User` LIKE 'discountLevel';
-- SHOW COLUMNS FROM `User` LIKE 'vipVerifiedAt';
-- SHOW COLUMNS FROM `User` LIKE 'vipSourceKey';
-- DESCRIBE `PaymentOrder`;


-- =============================================
-- 回滚 SQL（如需撤销）
-- =============================================

-- DROP TABLE IF EXISTS `PaymentOrder`;
-- ALTER TABLE `User` DROP COLUMN `vipSourceKey`;
-- ALTER TABLE `User` DROP COLUMN `vipVerifiedAt`;
-- ALTER TABLE `User` DROP COLUMN `discountLevel`;
