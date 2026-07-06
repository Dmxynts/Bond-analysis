# 债券市场分析与定价系统

基于 Dash + Plotly 构建的中国债券市场交互式分析 Web 应用。

![首页看板](assets/Snipaste_2026-07-06_13-52-30.png)

## 功能模块

| 页面 | 说明 |
|------|------|
| 首页看板 | 收益率曲线概览、关键期限利率、宏观经济指标速览 |
| 债券定价计算 | YTM↔价格双向计算，久期/凸性/DV01 完整风险指标 |
| 收益率曲线分析 | 曲线展示、历史叠加、Nelson-Siegel 拟合、期限/信用/品种利差分析 |
| 风险度量 | VaR 风险价值（历史模拟/参数法/蒙特卡洛）、波动率分析 |
| 骑乘收益模拟 | 沿收益率曲线骑乘策略的收益测算 |
| 债券市场分析 | 现券行情、成交数据、多维度对比 |
| 债券基金分析 | 债基排名、净值走势、基金类型筛选 |
| 宏观数据 | CPI/PPI/PMI/M2/社融/GDP 等宏观指标仪表盘 |

## 技术栈

- **框架**: Dash + Flask
- **前端**: Dash Bootstrap Components + Plotly
- **数据源**: AkShare（中国债券市场数据）
- **数值计算**: NumPy + SciPy（YTM 求解、Nelson-Siegel 拟合、VaR 模拟）

## 快速开始

```bash
# 安装依赖
pip install -r requirements.txt

# 启动应用
python app.py

# 浏览器访问
# http://127.0.0.1:8050
```

所有页面内置样本数据，无需数据源也可离线运行。

## 项目结构

```
├── app.py                  # 应用入口、布局、全局回调
├── components.py           # 共享 UI 组件
├── src/
│   ├── data_fetcher.py     # 数据获取（AkShare + 样本 fallback）
│   ├── bond_calculations.py# 核心计算（YTM/久期/凸性/VaR）
│   ├── yield_curve.py      # 收益率曲线（插值/NS模型/利差）
│   └── visualization.py    # Plotly 图表
├── pages/                  # 各页面模块
│   ├── dashboard.py        # 首页看板
│   ├── pricing.py          # 债券定价
│   ├── yield_curve.py      # 收益率曲线
│   ├── risk.py             # VaR 风险度量
│   ├── rolldown.py         # 骑乘收益
│   ├── bond_analysis.py    # 债券市场分析
│   ├── bond_compare.py     # 债券对比
│   ├── bond_funds.py       # 债券基金
│   └── macro.py            # 宏观数据
├── assets/                 # 静态资源
│   └── style.css           # 自定义样式
└── requirements.txt
```
