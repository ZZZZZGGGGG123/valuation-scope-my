#!/usr/bin/env python3
"""
估值仪表盘 - Python 后端 (芒格多因子估值模型)
纯标准库实现，无需安装任何依赖

估值体系基于查理·芒格《穷查理宝典》投资框架：
  1. 安全边际分析（价格 vs 内在价值）
  2. 多元思维模型评估（PE/PB/ROE/现金流/护城河）
  3. 逆向思维校验（风险因子评分）
  4. 能力圈匹配度
  5. 认知偏差检测
"""
import http.server
import json
import re
import socketserver
import urllib.request
import urllib.parse
import os
import math
from datetime import datetime

PORT = 8080

# ============================================================
# 芒格估值区间（多因子综合评分）
# 评分范围 0-100，基于多因子加权计算
# ============================================================
ZONES = [
    {"name": "深度低估", "score_min": 80, "score_max": 100,
     "action": "强烈买入", "key": "buy_strong",
     "munger_quote": "股价公道的伟大企业，比股价超低的普通企业好。— 当前安全边际充足，可在能力圈内重仓。"},
    {"name": "低估", "score_min": 60, "score_max": 79,
     "action": "分批买入", "key": "buy",
     "munger_quote": "宁肯错过，不要做错。— 估值偏低，建议分批建仓，预留犯错空间。"},
    {"name": "合理偏低", "score_min": 40, "score_max": 59,
     "action": "持有/关注", "key": "hold_watch",
     "munger_quote": "赚大钱的诀窍不在于买进卖出，而在于等待。— 估值合理偏低，耐心持有。"},
    {"name": "合理偏高", "score_min": 20, "score_max": 39,
     "action": "减仓/观望", "key": "reduce",
     "munger_quote": "我能有今天，靠的是不去追求平庸的机会。— 估值偏高，不建议新建仓位。"},
    {"name": "严重高估", "score_min": 0, "score_max": 19,
     "action": "回避", "key": "avoid",
     "munger_quote": "如果我知道我会死在哪里，那我将永远不去那个地方。— 估值过高，坚决回避。"},
]

