-- 订阅系统：SubscriptionOrder 表
-- 支持多订阅共存，FIFO 消耗，独立到期

CREATE TABLE IF NOT EXISTS `SubscriptionOrder` (
    `id` VARCHAR(30) NOT NULL,
    `userId` VARCHAR(30) NOT NULL,

    -- 订阅档位
    `tier` VARCHAR(20) NOT NULL COMMENT 'lite/standard/pro/max',
    `tierName` VARCHAR(50) NOT NULL COMMENT 'Lite/Standard/Pro/Max',

    -- 额度（USD）
    `quota` DECIMAL(10,4) NOT NULL COMMENT '总额度 (USD)',
    `usedQuota` DECIMAL(10,4) NOT NULL DEFAULT 0.0000 COMMENT '已用额度 (USD)',

    -- 支付信息
    `orderNo` VARCHAR(64) NOT NULL COMMENT '订单号',
    `amount` INT NOT NULL COMMENT '支付金额 (CNY 分)',
    `paymentChannel` VARCHAR(20) NOT NULL COMMENT 'WECHAT/STRIPE',
    `externalOrderId` VARCHAR(128) NULL COMMENT '第三方支付订单号',

    -- 状态
    `status` VARCHAR(20) NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/ACTIVE/EXPIRED/CANCELLED',

    -- 时间
    `startAt` DATETIME NOT NULL COMMENT '订阅开始时间',
    `expiresAt` DATETIME NOT NULL COMMENT '订阅到期时间 (startAt + 31天)',
    `paidAt` DATETIME NULL COMMENT '支付时间',
    `createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updatedAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (`id`),
    UNIQUE KEY `idx_orderNo` (`orderNo`),
    KEY `idx_userId` (`userId`),
    KEY `idx_status` (`status`),
    KEY `idx_expiresAt` (`expiresAt`),
    KEY `idx_externalOrderId` (`externalOrderId`),
    KEY `idx_createdAt` (`createdAt`),
    KEY `idx_userId_status` (`userId`, `status`),

    CONSTRAINT `fk_subscription_user` FOREIGN KEY (`userId`)
        REFERENCES `User` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='订阅订单表 - 支持多订阅共存，FIFO 消耗';
