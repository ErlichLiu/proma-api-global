-- Migration: Add API Key Tables
-- Date: 2026-01-14
-- Description: Adds support for API Key authentication and usage tracking.
--              Enables Electron app to use Anthropic-compatible API endpoints.

-- ============================================
-- 1. Create ApiKey table
-- ============================================
CREATE TABLE IF NOT EXISTS `ApiKey` (
    `id` VARCHAR(30) NOT NULL,
    `userId` VARCHAR(30) NOT NULL,
    `name` VARCHAR(100) NOT NULL COMMENT 'Display name for the API key',
    `description` TEXT NULL COMMENT 'Optional description',
    `key` VARCHAR(64) NOT NULL COMMENT 'The actual API key (pk_xxx...)',
    `type` VARCHAR(20) NOT NULL DEFAULT 'CUSTOM' COMMENT 'SYSTEM or CUSTOM',
    `status` VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' COMMENT 'ACTIVE, DISABLED, or EXPIRED',
    `expiresAt` DATETIME NULL COMMENT 'Optional expiration date',
    `lastUsedAt` DATETIME NULL COMMENT 'Last time this key was used',
    `totalCost` DECIMAL(10, 6) NOT NULL DEFAULT 0 COMMENT 'Total cost accumulated (USD)',
    `requestCount` INT NOT NULL DEFAULT 0 COMMENT 'Total number of requests made',
    `createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updatedAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    UNIQUE INDEX `idx_api_key_key` (`key`),
    INDEX `idx_api_key_user` (`userId`),
    INDEX `idx_api_key_type` (`type`),
    INDEX `idx_api_key_status` (`status`),
    CONSTRAINT `fk_api_key_user`
        FOREIGN KEY (`userId`)
        REFERENCES `User` (`id`)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================
-- 2. Create ApiKeyUsageLog table
-- ============================================
CREATE TABLE IF NOT EXISTS `ApiKeyUsageLog` (
    `id` VARCHAR(30) NOT NULL,
    `apiKeyId` VARCHAR(30) NOT NULL,
    `userId` VARCHAR(30) NOT NULL,
    `endpoint` VARCHAR(100) NOT NULL COMMENT 'API endpoint called (e.g., /v1/messages)',
    `modelId` VARCHAR(100) NULL COMMENT 'Model used for this request',
    `inputTokens` INT NOT NULL DEFAULT 0 COMMENT 'Number of input tokens',
    `outputTokens` INT NOT NULL DEFAULT 0 COMMENT 'Number of output tokens',
    `cacheCreationInputTokens` INT NOT NULL DEFAULT 0 COMMENT 'Cache creation tokens (Anthropic)',
    `cacheReadInputTokens` INT NOT NULL DEFAULT 0 COMMENT 'Cache read tokens (Anthropic)',
    `totalCost` DECIMAL(10, 6) NOT NULL DEFAULT 0 COMMENT 'Cost for this request (USD)',
    `requestBody` TEXT NULL COMMENT 'Request body for debugging (optional)',
    `responseStatus` INT NULL COMMENT 'HTTP response status code',
    `errorMessage` TEXT NULL COMMENT 'Error message if request failed',
    `durationMs` INT NULL COMMENT 'Request duration in milliseconds',
    `ipAddress` VARCHAR(45) NULL COMMENT 'Client IP address',
    `userAgent` VARCHAR(255) NULL COMMENT 'Client user agent',
    `createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    INDEX `idx_api_key_usage_key` (`apiKeyId`),
    INDEX `idx_api_key_usage_user` (`userId`),
    INDEX `idx_api_key_usage_model` (`modelId`),
    INDEX `idx_api_key_usage_created` (`createdAt`),
    CONSTRAINT `fk_api_key_usage_key`
        FOREIGN KEY (`apiKeyId`)
        REFERENCES `ApiKey` (`id`)
        ON DELETE CASCADE,
    CONSTRAINT `fk_api_key_usage_user`
        FOREIGN KEY (`userId`)
        REFERENCES `User` (`id`)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================
-- Rollback (if needed)
-- ============================================
-- DROP TABLE IF EXISTS `ApiKeyUsageLog`;
-- DROP TABLE IF EXISTS `ApiKey`;