# ============================================================
# 预设股票 - 含多因子数据
# fair_price: 基于DCF估算的内在价值
# pe_avg: 历史平均PE
# pb_avg: 历史平均PB
# roe: 净资产收益率
# moat_score: 护城河评分 (0-100)
#   - 品牌护城河 (0-25)
#   - 成本优势 (0-25)
#   - 网络效应 (0-25)
#   - 规模经济 (0-25)
# mgmt_score: 管理层评分 (0-100)
# industry: 行业分类
# circle: 是否在通用能力圈内
# ============================================================
PRESET_STOCKS = {
    "sh600519": {
        "name": "贵州茅台", "code": "600519", "exchange": "sh",
        "fair_price": 1520, "pe_avg": 25, "pb_avg": 8, "roe": 30,
        "moat_score": 95, "mgmt_score": 85, "industry": "白酒/消费品",
        "circle": True,
        "moat_detail": {"品牌": 25, "成本": 20, "网络": 15, "规模": 20},
    },
    "sz300308": {
        "name": "中际旭创", "code": "300308", "exchange": "sz",
        "fair_price": 110, "pe_avg": 30, "pb_avg": 4, "roe": 12,
        "moat_score": 60, "mgmt_score": 70, "industry": "光通信/AI算力",
        "circle": False,
        "moat_detail": {"品牌": 10, "成本": 15, "网络": 15, "规模": 20},
    },
    "sz000858": {
        "name": "五粮液", "code": "000858", "exchange": "sz",
        "fair_price": 128, "pe_avg": 22, "pb_avg": 6, "roe": 25,
        "moat_score": 85, "mgmt_score": 80, "industry": "白酒/消费品",
        "circle": True,
        "moat_detail": {"品牌": 22, "成本": 18, "网络": 12, "规模": 18},
    },
    "sh600036": {
        "name": "招商银行", "code": "600036", "exchange": "sh",
        "fair_price": 36, "pe_avg": 8, "pb_avg": 1.2, "roe": 16,
        "moat_score": 78, "mgmt_score": 88, "industry": "银行/金融",
        "circle": True,
        "moat_detail": {"品牌": 18, "成本": 10, "网络": 22, "规模": 20},
    },
    "sh601318": {
        "name": "中国平安", "code": "601318", "exchange": "sh",
        "fair_price": 52, "pe_avg": 10, "pb_avg": 1.5, "roe": 13,
        "moat_score": 72, "mgmt_score": 75, "industry": "保险/金融",
        "circle": True,
        "moat_detail": {"品牌": 18, "成本": 12, "网络": 18, "规模": 20},
    },
    "sz300750": {
        "name": "宁德时代", "code": "300750", "exchange": "sz",
        "fair_price": 210, "pe_avg": 25, "pb_avg": 4, "roe": 18,
        "moat_score": 82, "mgmt_score": 82, "industry": "动力电池/新能源",
        "circle": False,
        "moat_detail": {"品牌": 15, "成本": 22, "网络": 18, "规模": 25},
    },
    "sh600887": {
        "name": "伊利股份", "code": "600887", "exchange": "sh",
        "fair_price": 28, "pe_avg": 20, "pb_avg": 5, "roe": 24,
        "moat_score": 80, "mgmt_score": 78, "industry": "乳制品/消费品",
        "circle": True,
        "moat_detail": {"品牌": 22, "成本": 15, "网络": 18, "规模": 20},
    },
    "sh600900": {
        "name": "长江电力", "code": "600900", "exchange": "sh",
        "fair_price": 28, "pe_avg": 18, "pb_avg": 2.5, "roe": 16,
        "moat_score": 90, "mgmt_score": 80, "industry": "水电/公用事业",
        "circle": True,
        "moat_detail": {"品牌": 10, "成本": 25, "网络": 10, "规模": 25},
    },
    "sz000333": {
        "name": "美的集团", "code": "000333", "exchange": "sz",
        "fair_price": 66, "pe_avg": 14, "pb_avg": 3, "roe": 22,
        "moat_score": 78, "mgmt_score": 82, "industry": "家电/制造",
        "circle": True,
        "moat_detail": {"品牌": 20, "成本": 18, "网络": 12, "规模": 22},
    },
    "sh601899": {
        "name": "紫金矿业", "code": "601899", "exchange": "sh",
        "fair_price": 16, "pe_avg": 15, "pb_avg": 2, "roe": 14,
        "moat_score": 65, "mgmt_score": 72, "industry": "有色金属/矿业",
        "circle": False,
        "moat_detail": {"品牌": 8, "成本": 20, "网络": 8, "规模": 22},
    },
    "sh688981": {
        "name": "中芯国际", "code": "688981", "exchange": "sh",
        "fair_price": 52, "pe_avg": 40, "pb_avg": 3, "roe": 5,
        "moat_score": 55, "mgmt_score": 68, "industry": "半导体/制造",
        "circle": False,
        "moat_detail": {"品牌": 8, "成本": 12, "网络": 8, "规模": 18},
    },
    "sz002415": {
        "name": "海康威视", "code": "002415", "exchange": "sz",
        "fair_price": 34, "pe_avg": 22, "pb_avg": 4, "roe": 20,
        "moat_score": 75, "mgmt_score": 78, "industry": "安防/AI视觉",
        "circle": False,
        "moat_detail": {"品牌": 18, "成本": 15, "网络": 15, "规模": 20},
    },
    "sh600276": {
        "name": "恒瑞医药", "code": "600276", "exchange": "sh",
        "fair_price": 44, "pe_avg": 45, "pb_avg": 5, "roe": 10,
        "moat_score": 70, "mgmt_score": 75, "industry": "医药/创新药",
        "circle": False,
        "moat_detail": {"品牌": 15, "成本": 10, "网络": 10, "规模": 15},
    },
    "sz002594": {
        "name": "比亚迪", "code": "002594", "exchange": "sz",
        "fair_price": 280, "pe_avg": 30, "pb_avg": 4, "roe": 15,
        "moat_score": 80, "mgmt_score": 85, "industry": "新能源汽车",
        "circle": False,
        "moat_detail": {"品牌": 18, "成本": 22, "网络": 15, "规模": 25},
    },
    "sh601857": {
        "name": "中国石油", "code": "601857", "exchange": "sh",
        "fair_price": 10, "pe_avg": 10, "pb_avg": 0.8, "roe": 8,
        "moat_score": 70, "mgmt_score": 60, "industry": "石油/能源",
        "circle": False,
        "moat_detail": {"品牌": 10, "成本": 15, "网络": 10, "规模": 25},
    },
    "sh601398": {
        "name": "工商银行", "code": "601398", "exchange": "sh",
        "fair_price": 7, "pe_avg": 5, "pb_avg": 0.6, "roe": 11,
        "moat_score": 75, "mgmt_score": 65, "industry": "银行/金融",
        "circle": True,
        "moat_detail": {"品牌": 18, "成本": 8, "网络": 22, "规模": 25},
    },
    "sh600585": {
        "name": "海螺水泥", "code": "600585", "exchange": "sh",
        "fair_price": 24, "pe_avg": 8, "pb_avg": 0.9, "roe": 12,
        "moat_score": 65, "mgmt_score": 72, "industry": "建材/水泥",
        "circle": True,
        "moat_detail": {"品牌": 12, "成本": 20, "网络": 8, "规模": 20},
    },
    "sz300059": {
        "name": "东方财富", "code": "300059", "exchange": "sz",
        "fair_price": 16, "pe_avg": 30, "pb_avg": 4, "roe": 14,
        "moat_score": 68, "mgmt_score": 70, "industry": "互联网金融",
        "circle": False,
        "moat_detail": {"品牌": 15, "成本": 10, "网络": 20, "规模": 15},
    },
    "sh688111": {
        "name": "金山办公", "code": "688111", "exchange": "sh",
        "fair_price": 280, "pe_avg": 60, "pb_avg": 8, "roe": 12,
        "moat_score": 72, "mgmt_score": 78, "industry": "软件/SaaS",
        "circle": False,
        "moat_detail": {"品牌": 18, "成本": 10, "网络": 20, "规模": 12},
    },
    "sz000001": {
        "name": "平安银行", "code": "000001", "exchange": "sz",
        "fair_price": 12, "pe_avg": 6, "pb_avg": 0.7, "roe": 10,
        "moat_score": 60, "mgmt_score": 68, "industry": "银行/金融",
        "circle": True,
        "moat_detail": {"品牌": 12, "成本": 8, "网络": 15, "规模": 18},
    },
    "sz002475": {
        "name": "立讯精密", "code": "002475", "exchange": "sz",
        "fair_price": 32, "pe_avg": 22, "pb_avg": 3, "roe": 18,
        "moat_score": 62, "mgmt_score": 72, "industry": "消费电子/制造",
        "circle": False,
        "moat_detail": {"品牌": 8, "成本": 18, "网络": 10, "规模": 20},
    },
    "sh600690": {
        "name": "海尔智家", "code": "600690", "exchange": "sh",
        "fair_price": 28, "pe_avg": 14, "pb_avg": 2.5, "roe": 18,
        "moat_score": 76, "mgmt_score": 80, "industry": "家电/制造",
        "circle": True,
        "moat_detail": {"品牌": 22, "成本": 15, "network": 10, "规模": 20},
    },
    "sh601012": {
        "name": "隆基绿能", "code": "601012", "exchange": "sh",
        "fair_price": 18, "pe_avg": 15, "pb_avg": 2, "roe": 15,
        "moat_score": 68, "mgmt_score": 70, "industry": "光伏/新能源",
        "circle": False,
        "moat_detail": {"品牌": 12, "成本": 20, "网络": 8, "规模": 22},
    },
    "sz002714": {
        "name": "牧原股份", "code": "002714", "exchange": "sz",
        "fair_price": 44, "pe_avg": 15, "pb_avg": 3, "roe": 20,
        "moat_score": 70, "mgmt_score": 75, "industry": "养殖/农业",
        "circle": False,
        "moat_detail": {"品牌": 10, "成本": 22, "网络": 8, "规模": 22},
    },
    "sh600030": {
        "name": "中信证券", "code": "600030", "exchange": "sh",
        "fair_price": 24, "pe_avg": 14, "pb_avg": 1.5, "roe": 10,
        "moat_score": 72, "mgmt_score": 72, "industry": "证券/金融",
        "circle": True,
        "moat_detail": {"品牌": 18, "成本": 8, "网络": 15, "规模": 20},
    },
}

