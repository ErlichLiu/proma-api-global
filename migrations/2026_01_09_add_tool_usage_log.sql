-- Migration: Add Tool Usage Log Table
-- Date: 2026-01-09
-- Description: Adds support for tracking tool call usage (web search, etc.)
--              for billing and analytics purposes.

-- ============================================
-- 1. Create ToolUsageLog table
-- ============================================
CREATE TABLE IF NOT EXISTS `ToolUsageLog` (
    `id` VARCHAR(30) NOT NULL,
    `userId` VARCHAR(30) NOT NULL,
    `conversationId` VARCHAR(30) NULL,
    `toolName` VARCHAR(50) NOT NULL COMMENT 'Tool name: tavily_search, image_generation, etc.',
    `toolInput` TEXT NULL COMMENT 'JSON string of tool input parameters',
    `cost` DECIMAL(10, 4) NOT NULL COMMENT 'Cost charged for this tool call',
    `createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    INDEX `idx_tool_usage_user` (`userId`),
    INDEX `idx_tool_usage_tool` (`toolName`),
    INDEX `idx_tool_usage_created` (`createdAt`),
    CONSTRAINT `fk_tool_usage_user`
        FOREIGN KEY (`userId`)
        REFERENCES `User` (`id`)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================
-- Rollback (if needed)
-- ============================================
-- DROP TABLE IF EXISTS `ToolUsageLog`;
