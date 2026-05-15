---
name: sonarqube
description: SonarQube 代码质检辅助工具。通过本地 Python 脚本调用 SonarQube Web API，自动推断当前分支与 pom.xml 项目名，查询质量阈、问题列表、规则详情，并尝试自动修复代码。仅通过手动调用 `/sonarqube` 唤起，不在编码过程中自动触发。
---

# SonarQube 代码质检

**所有 API 调用都必须通过 `scripts/sonar_client.py` 执行，不要手工构造 HTTP 请求。** 脚本内置 SonarQube 地址和 Token，已对响应做精简（过滤无关字段、清理 HTML），可显著降低 Agent token 消耗。

## 快速开始

用户唤起 `/sonarqube` 时，默认执行一键质检：

```bash
python scripts/sonar_client.py report
```

脚本自动完成：获取当前 git 分支 → 从 `pom.xml` 提取 `artifactId`（跳过 parent，去除 `-cloud` 后缀）→ 查询质量阈、核心度量、Top 问题 → 返回精简 JSON。

## 命令速查

| 命令 | 说明 | 关键参数 |
|------|------|----------|
| `project-info` | 推断当前分支 + 项目 Key | — |
| `report` | 一键质检报告（推荐入口） | `--mr` `--limit` |
| `qualitygate` | 质量阈状态 | `--project` `--branch` |
| `issues` | 问题列表 | `--project` `--branch` `--severities` `--ps` |
| `rule` | 规则详情（清理 HTML） | `--key` |
| `measures` | 度量指标 | `--project` `--branch` `--metrics` |
| `branches` / `pull-requests` | 分支 / PR 列表 | `--project` |
| `sonar-pr` | 匹配当前分支的 PR ID | — |

脚本路径：`scripts/sonar_client.py`（相对于 skill 目录）

## 使用流程

### 1. 一键质检

```bash
python scripts/sonar_client.py report --limit 30    # 按分支查询
python scripts/sonar_client.py report --mr            # 按 PullRequest 查询
```

返回 `qualityGate` / `measures` / `topIssues`（含 rule、severity、component、line、message）。

### 2. 按需查询规则

```bash
python scripts/sonar_client.py rule --key java:S1488
```

### 3. 定位并修复代码

根据 issue 的 `component` 和 `line` 定位代码，结合规则描述尝试自动修复。

**可自动修复：** 未使用 import、空 catch 块、`==` 比较字符串、资源未关闭、魔法数字、命名不规范。
**需人工确认：** 架构调整、复杂逻辑重构、涉及业务理解的问题。

### 4. 输出质检报告

格式参考（按需生成）：

```
## 质量阈: 通过/未通过 | 失败项: xxx
## 核心指标: Bug x | 漏洞 x | 异味 x | 覆盖率 x% | 重复率 x%
## 已修复 x 个 | 待人工确认 x 个
```

## 注意事项

- 脚本输出为 JSON，可直接解析使用
- `issues`/`report` 已过滤无关字段，单条 issue 仅保留 `key/rule/severity/type/component/line/message/status`
- `rule` 已剥离 HTML 标签，描述截断 1500 字符
- 若脚本报 `_error: true`，检查 `projectKey`/`branch` 参数或网络连通性
- 自动修复前务必读取原文件上下文；修复后建议本地编译验证

## 环境变量

| 变量 | 说明 | 默认值                             |
|------|------|---------------------------------|
| `SONAR_BASE_URL` | SonarQube 服务地址 | `http://dev.sonarqube.com:9001` |
| `SONAR_TOKEN` | 认证 Token | 内置默认值                           |