# ============================================================
# 行业 PE/PB 中位数参考（用于行业对比估值）
# ============================================================
INDUSTRY_BENCHMARKS = {
    "白酒/消费品":    {"pe_median": 22, "pb_median": 5},
    "银行/金融":      {"pe_median": 6,  "pb_median": 0.7},
    "保险/金融":      {"pe_median": 10, "pb_median": 1.3},
    "动力电池/新能源": {"pe_median": 25, "pb_median": 3.5},
    "乳制品/消费品":   {"pe_median": 20, "pb_median": 4},
    "水电/公用事业":   {"pe_median": 18, "pb_median": 2},
    "家电/制造":      {"pe_median": 15, "pb_median": 2.5},
    "有色金属/矿业":   {"pe_median": 14, "pb_median": 1.8},
    "半导体/制造":    {"pe_median": 45, "pb_median": 3},
    "安防/AI视觉":   {"pe_median": 25, "pb_median": 3.5},
    "医药/创新药":    {"pe_median": 40, "pb_median": 4},
    "新能源汽车":     {"pe_median": 28, "pb_median": 3.5},
    "石油/能源":      {"pe_median": 10, "pb_median": 0.9},
    "建材/水泥":      {"pe_median": 10, "pb_median": 1},
    "互联网金融":     {"pe_median": 28, "pb_median": 3.5},
    "软件/SaaS":     {"pe_median": 50, "pb_median": 6},
    "消费电子/制造":   {"pe_median": 20, "pb_median": 3},
    "光伏/新能源":    {"pe_median": 18, "pb_median": 2.5},
    "养殖/农业":      {"pe_median": 15, "pb_median": 2.5},
    "证券/金融":      {"pe_median": 15, "pb_median": 1.5},
    "光通信/AI算力":  {"pe_median": 35, "pb_median": 4},
}


