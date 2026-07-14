# AI Agent 驱动的森林防火智能监测运维系统

遵循 **Agent 范式**（Observe → Think → Act → Report）的自主监测运维系统，用于森林防火场景的自动化感知、评估与应急响应。

## 技术栈

`Python` `AI Agent 架构` `Flask` `SQLite` `ECharts` `WebSocket` `Pytest` `YAML`

## Agent 流水线架构

```
SensorHub（感知）→ FireRiskAssessor（评估）→ SmokeFireDetector（检测）
       ↓                      ↓                      ↓
   数据采集               FWI 风险评估           烟火识别
                          ↓                      ↓
                    AlertManager（告警）→ AutoResponder（响应）→ ReportGenerator（报告）
```

## 六阶段 Agent 自主决策流水线

| 阶段 | 模块 | 职责 |
|------|------|------|
| 🔍 感知 | SensorHub | 多源传感器数据融合采集（气象/土壤/视频帧） |
| 🧠 评估 | FireRiskAssessor | FRI 综合火险指数，6 因子加权，5 级风险评级 |
| 👁 检测 | SmokeFireDetector | 多特征联合烟火识别，4 级状态流转 |
| 🚨 告警 | AlertManager | 分级告警、冷却去重、Rate Limiter、自动升级 |
| ⚡ 响应 | AutoResponder | 预定义响应动作链自动执行 |
| 📊 报告 | ReportGenerator | 日报/周报自动生成 |

## 核心特性

- **FWI 火险模型**：融合加拿大 FWI 指数 + Nesterov 干旱指数，温度/湿度/风速/干旱天数/土壤湿度/烟火检测 6 因子加权
- **多状态检测引擎**：正常→疑似烟雾→疑似火焰→确认火情，预留 YOLO 视觉模型接入
- **分级告警与升级**：4 级告警 → 冷却去重 → Rate Limiter → 持续高风险自动 Escalation
- **Web 仪表盘**：Flask API + WebSocket 实时推送 + 可视化展示

## 项目结构

```
├── core/              # 核心引擎
│   ├── collector.py   # 数据采集（SensorHub）
│   ├── assessor.py    # 火险评估（FireRiskAssessor）
│   ├── detector.py    # 烟火检测（SmokeFireDetector）
│   ├── alerter.py     # 告警管理（AlertManager）
│   ├── responder.py   # 自动响应（AutoResponder）
│   └── reporter.py    # 报告生成（ReportGenerator）
├── api/               # Flask API 路由
├── models/            # 数据模型（dataclass + SQLite ORM）
├── web/               # Web 仪表盘
├── config/            # YAML 配置文件
├── tests/             # Pytest 单元测试
└── main.py            # CLI 入口
```

## 快速开始

```bash
pip install -r requirements.txt

# 单次采集
python main.py collect

# 启动 API + Web 仪表盘
python main.py api

# 循环监测（默认 5s 间隔）
python main.py run 5

# 运行测试
python main.py test
```

## 开发说明

项目全程使用 Claude Code 辅助架构设计、算法调试与测试用例编写，开发周期缩短约 50%。

---

🤖 部分代码由 Claude Code 辅助生成
