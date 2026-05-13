## 1. 口碑采集系统改造

- [x] 1.1 适配汽车之家口碑页面 Next.js SPA 重构：更新 URL 格式（移除 /koubei/）
- [x] 1.2 更新 CSS 选择器：适配哈希化类名（满意/不满意区块、评分、日期等）
- [x] 1.3 实现 AJAX API 采集通道：直接调用 club.app.autohome.com.cn 口碑列表 API
- [x] 1.4 实现 HTML 解析降级通道：AJAX API 失败时使用 Playwright 渲染 + 解析
- [x] 1.5 修复日期格式解析：支持多种日期格式（YYYY年MM月DD日、YYYY-MM-DD 等）
- [x] 1.6 修复数据库初始化问题：确保采集前调用 init_db()

## 2. 自动关键词标签提取

- [x] 2.1 实现 `extract_tags()` 函数：基于预定义关键词词典从口碑原文提取买点/槽点标签
- [x] 2.2 实现情感过滤：正面标签不出现在槽点中，负面标签不出现在买点中
- [x] 2.3 集成到采集流程：采集时自动调用 extract_tags() 生成 ReviewTag
- [x] 2.4 集成到分析工具：get_review_analysis 在 ReviewTag 为空时自动从原文实时提取关键词标签

## 3. 反爬标签清理

- [x] 3.1 实现参数名/值中的 HTML 反爬标签清理（`_clean_anti_scraping` 方法）
- [x] 3.2 处理 AJAX API 响应中的 `<pre>` 标签包裹问题

## 4. 口碑分析工具完善

- [x] 4.1 修复 `get_review_analysis` 工具：ReviewTag 为空时自动降级到关键词提取
- [x] 4.2 修复 `search_reviews` 工具：在 OwnerReview 表中全文搜索
- [x] 4.3 修复 `fetch_reviews` 工具：AJAX API + HTML 解析双通道

## 5. 数据验证

- [x] 5.1 验证启源Q05口碑采集：成功采集 180 条完整口碑
- [x] 5.2 验证口碑分析：买点/槽点 Top5 关键词提取正确
- [x] 5.3 验证关键词搜索：特定关键词口碑片段检索正确