# ============================================================
# 工具函数
# ============================================================
def detect_exchange(code):
    if not code or len(code) < 6: return None
    first = code[0]
    if first in "5679": return "sh"
    if first in "0123": return "sz"
    if first == "8": return "bj"
    return "sh"

def extract_stock_code(raw: str):
    cleaned = re.sub(r"^(sh|sz|bj)", "", raw.strip(), flags=re.IGNORECASE).strip()
    if re.fullmatch(r"\d{6}", cleaned): return cleaned
    return None


# ============================================================
# 芒格多因子估值模型 — 核心引擎
# ============================================================

def score_to_label(score, max_score=100):
    """将评分转化为描述"""
    pct = score / max_score
    if pct >= 0.9: return "极优"
    if pct >= 0.75: return "优秀"
    if pct >= 0.6: return "良好"
    if pct >= 0.45: return "一般"
    if pct >= 0.3: return "偏弱"
    return "差"


def calc_safety_margin_score(price, fair_price):
    """
    因子1: 安全边际评分 (权重 30%)
    芒格原则: "买入价格必须低于企业内在价值，留足缓冲"
    安全边际越大 → 分数越高
    """
    if not price or not fair_price or fair_price <= 0:
        return {"score": 0, "label": "无数据", "detail": "无公允价值数据"}

    discount = (fair_price - price) / fair_price  # 正数 = 折价，负数 = 溢价

    if discount >= 0.30:   s, l = 100, "深度折价 (安全边际>30%)"
    elif discount >= 0.20: s, l = 90, "大幅折价 (安全边际20-30%)"
    elif discount >= 0.10: s, l = 75, "适度折价 (安全边际10-20%)"
    elif discount >= 0.00: s, l = 60, "轻微折价 (安全边际0-10%)"
    elif discount >= -0.10: s, l = 40, "轻微溢价"
    elif discount >= -0.20: s, l = 25, "明显溢价 (溢价10-20%)"
    elif discount >= -0.50: s, l = 15, "大幅溢价 (溢价20-50%)"
    else:                   s, l = 5,  "严重溢价 (>50%)"

    return {
        "score": s,
        "label": l,
        "detail": f"内在价值 {fair_price:.2f}，当前价 {price:.2f}，{'折价' if discount>=0 else '溢价'} {abs(discount)*100:.1f}%",
        "discount_pct": round(discount * 100, 1),
    }


