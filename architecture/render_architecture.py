"""Render the ontology-agent architecture diagrams to PNG.

The diagrams are drawn programmatically so the layout stays deterministic and
the Chinese labels keep a consistent type scale. Run from the repository root:

    python architecture/render_architecture.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCALE = 2
OUT_DIR = Path(__file__).resolve().parent

FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BD = r"C:\Windows\Fonts\msyhbd.ttc"

PALETTE = {
    "client": ("#EAF2FE", "#8FB8EA"),
    "api": ("#EEF7EC", "#8FC489"),
    "agent": ("#FFF4E5", "#E8B166"),
    "core": ("#F3ECFB", "#A98BD8"),
    "data": ("#F2F3F5", "#AEB4BE"),
    "side": ("#E9F7F8", "#79BFC6"),
    "legacy": ("#F7F5FA", "#9B8BB4"),
}

INK = "#1F2937"
INK2 = "#475569"
INK3 = "#6B7280"
LINE = "#5B6470"
BAND_FILL = "#FBFCFE"
BAND_LINE = "#E4E7EC"


class Canvas:
    def __init__(self, width: float, height: float) -> None:
        self.w, self.h = width, height
        self.img = Image.new("RGB", (int(width * SCALE), int(height * SCALE)), "#FFFFFF")
        self.d = ImageDraw.Draw(self.img)
        self._fonts: dict[tuple[float, bool], ImageFont.FreeTypeFont] = {}
        self.warnings: list[str] = []

    # ---------- primitives ----------
    def font(self, size: float, bold: bool = False) -> ImageFont.FreeTypeFont:
        key = (size, bold)
        if key not in self._fonts:
            path = FONT_BD if bold else FONT_REG
            try:
                self._fonts[key] = ImageFont.truetype(path, int(size * SCALE), index=0)
            except OSError:
                self._fonts[key] = ImageFont.truetype(r"C:\Windows\Fonts\simhei.ttf", int(size * SCALE))
        return self._fonts[key]

    def text_w(self, s: str, size: float, bold: bool = False) -> float:
        return self.d.textlength(s, font=self.font(size, bold)) / SCALE

    def text(self, x, y, s, size=12, color=INK, bold=False, anchor="la") -> float:
        self.d.text((x * SCALE, y * SCALE), s, font=self.font(size, bold), fill=color, anchor=anchor)
        return self.text_w(s, size, bold)

    def _rr_points(self, x0, y0, x1, y1, r):
        r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
        pts = [(x0 + r, y0), (x1 - r, y0)]
        corners = [
            (x1 - r, y0 + r, -90, 0),
            (x1 - r, y1 - r, 0, 90),
            (x0 + r, y1 - r, 90, 180),
            (x0 + r, y0 + r, 180, 270),
        ]
        for cx, cy, a0, a1 in corners:
            steps = max(2, int(abs(a1 - a0) / 12))
            for i in range(steps + 1):
                a = math.radians(a0 + (a1 - a0) * i / steps)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        pts.append((x0, y0 + r))
        return pts

    def box(self, x0, y0, x1, y1, fill=None, outline=None, width=1.2, r=9, dashed=False):
        if not dashed:
            self.d.rounded_rectangle(
                [x0 * SCALE, y0 * SCALE, x1 * SCALE, y1 * SCALE],
                radius=r * SCALE, fill=fill, outline=outline,
                width=max(1, int(width * SCALE)),
            )
            return
        if fill:
            self.d.rounded_rectangle(
                [x0 * SCALE, y0 * SCALE, x1 * SCALE, y1 * SCALE], radius=r * SCALE, fill=fill
            )
        pts = self._rr_points(x0, y0, x1, y1, r)
        self._dash_path(pts + [pts[0]], outline or LINE, width)

    def _dash_path(self, pts, color, width=1.2, on=6.0, off=4.0):
        phase = 0.0
        drawing = True
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            seg = math.hypot(x1 - x0, y1 - y0)
            if seg == 0:
                continue
            t = 0.0
            while t < seg:
                remaining = (on if drawing else off) - phase
                step = min(remaining, seg - t)
                if drawing:
                    a, b = t / seg, (t + step) / seg
                    self.d.line(
                        [(x0 + (x1 - x0) * a) * SCALE, (y0 + (y1 - y0) * a) * SCALE,
                         (x0 + (x1 - x0) * b) * SCALE, (y0 + (y1 - y0) * b) * SCALE],
                        fill=color, width=max(1, int(width * SCALE)),
                    )
                t += step
                phase += step
                if phase >= (on if drawing else off) - 1e-6:
                    phase = 0.0
                    drawing = not drawing

    def band(self, x0, y0, x1, y1, label, color, note=None):
        self.box(x0, y0, x1, y1, fill=BAND_FILL, outline=BAND_LINE, width=1.2, r=14)
        self.d.rounded_rectangle(
            [x0 * SCALE, y0 * SCALE, (x0 + 4) * SCALE, y1 * SCALE], radius=2 * SCALE, fill=color
        )
        if label:
            self.text(x0 + 18, y0 + 11, label, size=13.5, bold=True, color="#334155")
            if note:
                x = x0 + 18 + self.text_w(label, 13.5, True) + 12
                self.text(x, y0 + 12.5, note, size=10.5, color=INK3)
        elif note:
            self.text(x0 + 18, y0 + 11, note, size=10.5, color="#334155")

    def card(self, x0, y0, x1, y1, title, lines=(), kind="api", dashed=False,
             title_size=13, body_size=11, sub=None, tag=None):
        fill, edge = PALETTE[kind]
        self.box(x0, y0, x1, y1, fill=fill, outline=edge, width=1.3, r=9, dashed=dashed)
        pad = 13
        inner = (x1 - x0) - pad * 2
        lh_title = title_size * 1.5
        lh_body = body_size * 1.55
        total = lh_title + (len(lines) * lh_body if lines else 0) + (6 if lines else 0)
        y = y0 + max(9, ((y1 - y0) - total) / 2)

        width_title = self.text_w(title, title_size, True)
        self.text(x0 + pad, y, title, size=title_size, bold=True, color=INK)
        if sub:
            self.text(x0 + pad + width_title + 8, y + 3, sub, size=9.5, color="#64748B")
        if tag:
            tw = self.text_w(tag, 9)
            self.box(x1 - pad - tw - 10, y + 1.5, x1 - pad, y + title_size * 1.3,
                     fill="#FFFFFF", outline=edge, width=1, r=5)
            self.text(x1 - pad - tw - 5, y + 3.4, tag, size=9, color="#64748B")
        y += lh_title + (6 if lines else 0)
        for line in lines:
            self.text(x0 + pad, y, line, size=body_size, color=INK2)
            if self.text_w(line, body_size) > inner + 2:
                self.warnings.append(f"text overflow in '{title}': {line}")
            y += lh_body

    def arrow(self, pts, color=LINE, width=1.4, dashed=False, label=None,
              label_at=None, head=True):
        pts = [(float(x), float(y)) for x, y in pts]
        if dashed:
            self._dash_path(pts, color, width)
        else:
            self.d.line([(x * SCALE, y * SCALE) for x, y in pts], fill=color,
                        width=max(1, int(width * SCALE)), joint="curve")
        if head:
            self._arrow_head(pts[-2], pts[-1], color, width)
        if label:
            if label_at is None:
                mid = len(pts) // 2
                lx = (pts[mid - 1][0] + pts[mid][0]) / 2
                ly = (pts[mid - 1][1] + pts[mid][1]) / 2
            else:
                lx, ly = label_at
            self.tag(lx, ly, label, color)

    def tag(self, x, y, label, color=LINE, size=10, fill="#FFFFFF"):
        tw = self.text_w(label, size)
        self.d.rounded_rectangle(
            [(x - tw / 2 - 5) * SCALE, (y - 8.5) * SCALE,
             (x + tw / 2 + 5) * SCALE, (y + 8.5) * SCALE],
            radius=4 * SCALE, fill=fill,
        )
        self.text(x, y, label, size=size, color=color, anchor="mm")

    def _arrow_head(self, prev, tip, color, width):
        ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
        size = 9
        spread = math.radians(24)
        p1 = (tip[0] - size * math.cos(ang - spread), tip[1] - size * math.sin(ang - spread))
        p2 = (tip[0] - size * math.cos(ang + spread), tip[1] - size * math.sin(ang + spread))
        self.d.polygon([(tip[0] * SCALE, tip[1] * SCALE), (p1[0] * SCALE, p1[1] * SCALE),
                        (p2[0] * SCALE, p2[1] * SCALE)], fill=color)

    def dot(self, x, y, r, fill, outline=None):
        self.d.ellipse([(x - r) * SCALE, (y - r) * SCALE, (x + r) * SCALE, (y + r) * SCALE],
                       fill=fill, outline=outline)

    def number(self, x, y, n, color="#334155", r=9.5):
        self.dot(x, y, r, color)
        self.text(x, y, str(n), size=10.5, bold=True, color="#FFFFFF", anchor="mm")

    def footer(self, text):
        self.text(40, self.h - 26, text, size=9.5, color="#94A3B8")

    def save(self, name):
        path = OUT_DIR / name
        self.img.save(path, "PNG")
        if self.warnings:
            print(f"[{name}] warnings:")
            for w in self.warnings:
                print("  -", w)
        print(f"wrote {path} ({self.img.width}x{self.img.height})")


def header(c: Canvas, title, subtitle):
    c.text(40, 30, title, size=25, bold=True, color="#0F172A")
    c.text(40, 66, subtitle, size=12, color=INK3)
    c.d.rectangle([40 * SCALE, 96 * SCALE, 1440 * SCALE, 97 * SCALE], fill="#E2E8F0")


# ---------------------------------------------------------------- diagram 1 --
def diagram_overview():
    c = Canvas(1480, 1256)
    header(c, "ontology-agent 总体架构", "本体驱动的 HiveSQL 取数智能体 · 依据仓库源码绘制，框内为真实模块名")

    # ① 客户端
    c.band(40, 112, 1440, 214, "① 客户端", "#8FB8EA", "浏览器内的 React 单页应用")
    c.card(60, 152, 1420, 204, "Web SPA",
           ["React 18 · TypeScript · Vite 5 · Ant Design 5　|　开发 :5199（Vite 代理 → :8001）· 生产 Nginx",
            "/chat 对话取数　·　/ontology 本体工作台　·　/evaluation 评测中心　·　/query /result 数据查询　·　/admin 用户角色权限与审计"],
           "client", title_size=13.5, body_size=10.8)

    # ② 接入层
    c.band(40, 232, 1440, 404, "② 接入层", "#8FC489", "api/ · FastAPI + Uvicorn")
    c.card(60, 276, 700, 392, "FastAPI 应用",
           ["api/main.py　:8001　·　lifespan 启动即恢复活动本体快照，失败则 /ready 降级",
            "JWT 逐路由校验：Depends(get_current_user)",
            "探针 /health　/ready（数据库 + 本体）　指标 /metrics"],
           "api", title_size=13.5, body_size=10.8)
    c.card(780, 276, 1420, 392, "13 个路由分组",
           ["/conversations　/feedback　/prompts", "/ontology-packages　/ontology",
            "/evaluations　/execute　/sql", "/auth /users /roles /permissions　/audit-logs"],
           "api", title_size=13.5, body_size=10.8)
    c.arrow([(700, 334), (780, 334)], label="路由", label_at=(740, 334))

    # ③ 会话编排层
    c.band(40, 422, 1440, 650, "③ 会话编排层", "#E8B166", "agent/ · 单模型负责理解、分析与编写，工具只读")
    c.card(60, 466, 350, 632, "context_engineering",
           ["token 预算与历史压缩", "摘要、单轮提示词", "会话常驻上下文"], "agent", title_size=13, body_size=10.8)
    c.card(380, 466, 880, 632, "conversation_agent（核心）",
           ["同一个模型理解意图、分析口径、编写 SQL",
            "OpenAI 兼容 Function Calling 循环",
            "上限：8 轮工具调用 + 1 次收口请求 / 共 16 次能力调用",
            "输出 JSON：reply · sql · delivery_mode · allow_cte · assumptions · unresolved_items"],
           "agent", title_size=13, body_size=10.8)
    c.card(910, 466, 1420, 632, "conversation_tools（5 个只读能力）",
           ["search_tables　read_fields　get_field_mappings",
            "get_business_context　validate_sql",
            "不调用模型 · 不执行 SQL · 不强制顺序"],
           "agent", title_size=13, body_size=10.8)
    c.arrow([(880, 520), (910, 520)], label="tool_calls", label_at=(895, 505))
    c.arrow([(360, 520), (380, 520)], dashed=True)
    c.text(370, 480, "上下文", size=9.5, color=INK3)

    # ④ 本体内核
    c.band(40, 668, 1440, 906, "④ 本体内核", "#A98BD8", "ontology_core/ · 只读本体事实、确定性校验；唯一可写入口是管理域")
    c.card(60, 712, 370, 888, "OntologyRuntime 快照",
           ["agent/ontology_shadow.py", "不可变：RDF 图 + 语义目录 + sha256",
            "进程单例；生成期间换版即拒绝交付"], "core", title_size=13, body_size=10.6)
    c.card(398, 712, 700, 888, "metadata_candidates",
           ["快照 → 物理候选目录", "表 / 字段 / 同构表族", "词项加权召回 · 详情按需加载"],
           "core", title_size=13, body_size=10.6)
    c.card(728, 712, 1060, 888, "authored_sql 交付校验",
           ["sqlglot Hive AST", "只读或 DROP/CREATE 配对",
            "目标限 temp_oa_<pid>_* · 源表可溯", "分区双侧有界（AND 交集 / OR 并集）"],
           "core", title_size=13, body_size=10.6)
    c.card(1088, 712, 1420, 888, "management 管理域",
           ["draft.json（revision CAS）", "表格导入 · 受约束编辑",
            "草稿校验 → 版本发布（一次性写入）· 回滚"], "core", title_size=13, body_size=10.6)
    c.arrow([(520, 632), (520, 712)], label="检索", label_at=(520, 672))
    c.arrow([(880, 632), (880, 712)], label="validate_sql", label_at=(934, 672))
    c.arrow([(398, 800), (370, 800)], label="读取", label_at=(384, 786), color="#7C3AED")

    # ⑤ 数据与外部依赖
    c.band(40, 924, 1440, 1140, "⑤ 数据与外部依赖", "#AEB4BE", "存储与外部服务")
    c.card(60, 968, 360, 1122, "PostgreSQL 16 · 业务库",
           ["SQLAlchemy 2 + Alembic", "会话与消息 · 取数历史与结果",
            "用户/角色/表权限 · 提示词 · 评测"], "data", title_size=12.5, body_size=10.4)
    c.card(390, 968, 720, 1122, "本体包存储（文件系统）",
           ["ONTOLOGY__MANAGEMENT_ROOT", "workspaces/<ws>/draft.json · active-version.json",
            "versions/<ver>/：manifest.yaml + 五个 TTL"], "data", title_size=12.5, body_size=10.4)
    c.card(750, 968, 1040, 1122, "商业 LLM（OpenAI 兼容）",
           ["httpx → POST /chat/completions", "模型与上限见 LLM__* 配置",
            "只传需求与元数据，不传业务数据"], "data", title_size=12.5, body_size=10.4)
    c.card(1070, 968, 1420, 1122, "MySQL 旧知识源 + 执行通道",
           ["ontology / ontology_meta（OAG）· 与新本体包并行",
            "Celery broker=memory:// · always_eager",
            "Hive 为 Mock 执行器（impyla 未接入）"],
           "data", title_size=12.5, body_size=10.4, tag="部分未接入")

    c.arrow([(450, 968), (245, 886)], label="装载", label_at=(360, 926))
    c.arrow([(714, 632), (714, 936), (770, 936), (770, 968)], dashed=True, color="#2563EB")

    # 旁路
    c.band(40, 1158, 1440, 1206, "", "#79BFC6",
           note="旁路能力：审计 audit/（中间件 + 业务事件 → audit_logs）　·　评测 evaluation/（线程内直调同一智能体，六维结构比较）"
                "　·　监控 /metrics（Prometheus）　·　反馈 message_feedback")

    c.footer("说明：执行通道只接受单条只读查询；对话链路生成的取数程序（CTAS）仅生成、不执行。")
    c.save("01-overview.png")


# ---------------------------------------------------------------- diagram 2 --
def diagram_request_flow():
    c = Canvas(1480, 1206)
    header(c, "一次取数请求的完整调用链",
           "/chat 发出需求 → 单模型 Function Calling 循环 → 本地交付校验 → 落库与轮询")

    lanes = [
        ("浏览器 SPA", "Chat 页面", 180, "client"),
        ("FastAPI 进程", "api/routes/conversation.py", 450, "api"),
        ("会话智能体", "agent/conversation_agent.py", 770, "agent"),
        ("本体内核", "ontology_core/", 1070, "core"),
        ("商业 LLM", "OpenAI 兼容接口", 1310, "data"),
    ]
    top, bottom = 168, 1150
    for title, sub, x, kind in lanes:
        fill, edge = PALETTE[kind]
        c.box(x - 118, 108, x + 118, top, fill=fill, outline=edge, width=1.3, r=9)
        c.text(x - 104, 118, title, size=12.8, bold=True, color=INK)
        c.text(x - 104, 142, sub, size=8.8, color="#64748B")
        c._dash_path([(x, top), (x, bottom)], "#CBD5E1", 1.1, on=5, off=5)

    y = 208
    step = 66

    def flow(src, dst, label, n, y, color=LINE, dashed=False, note=None):
        x0, x1 = lanes[src][2], lanes[dst][2]
        lo_x, hi_x = min(x0, x1), max(x0, x1)
        c.arrow([(x0, y), (x1, y)], color=color, dashed=dashed)
        tw = c.text_w(label, 10)
        lo_bound = lo_x + 34 + tw / 2
        hi_bound = hi_x - 6 - tw / 2
        lx = (x0 + x1) / 2 if lo_bound > hi_bound else min(max((x0 + x1) / 2, lo_bound), hi_bound)
        c.tag(lx, y - 10, label, color=color)
        if note:
            ntw = c.text_w(note, 9.5)
            nx = min(max((x0 + x1) / 2, lo_x + 24 + ntw / 2), hi_x - 6 - ntw / 2)
            c.tag(nx, y + 12, note, color=color, size=9.5)
        c.number(lo_x + 13, y - 30, n)

    def note(lane, label, n, y, width=250, color="#78350F"):
        x = lanes[lane][2]
        c.box(x - width / 2, y - 19, x + width / 2, y + 19,
              fill="#FFFBEB", outline="#FCD34D", width=1.1, r=6)
        c.number(x - width / 2 + 15, y, n, color="#475569", r=9)
        c.text(x - width / 2 + 31, y, label, size=10.2, color=color, anchor="lm")

    flow(0, 1, "POST /conversations/{id}/messages", 1, y, "#2563EB", note="Bearer JWT")
    y += step
    note(1, "落库用户消息 + 预创建 assistant 占位；立即返回 202，启动 daemon 线程", 2, y, width=320)
    y += step
    note(1, "context_engineering：token 预算、历史压缩摘要、单轮提示词", 3, y, width=320)
    y += step
    flow(1, 2, "run_conversation_agent(content, history, context)", 4, y, "#2563EB")
    y += step
    flow(2, 4, "system + 上下文 + 本轮原文 + 5 个工具 schema → /chat/completions", 5, y, "#2563EB")
    y += step
    flow(4, 2, "tool_calls（可为 0~n 个，顺序不限）", 6, y, "#7C3AED", dashed=True)
    y += step
    flow(2, 3, "execute(name, args)：按需调用只读能力", 7, y, "#7C3AED",
         note="search_tables · read_fields · get_field_mappings · get_business_context · validate_sql")
    y += step
    flow(3, 2, "候选、字段映射、业务关系与账期、校验错误", 8, y, "#7C3AED")
    y += step
    note(2, "tool 结果以 role=tool 回填 → 再次请求模型（≤8 轮工具 + 1 次收口）", 9, y, width=330)
    y += step
    flow(4, 2, "JSON：reply · sql · delivery_mode · allow_cte · assumptions · unresolved_items", 10, y, "#2563EB")
    y += step
    flow(2, 3, "本地交付校验：配对 · 命名空间 · 分区 · 表权限", 11, y, "#0F766E")
    y += step
    note(2, "落库：消息 + SQL + trace + audit_logs（只读交付另建取数记录）", 12, y, width=350)
    y += step
    flow(0, 1, "轮询 GET /conversations/messages/{id}/status", 13, y, "#2563EB",
         note="步骤条实时返回（trace）")
    y += step + 6
    note(0, "点“执行”→ POST /execute：仅单条只读查询，另走执行链路", 14, y, width=316)

    c.box(60, 1116, 1420, 1158, fill="#F8FAFC", outline="#E2E8F0", width=1.1, r=8)
    c.text(78, 1128, "失败语义：模型/网络失败不自动重试；交付校验失败保留 SQL 草稿并降级为不可执行；明显占位符或未确认事项同样降级。",
           size=10.2, color="#475569")
    c.footer("注：工具不调用模型、不执行 SQL；Python 不重写模型 SQL，只做只读事实与约束校验。")
    c.save("02-request-flow.png")


# ---------------------------------------------------------------- diagram 3 --
def diagram_package_lifecycle():
    c = Canvas(1480, 900)
    header(c, "本体包发布与装载链路",
           "草稿可改、版本一次性写入、活动指针切换、快照装载进进程 · 这是智能取数能读到正确元数据的前提")

    c.band(40, 118, 1440, 350, "① 草稿 → 打包 → 装载", "#A98BD8",
           "管理域是唯一可写路径；每进一步都会重新校验，装载产物是不可变快照")
    y0, y1 = 172, 322
    xs = [(60, 316), (346, 620), (650, 924), (954, 1200), (1230, 1420)]
    cards = [
        ("草稿 draft.json", ["管理域内唯一可变状态", "revision 做 CAS 并发控制"], "core"),
        ("编辑 / 表格导入", ["editor：受约束 copy-on-write", "imports：预览 → token → 确认"], "core"),
        ("草稿校验", ["DraftValidator", "诊断 ID 与文案解耦", "有未解决错误即拒绝发布"], "core"),
        ("构建六文件包", ["PackageBuilder：domain /", "mappings / rules 三份 RDF"], "core"),
        ("装载 + SHACL", ["manifest → Turtle", "→ pyshacl → 语义目录", "→ 自动 _D/_M 分区"], "core"),
    ]
    for (x0, x1), (title, lines, kind) in zip(xs, cards):
        c.card(x0, y0, x1, y1, title, lines, kind, title_size=12.5, body_size=10.2)
    for i in range(len(xs) - 1):
        c.arrow([(xs[i][1], (y0 + y1) / 2), (xs[i + 1][0], (y0 + y1) / 2)])

    c.band(40, 368, 1440, 566, "② 发布与版本指针", "#A98BD8", "版本目录一次写入、不再重写；回滚只移动指针")
    c.card(60, 414, 470, 542, "versions/<version>/",
           ["staging 目录 rename 落位，版本号已存在即 409",
            "version-metadata/<v>.json 放在包外"], "core", title_size=12.5, body_size=10.2)
    c.card(500, 414, 900, 542, "active-version.json",
           ["原子写：指向当前生效版本", "回滚 = 重新校验旧版本 + 重写指针"], "core",
           title_size=12.5, body_size=10.2)
    c.card(930, 414, 1420, 542, "OntologyRuntime.install",
           ["同一把锁内替换进程快照", "生成中的会话检测到 sha256 变化即拒绝交付",
            "启动恢复：lifespan 读指针 → 重新装载 → install，失败则 /ready 降级"],
           "agent", title_size=12.5, body_size=10.2)
    c.arrow([(470, 478), (500, 478)])
    c.arrow([(900, 478), (930, 478)])
    c.arrow([(1320, 322), (1320, 414)], label="发布", label_at=(1320, 368))

    c.band(40, 584, 1440, 800, "③ 消费：会话生成只读这一份快照", "#E8B166", "同一 sha256 贯穿本轮生成")
    c.card(60, 630, 480, 774, "conversation_tools（5 个只读能力）",
           ["search_tables　read_fields　get_field_mappings",
            "get_business_context　validate_sql"], "agent", title_size=12.5, body_size=10.4)
    c.card(510, 630, 920, 774, "MetadataCandidateCatalog",
           ["表 / 字段 / 同构表族候选", "词项加权召回，返回 package_sha256"], "agent",
           title_size=12.5, body_size=10.4)
    c.card(950, 630, 1310, 774, "authored_sql 交付校验",
           ["AST 结构、源表可溯、分区有界", "校验通过才允许作为正式交付"], "agent",
           title_size=12.5, body_size=10.4)
    c.card(1330, 630, 1420, 774, "评测", ["锁包"], "side", title_size=11, body_size=9.6)
    c.arrow([(1180, 542), (1180, 572), (715, 572), (715, 630)], dashed=True, color="#B45309")
    c.arrow([(480, 702), (510, 702)])
    c.arrow([(920, 702), (950, 702)])

    c.footer("注：CLI `ontology-core import-tabular` 是绕过版本体系的旧导入路径（replace=True 可原地覆盖），不属于上图发布流程。")
    c.save("03-ontology-package.png")


if __name__ == "__main__":
    diagram_overview()
    diagram_request_flow()
    diagram_package_lifecycle()
