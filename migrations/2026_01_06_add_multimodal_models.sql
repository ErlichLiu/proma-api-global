-- Migration: Add Multimodal Models and Speech Usage Tables
-- Date: 2026-01-06
-- Description: Adds support for multimodal models (speech recognition, image generation, etc.)
--              and speech usage logging for billing purposes.

-- ============================================
-- 1. Create MultimodalModel table
-- ============================================
CREATE TABLE IF NOT EXISTS `MultimodalModel` (
    `id` VARCHAR(100) NOT NULL,
    `name` VARCHAR(100) NOT NULL,
    `icon` TEXT NULL,
    `type` VARCHAR(30) NOT NULL COMMENT 'SPEECH_RECOGNITION, SPEECH_GENERATION, IMAGE_GENERATION, VIDEO_GENERATION',
    `providerId` VARCHAR(50) NOT NULL,
    `billingUnit` VARCHAR(20) NOT NULL COMMENT 'HOUR, MINUTE, SECOND, IMAGE, CHARACTER, TOKEN',
    `pricePerUnit` DECIMAL(10, 6) NULL COMMENT 'Price per unit for duration/quantity-based billing',
    `inputPricePer1M` DECIMAL(10, 4) NULL COMMENT 'Input price per 1M tokens (for TOKEN billing)',
    `outputPricePer1M` DECIMAL(10, 4) NULL COMMENT 'Output price per 1M tokens (for TOKEN billing)',
    `isPublic` TINYINT(1) NOT NULL DEFAULT 1,
    `isActive` TINYINT(1) NOT NULL DEFAULT 1,
    `sortOrder` INT NOT NULL DEFAULT 0,
    `metadata` JSON NULL COMMENT 'Extended configuration',
    `createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updatedAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    INDEX `idx_multimodal_model_provider` (`providerId`),
    CONSTRAINT `fk_multimodal_model_provider`
        FOREIGN KEY (`providerId`)
        REFERENCES `Provider` (`id`)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================
-- 2. Create SpeechUsageLog table
-- ============================================
CREATE TABLE IF NOT EXISTS `SpeechUsageLog` (
    `id` VARCHAR(50) NOT NULL,
    `userId` VARCHAR(50) NOT NULL,
    `modelId` VARCHAR(100) NULL,
    `modelName` VARCHAR(100) NOT NULL COMMENT 'Redundant model name for query convenience',
    `durationSeconds` FLOAT NOT NULL,
    `cost` DECIMAL(10, 6) NOT NULL,
    `status` VARCHAR(20) NOT NULL COMMENT 'SUCCESS, FAILED',
    `errorMessage` VARCHAR(500) NULL,
    `createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    INDEX `idx_speech_usage_user` (`userId`),
    INDEX `idx_speech_usage_model` (`modelId`),
    INDEX `idx_speech_usage_created` (`createdAt`),
    CONSTRAINT `fk_speech_usage_user`
        FOREIGN KEY (`userId`)
        REFERENCES `User` (`id`)
        ON DELETE CASCADE,
    CONSTRAINT `fk_speech_usage_model`
        FOREIGN KEY (`modelId`)
        REFERENCES `MultimodalModel` (`id`)
        ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============================================
-- 3. Insert Groq provider (if not exists)
-- ============================================
INSERT IGNORE INTO `Provider` (`id`, `name`, `icon`, `baseUrl`, `isActive`, `sortOrder`)
VALUES ('groq', 'Groq', '/icons/providers/groq.png', 'https://api.groq.com', 1, 100);

-- ============================================
-- 4. Insert initial ASR models
-- ============================================
-- Note: Adjust the providerId if your provider IDs are different

-- Groq Whisper (Default - Non-streaming)
INSERT INTO `MultimodalModel` (
    `id`, `name`, `icon`, `type`, `providerId`,
    `billingUnit`, `pricePerUnit`,
    `isPublic`, `isActive`, `sortOrder`
) VALUES (
    'groq-whisper-large-v3-turbo',
    'Groq Whisper Large v3 Turbo',
    '/icons/models/groq.png',
    'SPEECH_RECOGNITION',
    'groq',       -- Change this to your actual provider ID
    'HOUR',
    0.500000,     -- $0.5 per hour
    1,
    1,
    0
);

-- Doubao ASR (Streaming - Reserved for future)
INSERT INTO `MultimodalModel` (
    `id`, `name`, `icon`, `type`, `providerId`,
    `billingUnit`, `pricePerUnit`,
    `isPublic`, `isActive`, `sortOrder`
) VALUES (
    'doubao-asr-bigmodel',
    '豆包语音识别',
    '/icons/models/doubao.png',
    'SPEECH_RECOGNITION',
    'bytedance',  -- Change this to your actual provider ID
    'HOUR',
    1.000000,     -- $1 per hour
    0,            -- Not public (reserved for future)
    0,            -- Not active yet
    1
);

-- ============================================
-- Rollback (if needed)
-- ============================================
-- DROP TABLE IF EXISTS `SpeechUsageLog`;
-- DROP TABLE IF EXISTS `MultimodalModel`;