def calc_valuation_multiples_score(price, stock_info):
    """
    因子2: 估值倍数评分 (权重 25%)
    芒格原则: "以合理价格买伟大企业"
    对比当前PE/PB与历史均值、行业中位数
    """
    if not stock_info or "pe_avg" not in stock_info:
        return {"score": 50, "label": "无数据", "detail": "无财务数据"}

    pe_avg = stock_info.get("pe_avg", 0)
    pb_avg = stock_info.get("pb_avg", 0)
    industry = stock_info.get("industry", "")
    benchmark = INDUSTRY_BENCHMARKS.get(industry, {"pe_median": 20, "pb_median": 3})

    # 估算当前 PE/PB（基于价格和内在价值推算）
    # 实际应用中应从财报获取EPS/BPS，这里用 fair_price 和行业基准估算
    eps_est = stock_info.get("fair_price", 1) / pe_avg if pe_avg > 0 else 0.1
    bps_est = stock_info.get("fair_price", 1) / pb_avg if pb_avg > 0 else 0.1

    current_pe = price / eps_est if eps_est > 0 else 999
    current_pb = price / bps_est if bps_est > 0 else 999

    # PE 评分 (与历史均值比较)
    pe_ratio = current_pe / pe_avg if pe_avg > 0 else 2
    if pe_ratio <= 0.7:  pe_s = 100
    elif pe_ratio <= 0.85: pe_s = 85
    elif pe_ratio <= 1.0: pe_s = 70
    elif pe_ratio <= 1.2: pe_s = 50
    elif pe_ratio <= 1.5: pe_s = 30
    else: pe_s = 10

    # PB 评分
    pb_ratio = current_pb / pb_avg if pb_avg > 0 else 2
    if pb_ratio <= 0.7:  pb_s = 100
    elif pb_ratio <= 0.85: pb_s = 85
    elif pb_ratio <= 1.0: pb_s = 70
    elif pb_ratio <= 1.2: pb_s = 50
    elif pb_ratio <= 1.5: pb_s = 30
    else: pb_s = 10

    score = int(pe_s * 0.55 + pb_s * 0.45)

    return {
        "score": score,
        "label": score_to_label(score),
        "detail": f"当前PE≈{current_pe:.1f}(历史均值{pe_avg}), PB≈{current_pb:.1f}(历史均值{pb_avg})",
        "pe_ratio": round(pe_ratio, 2),
        "pb_ratio": round(pb_ratio, 2),
        "current_pe": round(current_pe, 1),
        "current_pb": round(current_pb, 1),
    }


def calc_quality_score(stock_info):
    """
    因子3: 企业质量评分 (权重 25%)
    芒格原则: "买优质企业，而非便宜货"
    综合 ROE、护城河、管理层评分
    """
    if not stock_info:
        return {"score": 40, "label": "无数据", "detail": "无企业质量数据"}

    roe = stock_info.get("roe", 10)
    moat = stock_info.get("moat_score", 50)
    mgmt = stock_info.get("mgmt_score", 50)

    # ROE 评分 (0-100)
    if roe >= 25:  roe_s = 100
    elif roe >= 20: roe_s = 85
    elif roe >= 15: roe_s = 70
    elif roe >= 10: roe_s = 50
    elif roe >= 5:  roe_s = 30
    else:           roe_s = 15

    # 加权: ROE 30%, 护城河 40%, 管理层 30%
    score = int(roe_s * 0.30 + moat * 0.40 + mgmt * 0.30)

    return {
        "score": score,
        "label": score_to_label(score),
        "detail": f"ROE={roe}%, 护城河={moat}/100, 管理层={mgmt}/100",
        "roe": roe,
        "moat_score": moat,
        "mgmt_score": mgmt,
    }


