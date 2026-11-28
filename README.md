# 岩土工程勘察数据管理系统

岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 项目登记 | `project_register` | 勘察项目 | 项目编号、项目名称、工程地点 |
| 钻孔记录 | `borehole_record` | 钻孔档案 | 钻孔编号、所属项目、钻孔深度 |
| 地层划分 | `stratum_layer` | 地层记录 | 所属钻孔、层序编号、层底深度 |
| 土样采集 | `soil_sample` | 土样档案 | 样品编号、取样钻孔、取样深度 |
| 室内试验 | `lab_test` | 试验记录 | 试验编号、样品编号、试验项目 |
| 原位测试 | `in_situ_test` | 测试记录 | 测试编号、测试钻孔、测试类型 |
| 岩样鉴定 | `rock_sample` | 岩样档案 | 岩样编号、取样钻孔、岩石名称 |
| 水文观测 | `groundwater_obs` | 水文记录 | 钻孔编号、初见水位、稳定水位 |
| 钻探日志 | `drilling_log` | 钻探记录 | 钻孔编号、钻进回次、进尺深度 |
| 测绘布点 | `survey_point` | 测点档案 | 测点编号、所属项目、坐标X |
| 剖面图编绘 | `profile_section` | 剖面资料 | 剖面编号、所属项目、剖面起点 |
| 承载力分析 | `bearing_capacity` | 分析结果 | 分析对象、持力层深度、承载力特征值 |
| 物探测试 | `seismic_survey` | 物探数据 | 测线编号、测试方法、测线长度 |
| 参数统计 | `parameter_stat` | 统计成果 | 统计范围、参数名称、样本数量 |
| 勘察报告 | `survey_report` | 报告编制 | 报告编号、所属项目、报告章节 |
| 质量审查 | `quality_check` | 审查记录 | 审查对象、审查类型、审查标准 |
| 仪器标定 | `equipment_calib` | 标定记录 | 仪器名称、仪器编号、标定证号、标定日期、有效期至 |
| 仪器准用凭证 | `equipment_permit` | 准用凭证 | 凭证编号、试验编号、仪器编号、标定证号、准用开始/结束 |
| 数据归档 | `data_archive` | 归档档案 | 归档对象、归档类型、数据量 |

## 约定

- 全部模块共享前端工作台和一套资源路由。各模块的业务规则位于 `backend/app/services/`。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 室内试验仪器准用凭证

室内试验开始试验时不再无条件流转状态，而是先取得**仪器准用凭证**（可随报告送审），
由 `app/services/equipment_permit.py` 集中承载规则：

| 接口 | 作用 |
| --- | --- |
| `POST /api/lab-tests/{id}/permits` | 按预约仪器与时段申请准用凭证 |
| `GET  /api/lab-tests/{id}/permits` | 回查该试验全部凭证（含已作废旧回执） |
| `POST /api/lab-tests/{id}/start` | 办理开始试验，核验标定有效期与同机时段占用 |
| `POST /api/lab-tests/{id}/reschedule` | 改约备用仪器，旧凭证作废并签发新凭证 |
| `POST /api/lab-tests/{id}/submit-report` | 提交报告，按实际仪器和当次标定核验并冻结证号 |

关键规则：

- 仪器在预约时段没有合格、在有效期内的标定（如 G01 标定 18:00 到期而预约跨时），不准开始试验。
- 同一台仪器同一重叠时段只允许一笔试验占用，并发受理只放行一笔，另一笔拿到明确拒绝结果后改约。
- 即使仪器名称相同，也只能使用本仪器编号对应的标定证件，禁止跨仪器串用证件。
- 同一份报告重复申请只生效一张凭证；改用新仪器后不得冒用旧仪器回执，须先改约取得新凭证。
- 提交报告按实际采用的仪器和标定期核验，证号冻结进报告；已签发报告保留当时证号，
  后补的新标定不得给旧报告重新署证。

前端「试验准用办理」页（路由 `/lab-permit`）提供开始试验、改约备用仪器、提交报告和凭证回查操作。
