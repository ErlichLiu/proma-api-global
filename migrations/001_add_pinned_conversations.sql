-- Migration: Add Pinned Conversations Feature
-- Created: 2026-01-08
-- Description: Creates PinnedFolder table and adds pinned fields to Conversation table

-- Step 1: Create PinnedFolder table
CREATE TABLE IF NOT EXISTS `PinnedFolder` (
  `id` VARCHAR(30) NOT NULL,
  `name` VARCHAR(100) NOT NULL,
  `userId` VARCHAR(30) NOT NULL,
  `order` INT DEFAULT 0,
  `createdAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updatedAt` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  INDEX `ix_PinnedFolder_userId` (`userId`),
  CONSTRAINT `fk_pinnedfolder_user` FOREIGN KEY (`userId`) REFERENCES `User` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Step 2: Add pinned fields to Conversation table
ALTER TABLE `Conversation`
  ADD COLUMN `isPinned` BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN `pinnedAt` DATETIME NULL,
  ADD COLUMN `folderId` VARCHAR(30) NULL;

-- Step 3: Add indexes for performance
ALTER TABLE `Conversation`
  ADD INDEX `ix_Conversation_isPinned` (`isPinned`),
  ADD INDEX `ix_Conversation_pinnedAt` (`pinnedAt`),
  ADD INDEX `ix_Conversation_folderId` (`folderId`);

-- Step 4: Add foreign key constraint
ALTER TABLE `Conversation`
  ADD CONSTRAINT `fk_conversation_folder` FOREIGN KEY (`folderId`) REFERENCES `PinnedFolder` (`id`) ON DELETE SET NULL;

-- Rollback SQL (if needed):
-- ALTER TABLE `Conversation` DROP FOREIGN KEY `fk_conversation_folder`;
-- ALTER TABLE `Conversation` DROP INDEX `ix_Conversation_folderId`;
-- ALTER TABLE `Conversation` DROP INDEX `ix_Conversation_pinnedAt`;
-- ALTER TABLE `Conversation` DROP INDEX `ix_Conversation_isPinned`;
-- ALTER TABLE `Conversation` DROP COLUMN `folderId`;
-- ALTER TABLE `Conversation` DROP COLUMN `pinnedAt`;
-- ALTER TABLE `Conversation` DROP COLUMN `isPinned`;
-- DROP TABLE `PinnedFolder`;