def calc_risk_inversion_score(stock_info, price, fair_price):
    """
    因子4: 逆向思维/风险评分 (权重 20%)
    芒格原则: "如果我知道我会死在哪里，那我将永远不去那个地方"
    检查风险因子: 是否在能力圈内、行业风险、估值泡沫程度
    """
    if not stock_info:
        return {"score": 30, "label": "高风险", "detail": "非预设股票，信息不足"}

    score = 100
    risks = []

    # 1. 能力圈检测 (-25)
    if not stock_info.get("circle", False):
        score -= 25
        risks.append("❌ 不在能力圈内: 不懂不碰")

    # 2. 严重溢价检测 (-20)
    if fair_price and fair_price > 0:
        premium = (price - fair_price) / fair_price
        if premium > 0.50:
            score -= 20
            risks.append(f"⚠️ 估值泡沫: 溢价 {premium*100:.0f}%，安全边际为负")
        elif premium > 0.20:
            score -= 10
            risks.append(f"⚠️ 估值偏高: 溢价 {premium*100:.0f}%")

    # 3. 低护城河检测 (-15)
    if stock_info.get("moat_score", 50) < 40:
        score -= 15
        risks.append("⚠️ 护城河薄弱: 竞争优势不明确")

    # 4. 低ROE检测 (-10)
    if stock_info.get("roe", 10) < 8:
        score -= 10
        risks.append("⚠️ ROE偏低: 资本回报率不足")

    score = max(0, min(100, score))

    return {
        "score": score,
        "label": score_to_label(score),
        "detail": "; ".join(risks) if risks else "✅ 未发现重大风险因子",
        "risks": risks,
    }


def calc_cognitive_bias_score(price, prev_close, fair_price):
    """
    因子5: 认知偏差检测 (辅助，不计入总分)
    芒格原则: "投资最大的敌人不是市场，而是自己的心理本能"
    检测当前可能触发哪些误判心理
    """
    biases = []

    # 价格变化检测
    if prev_close and prev_close > 0:
        day_change = (price - prev_close) / prev_close
        if day_change > 0.05:
            biases.append({"bias": "社会认同/从众倾向", "risk": "股价大涨，警惕追涨冲动"})
            biases.append({"bias": "过度乐观", "risk": "单日涨幅>5%，容易高估持续上涨概率"})
        elif day_change < -0.05:
            biases.append({"bias": "厌恶损失", "risk": "单日跌幅>5%，恐慌性卖出冲动"})
            biases.append({"bias": "可得性偏差", "risk": "近期暴跌使负面信息权重过大"})

    # 估值极端检测
    if fair_price and fair_price > 0:
        ratio = price / fair_price
        if ratio > 1.5:
            biases.append({"bias": "确认偏误", "risk": "严重高估时仍持有，警惕自我合理化"})
            biases.append({"bias": "禀赋效应", "risk": "对自己持有的股票主观高估"})
        elif ratio < 0.5:
            biases.append({"bias": "厌恶损失", "risk": "深度折价可能源于悲观过度"})

    if not biases:
        biases.append({"bias": "无", "risk": "当前未检测到显著认知偏差触发因素"})

    return biases


