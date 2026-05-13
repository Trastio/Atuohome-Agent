# Skill Loading Specification

## Purpose
定义专业知识按需加载机制，增强 LLM 的分析能力而不限制思维方向。Skill Loading 是"知识增强"而非"思维限制"——LLM 自主决定是否使用。

## Requirements

### Requirement: 技能文件管理

系统 SHALL 扫描 `skills/` 目录下所有 `SKILL.md` 文件，解析 YAML frontmatter（name、description、tags）和 body。

系统 SHALL 在 SkillLoader 初始化时一次性加载所有技能元数据。

系统 SHALL 支持通过 `get_descriptions()` 返回技能索引列表（name + description），用于工具描述。

系统 SHALL 支持通过 `get_content(name)` 返回技能完整内容，在 load_skill 工具返回时使用。当技能不存在时，返回错误信息并列出所有可用技能名。

#### Scenario: 扫描技能目录

- **WHEN** SkillLoader 初始化
- **THEN** 扫描 `skills/*/SKILL.md`，解析 frontmatter，建立 name→{meta, body, path} 映射

#### Scenario: 技能不存在

- **WHEN** 调用 `get_content("nonexistent")`
- **THEN** 返回 "错误：未知技能 'nonexistent'。可用技能：automotive, market, config, decision"

### Requirement: load_skill 工具

系统 SHALL 提供 `load_skill` 工具，在四种 Agent 模式下均可用（tags 包含 chat, compare, decision, market_analysis）。

`load_skill` 工具的描述 SHALL 只说明"可能有用"，不使用"必须""应该"等强制语气，避免类似 mode 的锁定风险。

System Prompt SHALL NOT 包含 skill 相关的引导信息。所有引导信息 SHALL 仅在工具描述中。

#### Scenario: LLM 自主加载专业知识

- **WHEN** 用户问"元UP的60.48kWh电池算什么水平"
- **THEN** LLM 自主判断需要专业知识，调用 `load_skill("automotive")`，获得电池容量分级标准后回答

#### Scenario: LLM 跳过 skill 直接回答

- **WHEN** 用户问"元UP续航多少"
- **THEN** LLM 判断可直接查配置回答，调用 `get_config` 而非 `load_skill`

#### Scenario: 不同表述选择不同路径

- **WHEN** 10次不同表述的相似问题
- **THEN** LLM 的工具调用路径存在自然变化（有时用 skill，有时不用），不出现路径固化

### Requirement: 技能文件格式

每个技能文件 SHALL 使用 YAML frontmatter 格式：

```markdown
---
name: 技能名称
description: 一行描述
tags: [标签列表]
---

技能正文（Markdown 格式的专业知识）
```

系统 SHALL 提供以下默认技能文件：

| 技能名 | 覆盖内容 |
|--------|---------|
| `automotive` | 电池续航计算方法、性能参数解读、配置要点分析 |
| `market` | 市场分析方法、竞品对比框架、销量数据解读 |
| `config` | 配置对比维度、差异识别方法、关键参数说明 |
| `decision` | 购车决策框架、评分标准、推荐逻辑 |
