# 发票流

财务从电子税务局导出原始Excel，在简道云上传；一个阿里云FC函数异步解析、过滤、去重、清洗，再将明细和处理结果回填简道云。采购合同匹配、发票数更新及红冲处理由下游同事负责。

## 当前状态

- 当前源码包含2026-10-28流程发起改动：仅正式“发票明细”新增时设置`is_start_workflow=true`，过滤及重复明细保持false。2026-11-02重新运行60项本地测试全部通过。
- 已实现27个模糊关键词、132个精确商品名称、1家特例销方，以及4.7公司基础表内部销方过滤。全部适用的过滤原因逐条换行展示。
- 2026-10-28官方API核验正式表单ID未变，仍为`6a991532681ad2e3dc624e14`。用户于2026-10-19确认的是此前过滤版本部署；最新流程版本的部署、流程启用与实际发起尚未确认。具体状态和待办见[项目现状](docs/项目现状.md)。

## 工作链路

```text
财务提交最多20个Excel附件
→ 简道云数据推送
→ invoice-cleaner start快速受理
→ 同一函数异步worker
→ 工作表结构识别、文件去重、过滤、发票号查重、初步清洗
→ 正式 / 过滤 / 重复三类明细与任务汇总
→ 有新增明细时向下游发送批次ID
→ 财务查看结果并确认提交
```

原始附件长期保存在简道云，FC仅使用临时磁盘；本项目不依赖RDS、OSS或NAS。

## 文档入口

| 用途 | 文档 |
|---|---|
| 已完成能力、部署证据与后续待办 | [项目现状](docs/项目现状.md) |
| 环境变量、部署、简道云流程与排错 | [FC部署说明](invoice-cleaner/README.md) |
| 三份配置、内部公司名单、分流统计规则 | [过滤名单维护说明](docs/发票过滤名单接入说明.md) |
| 初期业务约定与表单字段设计，保留作历史参考 | [实施方案](docs/plans/2026-09-02-发票上传与初步清洗实施方案.md) |
| 初期开发任务拆解，保留作历史参考 | [FC实施计划](docs/plans/2026-09-04-发票清洗FC函数实施计划.md) |

## 本地开发

```bash
cd invoice-cleaner
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
PATH="$PWD/.venv/bin:$PATH" bash build_deploy_zip.sh
```

运行时使用Python 3.12，入口为`index.handler`。构建生成`invoice-cleaner/dist/invoice-cleaner.zip`，上传FC后部署。环境变量模板为[invoice-cleaner/.env.example](invoice-cleaner/.env.example)；真实密钥只在FC配置，不提交GitHub。

仓库保存源码、测试、构建脚本、三份生效过滤配置和项目文档。原始发票、供应商导出、分析快照、本地虚拟环境及生成的ZIP不纳入Git版本控制。修改代码和推送GitHub不会自动部署FC，也不会回写历史发票。