# ============================================================
# 芒格综合估值计算
# ============================================================
def calc_munger_valuation(price, prev_close, stock_info, fair_price_override=None):
    """
    芒格多因子综合估值

    权重分配（基于芒格体系）:
      1. 安全边际     30% — "留足缓冲"
      2. 估值倍数     25% — "合理价格"
      3. 企业质量     25% — "优质企业"
      4. 逆向风险     20% — "先想如何失败"

    总分 0-100 → 映射到 5 个估值区间
    """
    fair_price = fair_price_override if fair_price_override else stock_info.get("fair_price", price * 1.1)

    # 计算各因子
    f1 = calc_safety_margin_score(price, fair_price)
    f2 = calc_valuation_multiples_score(price, stock_info) if stock_info else {"score": 50, "label": "无数据", "detail": ""}
    f3 = calc_quality_score(stock_info) if stock_info else {"score": 40, "label": "无数据", "detail": ""}
    f4 = calc_risk_inversion_score(stock_info, price, fair_price) if stock_info else {"score": 30, "label": "无数据", "detail": ""}
    f5 = calc_cognitive_bias_score(price, prev_close, fair_price)

    # 加权总分
    total = int(
        f1["score"] * 0.30 +
        f2["score"] * 0.25 +
        f3["score"] * 0.25 +
        f4["score"] * 0.20
    )

    # 确定区间
    zone_idx = -1
    current_zone = None
    for i, zone in enumerate(ZONES):
        if zone["score_min"] <= total <= zone["score_max"]:
            zone_idx = i
            current_zone = zone
            break

    return {
        "total_score": total,
        "total_label": score_to_label(total),
        "current_zone_index": zone_idx,
        "current_zone": current_zone,
        "fair_price": round(fair_price, 2),
        "factors": {
            "safety_margin": f1,
            "valuation_multiples": f2,
            "business_quality": f3,
            "risk_inversion": f4,
            "cognitive_biases": f5,
        },
        "weights": {"安全边际": "30%", "估值倍数": "25%", "企业质量": "25%", "逆向风险": "20%"},
        "is_estimated": not bool(stock_info),
    }


