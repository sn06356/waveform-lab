# 测试说明

本目录包含课程实验平台后端（`backend/`）的 pytest 单元测试。

## 测试结构

```
tests/
├── conftest.py                              # pytest 配置与内存 SQLite fixture
└── backend/apis/
    └── test_waveform_service.py             # 课程加载/切换、逐项确认门槛、Atlas 真实仪器采集、报告批改
```

## 运行测试

在项目根目录使用项目 `.venv`：

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --no-cov
```

`-p no:cacheprovider` 用于避免受限环境下写入 `.pytest_cache` 失败；`--no-cov` 可选，用于跳过覆盖率统计。默认 `addopts` 仍包含 `--cov=backend`，CI 中可不加 `--no-cov`。

## 测试覆盖

- 预习题需先观看微课，`< 80%` 时讲解错题，通过后进入准备步骤；
- 器材/接线清单与测量前操作项必须逐项勾选，全部 required 项完成后 `complete_checklist` 才允许进入下一步；
- 真实仪器完整流程（Fake Atlas）：RC 桥式正弦波振荡电路、方波/三角波发生器、正反馈系数、更换电阻、更换 TL084、报告占位退回与合格报告通过；
- 仪器采集：FakeAtlas 断言全部仪器读写经 Atlas Action、会话成对释放、电源命令、DMM 交流优先、无示波器时明确报错不伪造；
- 课程仓库：加载内置课程、导入新课程、按课程分别持久化进度。
