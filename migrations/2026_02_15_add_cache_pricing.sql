-- 添加 Anthropic Prompt Caching 定价字段到 Model 表
-- 用于精确计算 /v1/messages 接口的缓存 token 成本

ALTER TABLE `Model`
    ADD COLUMN `cacheCreationPricePer1M` DECIMAL(10,4) NULL DEFAULT NULL COMMENT 'Cache creation price per 1M tokens (USD)' AFTER `outputPricePer1M`,
    ADD COLUMN `cacheReadPricePer1M` DECIMAL(10,4) NULL DEFAULT NULL COMMENT 'Cache read price per 1M tokens (USD)' AFTER `cacheCreationPricePer1M`;

-- 为 Claude 3.5 Sonnet 补充缓存定价（示例，实际价格请参考官方文档）
-- Cache write (creation): $3.75 per MTok
-- Cache read: $0.30 per MTok
UPDATE `Model`
SET
    `cacheCreationPricePer1M` = 3.7500,
    `cacheReadPricePer1M` = 0.3000
WHERE `id` LIKE '%claude-3%' OR `id` LIKE '%claude-sonnet%' OR `id` LIKE '%claude-opus%';

-- 注意：
-- 1. NULL 表示该模型不支持 Prompt Caching
-- 2. 管理员需要在模型配置中为支持缓存的模型补充定价
-- 3. 如果模型支持缓存但未配置价格，将使用 inputPricePer1M 作为 cacheCreationPricePer1M