# ============================================================
# 行情数据获取
# ============================================================
def fetch_sina_quote(stock_key: str):
    """从腾讯财经获取实时行情（CloudStudio 兼容）"""
    url = f"https://qt.gtimg.cn/q={stock_key}"
    req = urllib.request.Request(url, headers={
        "Referer": "https://finance.qq.com",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            m = re.search(r'"([^"]*)"', raw)
            if not m:
                return None
            parts = m.group(1).split("~")
            if len(parts) < 8:
                return None

            price = float(parts[3])
            open_p = float(parts[5])
            prev = float(parts[4])
            vol = float(parts[6]) * 100  # 手→股

            # 找最高/最低
            high, low = 0.0, float("inf")
            for v_str in parts[7:]:
                try:
                    v = float(v_str)
                except (ValueError, TypeError):
                    continue
                if v <= 0:
                    continue
                if price * 0.5 < v < price * 2:
                    if v > high:
                        high = v
                    if v < low:
                        low = v

            if high == 0:
                high = round(max(price, open_p) * 1.03, 2)
            if low == float("inf"):
                low = round(min(price, open_p) * 0.97, 2)

            return {
                "name": parts[1],
                "open": open_p,
                "prev_close": prev,
                "price": price,
                "high": high,
                "low": low,
                "volume": vol,
            }
    except Exception as e:
        print(f"[fetch] {stock_key} error: {e}")
        return None


# ============================================================
# API 响应构建
# ============================================================
def build_response(stock_key: str, fair_price_override=None):
    quote = fetch_sina_quote(stock_key)
    if not quote:
        return {"error": "无法获取实时行情数据", "stock_key": stock_key}

    stock_info = PRESET_STOCKS.get(stock_key)
    is_preset = bool(stock_info)

    if not stock_info:
        # 非预设股票：构建基本信息
        exchange = stock_key[:2]
        code = stock_key[2:]
        name = quote["name"] if quote["name"] and quote["name"] != code else code
        stock_info = {
            "name": name, "code": code, "exchange": exchange,
            "fair_price": round(quote["price"] * 1.10, 2),
            "pe_avg": 20, "pb_avg": 2, "roe": 10,
            "moat_score": 40, "mgmt_score": 50, "industry": "未知",
            "circle": False, "moat_detail": {},
        }

    # 芒格多因子估值
    valuation = calc_munger_valuation(
        quote["price"], quote["prev_close"], stock_info, fair_price_override
    )

    # 各区间价格带（基于安全边际因子）
    fair_p = valuation["fair_price"]
    zone_ranges = []
    for zone in ZONES:
        zone_ranges.append({
            "name": zone["name"],
            "action": zone["action"],
            "key": zone["key"],
            "munger_quote": zone["munger_quote"],
            "score_range": f"{zone['score_min']}-{zone['score_max']}",
            "price_range_low": round(fair_p * (1 - (100 - zone["score_min"]) / 100), 2),
            "price_range_high": round(fair_p * (1 - (100 - zone["score_max"]) / 100), 2),
        })

    return {
        "stock": {
            "key": stock_key,
            "name": stock_info["name"],
            "code": stock_info["code"],
            "exchange": stock_info["exchange"],
            "industry": stock_info.get("industry", ""),
            "in_circle": stock_info.get("circle", False),
        },
        "quote": {
            "price": quote["price"],
            "open": quote["open"],
            "prev_close": quote["prev_close"],
            "high": quote["high"],
            "low": quote["low"],
            "volume": quote["volume"],
            "change": round(quote["price"] - quote["prev_close"], 2),
            "change_pct": round((quote["price"] - quote["prev_close"]) / quote["prev_close"] * 100, 2) if quote["prev_close"] else 0,
        },
        "valuation": valuation,
        "zone_ranges": zone_ranges,
        "is_preset": is_preset,
        "timestamp": datetime.now().isoformat(),
    }


# ============================================================
# HTTP 处理器
# ============================================================
PUBLIC_DIR = os.path.dirname(os.path.abspath(__file__))
MIME_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml",
}

class ValuationHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {args[0]}")

    def _add_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, data, status=200):
        self.send_response(status); self._add_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-cache"); self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _send_static(self, filepath):
        try:
            with open(filepath, "rb") as f: content = f.read()
            ext = os.path.splitext(filepath)[1]
            self.send_response(200); self._add_cors()
            self.send_header("Content-Type", MIME_TYPES.get(ext, "application/octet-stream"))
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.end_headers(); self.wfile.write(content)
        except FileNotFoundError:
            self.send_response(404); self._add_cors()
            self.send_header("Content-Type", "text/plain"); self.end_headers()
            self.wfile.write(b"Not found")

    def do_HEAD(self):
        """CloudStudio 健康检查用"""
        self.send_response(200); self._add_cors()
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def do_OPTIONS(self):
        self.send_response(204); self._add_cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type"); self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        pathname = parsed.path
        params = urllib.parse.parse_qs(parsed.query)

        if pathname == "/api/quote":
            code = params.get("code", [None])[0]
            if not code: self._send_json({"error": "缺少 code 参数"}, 400); return
            fair_price = params.get("fair_price", [None])[0]
            if fair_price:
                try: fair_price = float(fair_price)
                except ValueError: fair_price = None
            data = build_response(code, fair_price)
            self._send_json(data)
            return

        if pathname == "/api/search":
            q = params.get("q", [""])[0].strip().lower()
            results = []
            for key, info in PRESET_STOCKS.items():
                if q in key or q in info["code"] or q in info["name"]:
                    results.append({"key": key, "name": info["name"], "code": info["code"], "industry": info.get("industry", "")})
            if not results:
                code = extract_stock_code(q)
                if code:
                    exchange = detect_exchange(code)
                    results.append({"key": f"{exchange}{code}", "name": f"股票 {code}", "code": code, "hint": "非预设股票"})
            self._send_json({"results": results, "query": q})
            return

        if pathname == "/" or pathname == "/index.html":
            self._send_static(os.path.join(PUBLIC_DIR, "index.html"))
            return

        self._send_static(os.path.join(PUBLIC_DIR, pathname.lstrip("/")))


# ============================================================
# 启动
# ============================================================
if __name__ == "__main__":
    with socketserver.ThreadingTCPServer(("0.0.0.0", PORT), ValuationHandler) as httpd:
        print(f"\n{'='*55}")
        print(f"  芒格多因子估值仪表盘")
        print(f"  基于《穷查理宝典》投资框架")
        print(f"  URL:  http://localhost:{PORT}/")
        print(f"  Ctrl+C 停止")
        print(f"{'='*55}\n")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止")
