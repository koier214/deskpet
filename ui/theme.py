"""一二菜单的视觉主题 —— 纯 QSS，只换皮不动逻辑

设计基调：方案 A 精修版（奶油极简）—— 暖米底、纯白卡片、焦糖棕主色，
搭配和谐的语义状态色（进行中=荧光绿、已完成=暖橙、暂停=珊瑚红、顺延=柔和中灰、今日皇冠=暖金黄）。
周安排、日历、专注、聊天和统计共用配色；业务数据与 service 信号契约保持原样。
"""
from string import Template

from PySide6.QtCore import Qt

# ---------- 基础暖奶油色板 ----------
FRAME_RADIUS = 14
BG = '#FAF6F0'           # 暖米底色
CARD = '#FFFFFF'         # 纯白卡片 / 输入框
CARD_BORDER = '#E6D9C6'  # 极细 1px 暖棕描边
PANEL_BORDER = '#D9C8B2' # 柔和强调边
ACCENT = '#8C5A3C'       # 焦糖主棕
ACCENT_DARK = '#72472E'
ACCENT_SOFT = '#F3E8DA'
TEXT = '#3B2E26'         # 深褐正文
TEXT_DIM = '#7D6D60'     # 次级暖灰

# ---------- 方案 A 精修版语义状态色（LED 边框与待办左侧 4px 粗条同色系） ----------
STATUS_RUN = '#22C55E'
STATUS_RUN_BG = '#ECFDF3'
STATUS_RUN_TEXT = '#14532D'
STATUS_RUN_BORDER = '#86EFAC'

STATUS_DONE = '#F59E0B'
STATUS_DONE_BG = '#FFF7ED'
STATUS_DONE_TEXT = '#9A3412'
STATUS_DONE_BORDER = '#FCD34D'

STATUS_PAUSE = '#EF4444'
STATUS_PAUSE_BG = '#FEF2F2'
STATUS_PAUSE_TEXT = '#991B1B'
STATUS_PAUSE_BORDER = '#FCA5A5'

STATUS_OVERDUE = '#9CA3AF'
STATUS_OVERDUE_BG = '#F3F4F6'
STATUS_OVERDUE_TEXT = '#6B7280'
STATUS_OVERDUE_BORDER = '#D1D5DB'

CROWN_FILL = '#F5C33B'
CROWN_STROKE = '#C88A12'
CROWN_HIGHLIGHT = '#FFE07D'
CROWN_TODAY_BORDER = '#D49B2A'
TODAY_BG = '#F5EFE5'
TODAY_EXPANDED_BG = '#FCF7E8'

STUDY_COLORS = ('#FF6425', '#3065FF', '#00BD8B', '#992FF4', '#FF326A', '#FFBD00')
COMPANION_BAR = '#2762FF'

LED_COLORS = {
    'running': STATUS_RUN,
    'done': STATUS_DONE,
    'paused': STATUS_PAUSE,
}

# 一二登场的离线透明帧与预览共用特效色；角色颜色来自原始母版。
PET_FX = {'portal': '#87D6D4', 'glow': '#D9F7EB', 'sparkle': '#F5CA70',
          'dust': '#F8E9DA', 'shadow': '#73523F', 'preview': '#F5F0E9'}

# 兼容旧符号，同时将按钮角色收拢至和谐暖奶油语义体系
PLAN_BLUE, PLAN_BLUE_BG = ACCENT, ACCENT_SOFT
FOCUS_ORANGE, FOCUS_ORANGE_BG = '#C2610C', STATUS_DONE_BG
REST_PURPLE, REST_PURPLE_BG = '#7D5A44', '#F5EFE7'
COMPLETE_GREEN, COMPLETE_GREEN_BG = '#15803D', STATUS_RUN_BG

ACTION_COLORS = {
    'chatMint': '#448477', 'chatPeach': '#D96950',
    'plan': ACCENT,
    'focus': '#15803D',
    'rest': '#7D5A44',
    'complete': '#C2610C',
    'pause': '#DC2626',
    'neutral': TEXT_DIM,
}
ACTION_BACKGROUNDS = {
    'chatMint': '#E0F1E9', 'chatPeach': '#FCE6DD',
    'plan': ACCENT_SOFT,
    'focus': STATUS_RUN_BG,
    'rest': '#FAF6F0',
    'complete': STATUS_DONE_BG,
    'pause': STATUS_PAUSE_BG,
    'neutral': CARD,
}
ACTION_QSS = '\n'.join(
    f'''QPushButton[actionRole="{role}"], QWidget#taskTab QPushButton[actionRole="{role}"] {{
        color: {color}; background: {ACTION_BACKGROUNDS[role]};
        border: 1px solid {color}; border-radius: 8px;
    }}
    QPushButton[actionRole="{role}"]:hover {{ border-color: {color}; }}
    QPushButton[actionRole="{role}"][actionFilled="true"],
    QWidget#taskTab QPushButton[actionRole="{role}"][actionFilled="true"] {{
        background: {color}; color: {CARD};
    }}'''
    for role, color in ACTION_COLORS.items()
)

# 账号标签的分区配色：一个颜色只许有一个意思（ALERT_HEAD_BG != INNER_BG）
SECTION_HEAD_BG = '#F1E8DC'   # 区块标题条
INNER_BG = BG                 # 区块里“一行东西”的底
ALERT_HEAD_BG = ACCENT_SOFT   # 唯一强调色：需要你动手的那块标题条

# 悬浮气泡（待办气泡 / 聊天气泡 / 输入气泡）
BUBBLE_BG = 'rgba(255, 255, 255, 0.96)'
BUBBLE_BORDER = CARD_BORDER

# 二维码框选遮罩与结果窗口
QR_MASK = '#80000000'
QR_HINT_QSS = (f'background: {TEXT}; color: {CARD}; border-radius: 8px; '
               'padding: 10px 18px; font-size: 15px;')
QR_DIALOG_QSS = f'''

    QLabel {{ color: {TEXT}; font-size: 13px; }}
    QLabel#qrTitle {{ font-size: 17px; font-weight: bold; color: {ACCENT_DARK}; }}
    QPlainTextEdit, QComboBox {{
        background: {CARD}; color: {TEXT}; border: 1px solid {CARD_BORDER};
        border-radius: 8px; padding: 8px; font-size: 13px;
        selection-background-color: {ACCENT}; selection-color: {CARD};
    }}
    QComboBox QAbstractItemView {{ background: {CARD}; color: {TEXT}; }}
    QPushButton {{
        background: {CARD}; color: {TEXT}; border: 1px solid {CARD_BORDER};
        border-radius: 8px; padding: 8px 12px; font-size: 12px;
    }}
    QPushButton:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
    QPushButton#qrOpen {{ background: {ACCENT}; color: {CARD}; }}
    QPushButton#qrOpen:hover {{ background: {ACCENT_DARK}; }}
    QPushButton:disabled, QPushButton#qrOpen:disabled {{
        color: {TEXT_DIM}; background: {BG}; border-color: {CARD_BORDER};
    }}
'''

# 语义色（与状态色统一：已完成=暖橙，进行中=荧光绿，暂停=珊瑚红，顺延=灰）
DONE_GREEN = '#C2610C'
DONE_GREEN_BG = STATUS_DONE_BG
RUN_RED = '#15803D'
RUN_RED_BG = STATUS_RUN_BG
PAUSE_ORANGE = '#DC2626'
PAUSE_ORANGE_BG = STATUS_PAUSE_BG
NEUTRAL_BG = '#F5EFE7'
NEUTRAL_TEXT = '#766251'

WAIT_BG = STATUS_DONE_BG
WAIT_TEXT = STATUS_DONE_TEXT

FOCUS_QSS = f'''
    QWidget#focusCard {{
        background: {CARD}; border: 1.5px solid {PANEL_BORDER}; border-radius: 12px;
    }}
    QWidget#focusCard[ledState="running"] {{ border: 1.5px solid {STATUS_RUN}; }}
    QWidget#focusCard[ledState="done"] {{ border: 1.5px solid {STATUS_DONE}; }}
    QWidget#focusCard[ledState="paused"] {{ border: 1.5px solid {STATUS_PAUSE}; }}
    QLabel {{ color: {TEXT}; border: none; font-size: 13px; font-weight: 500; }}
    QLabel#focusTitle {{
        color: {ACCENT}; background: {ACCENT_SOFT};
        border-radius: 6px; padding: 2px 8px; font-size: 12px; font-weight: bold;
    }}
    QWidget#focusCard[ledState="running"] QLabel#focusTitle {{
        color: {STATUS_RUN_TEXT}; background: {STATUS_RUN_BG};
    }}
    QWidget#focusCard[ledState="done"] QLabel#focusTitle {{
        color: {STATUS_DONE_TEXT}; background: {STATUS_DONE_BG};
    }}
    QWidget#focusCard[ledState="paused"] QLabel#focusTitle {{
        color: {STATUS_PAUSE_TEXT}; background: {STATUS_PAUSE_BG};
    }}
    QWidget#focusCard[ledState="todo"] {{ border: 1.5px solid {ACCENT}; }}
    QWidget#focusCard[ledState="overdue"] {{ border: 1.5px solid {STATUS_OVERDUE}; }}
    QWidget#focusCard[ledState="overdue"] QLabel#focusTitle {{
        color: {STATUS_OVERDUE_TEXT}; background: {STATUS_OVERDUE_BG};
    }}
    QWidget#focusCard[ledState="overdue"] QLabel#focusTime {{ color: {STATUS_OVERDUE_TEXT}; }}
    QLabel#focusTaskText {{ color: {TEXT}; font-size: 14px; font-weight: bold; }}
    QLabel#focusTime {{ color: {ACCENT}; font-size: 26px; font-weight: bold; font-family: "Consolas", "Microsoft YaHei UI"; }}
    QWidget#focusCard[ledState="running"] QLabel#focusTime {{ color: #16A34A; }}
    QWidget#focusCard[ledState="done"] QLabel#focusTime {{ color: #D97706; }}
    QWidget#focusCard[ledState="paused"] QLabel#focusTime {{ color: #DC2626; }}
    QWidget#focusCard[resting="true"] QLabel#focusTitle,
    QWidget#focusCard[resting="true"] QLabel#focusTime {{ color: {ACCENT_DARK}; }}
    QLabel#focusHint {{ color: {TEXT_DIM}; font-size: 12px; }}
    QPushButton {{
        background: {CARD}; color: {TEXT}; border: 1px solid {CARD_BORDER};
        border-radius: 8px; padding: 6px 12px; font-size: 12px; font-weight: 600;
    }}
    QPushButton:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
''' + ACTION_QSS

OVERDUE = STATUS_OVERDUE_TEXT
OVERDUE_BG = STATUS_OVERDUE_BG
OVERDUE_BORDER = STATUS_OVERDUE_BORDER

# 日历三态圆点
CAL_DOT_OPEN = ACCENT
CAL_DOT_OVERDUE = STATUS_OVERDUE
CAL_DOT_DONE = STATUS_DONE
CAL_DOT = {'open': CAL_DOT_OPEN, 'overdue': CAL_DOT_OVERDUE, 'done': CAL_DOT_DONE}

# 头顶气泡行首圆点
DOT_TODAY = ACCENT
DOT_UNDATED = '#C2B5A5'

CARD_SPEC = {
    'peer':   {'bg': ACCENT,    'border': None,
               'head': '#FFE8D6',     'body': '#FFFFFF'},
    'me':     {'bg': CARD,      'border': CARD_BORDER,
               'head': ACCENT_DARK,   'body': TEXT},
    'notice': {'bg': BUBBLE_BG, 'border': BUBBLE_BORDER,
               'head': TEXT_DIM,      'body': TEXT},
}
CARD_SPEC['panel'] = dict(CARD_SPEC['me'], bg=BG)

FLOATING_FOCUS_QSS = f'''
QWidget#focusCard[ledState] {{
    background: {BG}; border: 1px solid {CARD_BORDER}; border-radius: {FRAME_RADIUS}px;
}}
'''

WINDOW_FRAME_QSS = Template("""
QFrame#menuShell {
    background: $BG;
    border-radius: ${RADIUS}px;
    border: 1px solid $CARD_BORDER;
}

/* ---------- 自定义标题栏 ---------- */
QWidget#titleBar {
    background: transparent;
    border-bottom: 1px solid rgba(140, 90, 60, 26);
}
QLabel#titleLabel {
    color: $TEXT;
    font-size: 12px;
    font-weight: 600;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei";
}
QPushButton#titleBtn, QPushButton#titleCloseBtn {
    background: transparent;
    border: none;
    border-radius: 6px;
    color: $TEXT_DIM;
    font-size: 13px;
    padding: 0;
}
QPushButton#titleBtn:hover { background: $ACCENT_SOFT; color: $TEXT; }
QPushButton#titleCloseBtn:hover { background: #FEE2E2; color: #DC2626; }

QFrame#menuShell[maximized="true"] {border-radius: 0;}
""").substitute(RADIUS=FRAME_RADIUS, BG=BG, CARD_BORDER=CARD_BORDER, TEXT=TEXT, TEXT_DIM=TEXT_DIM, ACCENT_SOFT=ACCENT_SOFT)

CONTEXT_QSS = Template("""
/* ---------- 右键菜单 ---------- */
QMenu {
    background: $BG; border: 1px solid $CARD_BORDER;
    border-radius: ${RADIUS}px; padding: 6px;
}
QMenu::item { padding: 6px 24px 6px 14px; border-radius: 6px; color: $TEXT; }
QMenu::item:selected { background: $ACCENT_SOFT; }
QMenu::item:disabled { color: #B9AC9C; }
QMenu::separator { height: 1px; background: $CARD_BORDER; margin: 4px 10px; }

""").substitute(RADIUS=FRAME_RADIUS, BG=BG, CARD_BORDER=CARD_BORDER, TEXT=TEXT, ACCENT_SOFT=ACCENT_SOFT)

SCROLLBAR_QSS = """
QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 4px 1px 4px 1px;
}
QScrollBar::handle:vertical {
    background: rgba(140, 90, 60, 74);
    border-radius: 3px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(140, 90, 60, 148);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0px;
    background: transparent;
}
"""

CHAT_PEACH = ACTION_COLORS['chatPeach']
CHAT_MINT = ACTION_COLORS['chatMint']
CHAT_SUN = '#FFB64D'
CHAT_PET = '#FFE4D1'
CHAT_ME = '#CFEAE2'
COMPANION_QSS = SCROLLBAR_QSS + f"""
QWidget {{ font: 14px "Microsoft YaHei UI"; color: {TEXT}; }}
QLabel#friendName {{ font-size: 18px; font-weight: bold; color: {ACCENT_DARK}; }}
QLabel#chatNote {{ color: {ACCENT}; font-size: 12px; }}
QPushButton {{ border: none; border-radius: 12px; padding: 7px 10px; font-weight: 600; }}
QPushButton#preferences {{ background: #E0F1E9; color: #346F62; }}
QPushButton#preferences:hover {{ background: {CHAT_ME}; }}
QPushButton#clearChat {{ background: #FCE6DD; color: #AB5143; }}
QPushButton#clearChat:hover {{ background: #FFD5C6; }}
QPushButton:disabled {{ color: {TEXT_DIM}; }}
QScrollArea#conversation {{ border: 1px solid #F3DBCF; background: #FFF9F4; border-radius: 18px; }}
QWidget#chatPage {{ background: transparent; }}
QScrollBar:vertical {{ width: 9px; margin: 14px 2px 14px 0; background: transparent; }}
QScrollBar::handle:vertical {{ background: #EBBCA8; border-radius: 3px; min-height: 34px; }}
QScrollBar::handle:vertical:hover, QScrollBar::handle:vertical:pressed {{ background: {CHAT_PEACH}; }}
QFrame#incoming {{ background: {CARD}; border: 1px solid #F2DDD1; border-radius: 14px; border-top-left-radius: 4px; }}
QFrame#outgoing {{ background: #FFDFCE; border: 1px solid #FACCB9; border-radius: 14px; border-top-right-radius: 4px; }}
QTextEdit {{ background: transparent; border: none; padding: 0; selection-background-color: {CHAT_MINT}; selection-color: {CARD}; }}
QPushButton#fold, QPushButton#earlier {{ background: transparent; color: {CHAT_MINT}; font-size: 12px; padding: 2px 6px; }}
QPushButton#earlier {{ background: #F4EAE1; color: {ACCENT}; }}
QPushButton#jumpLatest {{ background: {CHAT_MINT}; color: {CARD}; font-size: 13px; border-radius: 16px; }}
QPushButton#fold:hover, QPushButton#earlier:hover {{ color: {CHAT_PEACH}; }}
QLineEdit {{ background: {CARD}; border: 1px solid {CARD_BORDER}; border-radius: 16px; padding: 9px 12px;
    selection-background-color: {CHAT_MINT}; selection-color: {CARD}; }}
QLineEdit:focus {{ border-color: #F1A187; }}
QPushButton#sendChat {{ background: {CHAT_PEACH}; color: {CARD}; border-radius: 16px; padding: 10px 15px; }}
QPushButton#sendChat:hover {{ background: #C75944; }}
"""

_TPL = Template("""
QWidget#menuPanel { background: transparent; }
QFrame#profileBlock { background: $CARD; border: 1px solid $CARD_BORDER; border-radius: 16px; }
QLabel#profileKey { color: $TEXT_DIM; font-size: 15px; }
QLabel#profileValue { color: $TEXT; font-size: 19px; font-weight: bold; }
/* ---------- 标签页 ---------- */
QTabWidget#menuTabs::pane { border: none; background: transparent; }
QTabBar#menuTabBar::tab {
    background: transparent; color: $TEXT_DIM;
    padding: 12px 14px; border: none; border-bottom: 2px solid transparent;
    font-size: 14px; font-weight: 600;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei";
}
QTabBar#menuTabBar::tab:selected { color: $ACCENT; border-bottom: 2px solid $ACCENT; font-weight: bold; }
QTabBar#menuTabBar::tab:hover:!selected { color: $TEXT; }

/* ---------- 日历 ---------- */
QCalendarWidget {
    background: $CARD; border: 1px solid $CARD_BORDER; border-radius: 10px;
}
QCalendarWidget QWidget#qt_calendar_navigationbar {
    background: $ACCENT_SOFT;
    border-top-left-radius: 10px; border-top-right-radius: 10px;
    padding: 2px;
}
QCalendarWidget QToolButton {
    color: $TEXT; font-weight: bold; border-radius: 6px; padding: 4px 8px;
}
QCalendarWidget QToolButton:hover { background: #E9DCCB; }
QCalendarWidget QToolButton#qt_calendar_prevmonth,
QCalendarWidget QToolButton#qt_calendar_nextmonth { padding: 4px 12px; }
QCalendarWidget QLineEdit#qt_calendar_yearedit {
    background: $CARD; border: 1px solid $CARD_BORDER; border-radius: 6px;
    padding: 2px 6px;
}
QCalendarWidget QTableView#qt_calendar_calendarview {
    background: $CARD; border: none; outline: none;
    selection-background-color: $ACCENT; selection-color: #FFFFFF;
}
QCalendarWidget QTableView#qt_calendar_calendarview::item {
    padding: 3px; border: none; background: transparent;
}
QCalendarWidget QHeaderView::section {
    background: transparent; border: none;
    color: $TEXT_DIM; padding: 4px 0; font-weight: bold;
}

/* ---------- 通用按钮 ---------- */
QPushButton {
    background: $CARD; color: $TEXT; border: 1px solid $CARD_BORDER;
    border-radius: 8px; padding: 5px 12px; font-size: 12px;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei";
}
QPushButton:hover { background: $ACCENT_SOFT; border-color: $ACCENT; }
QPushButton:pressed { background: #E9DACA; }

QPushButton#entryBtn, QPushButton#entryBtnAlert {
    background: $CARD; color: $NEUTRAL_TEXT; border: 1px solid $CARD_BORDER;
    border-radius: 10px; padding: 4px 12px; font-size: 12px;
}
QPushButton#entryBtn:checked {
    background: $ACCENT; border-color: $ACCENT;
    color: $CARD; font-weight: bold;
}
QPushButton#entryBtnAlert {
    background: $OVERDUE_BG; border-color: $OVERDUE_BORDER; color: $OVERDUE;
}
QPushButton#batchBtn {
    background: $ACCENT_SOFT; border: 1px solid $PANEL_BORDER;
    color: $ACCENT_DARK; border-radius: 8px; padding: 4px 10px;
    font-size: 12px; font-weight: bold;
}
QPushButton#addBtn {
    background: $ACCENT; border: 1px solid $ACCENT; color: #FFFFFF;
    border-radius: 8px; padding: 5px 14px; font-weight: bold; font-size: 13px;
}
QPushButton#addBtn:hover { background: $ACCENT_DARK; border-color: $ACCENT_DARK; }

/* ---------- 输入框与下拉 ---------- */
QLineEdit#taskInput {
    background: transparent; border: none;
    padding: 5px 8px; color: $TEXT; font-size: 14px;
    selection-background-color: $ACCENT; selection-color: #FFFFFF;
}
QComboBox#taskSelect {
    background: $BG; border: 1px solid $CARD_BORDER; border-radius: 7px;
    padding: 4px 22px 4px 9px; color: $TEXT; font-size: 12px;
}
QComboBox#taskSelect::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 18px;
    border: none;
    background: transparent;
}
QComboBox#taskSelect:hover { border-color: $ACCENT; }
QComboBox#taskSelect QAbstractItemView {
    background: $CARD; border: 1px solid $CARD_BORDER; color: $TEXT;
    selection-background-color: $ACCENT_SOFT; selection-color: $TEXT; outline: none;
}

/* ---------- 极细美观滚动条 ---------- */
QScrollArea#taskScroll { background: transparent; border: none; }
QWidget#taskScrollContent, QWidget#taskScrollViewport { background: transparent; }
QScrollBar:horizontal { height: 0px; }

/* ---------- 任务行卡片（列表复用） ---------- */
QWidget#taskRow, QWidget#taskRowOverdue {
    background: $CARD; border: 1px solid $CARD_BORDER;
    border-left: 4px solid rgba(140, 90, 60, 55); border-radius: 9px;
}
QWidget#taskRowOverdue {
    background: $OVERDUE_BG;
    border-color: $OVERDUE_BORDER;
    border-left: 4px solid $OVERDUE;
}
QWidget#taskRow:hover, QWidget#taskRowOverdue:hover { border-color: $ACCENT; }
QWidget#taskRow QLabel, QWidget#taskRowOverdue QLabel { color: $TEXT; }
QWidget#taskRowOverdue QLabel { color: $OVERDUE; }
QWidget#taskRow QPushButton, QWidget#taskRowOverdue QPushButton {
    padding: 3px 8px; border-radius: 6px;
}
QWidget#taskRow QLabel#rowDue, QWidget#taskRowOverdue QLabel#rowDue {
    color: $OVERDUE; font-size: 11px; font-weight: bold;
}
QWidget#taskRow QLabel#rowTag, QWidget#taskRowOverdue QLabel#rowTag {
    background: $ACCENT_SOFT; color: $ACCENT_DARK;
    border: none; border-radius: 6px; padding: 1px 6px; font-size: 10px;
}
QPushButton#rowDel {
    padding: 0; border: none; background: transparent;
    color: #B6A897; font-size: 12px;
}
QPushButton#rowDel:hover { background: #FEE2E2; color: #DC2626; border: none; }

/* ---------- 复选框 ---------- */
QCheckBox::indicator {
    width: 15px; height: 15px; border-radius: 7px;
    border: 1.5px solid #CDBBA6; background: $CARD;
}
QCheckBox::indicator:hover { border-color: $ACCENT; }
QCheckBox::indicator:checked { background: $ACCENT; border-color: $ACCENT; }

/* ---------- 标题、图例与统计页 ---------- */
QLabel#dayHeader { color: $TEXT; font-size: 14px; font-weight: bold; }
QLabel#daySub { color: $TEXT_DIM; font-size: 12px; }
QLabel#legendText { color: $TEXT_DIM; font-size: 11px; }
QWidget#usageTab { background: transparent; }

/* ---------- 账号标签分区 ---------- */
QWidget#sectionHead { background: $SECTION_HEAD_BG; border: none; }
QWidget#alertHead { background: $ALERT_HEAD_BG; border: none; }
QWidget#innerRow {
    background: $INNER_BG; border: 1px solid $CARD_BORDER; border-radius: 9px;
}
""")

MENU_QSS = _TPL.substitute(
    BG=BG, CARD=CARD, CARD_BORDER=CARD_BORDER, PANEL_BORDER=PANEL_BORDER,
    ACCENT=ACCENT, ACCENT_DARK=ACCENT_DARK, ACCENT_SOFT=ACCENT_SOFT,
    TEXT=TEXT, TEXT_DIM=TEXT_DIM, NEUTRAL_TEXT=NEUTRAL_TEXT,
    OVERDUE=OVERDUE, OVERDUE_BG=OVERDUE_BG, OVERDUE_BORDER=OVERDUE_BORDER,
    SECTION_HEAD_BG=SECTION_HEAD_BG, INNER_BG=INNER_BG, ALERT_HEAD_BG=ALERT_HEAD_BG,
)

# 方案 A 精修版：七日伸缩任务墙 + 状态粗条 + 行内编辑与按钮
SEVEN_DAY_QSS = f'''
QWidget#taskTab {{
    font-family: "Microsoft YaHei UI", "Microsoft YaHei";
    font-size: 13px;
    background: transparent;
}}
QLabel#planningRange {{ color: {TEXT}; font-size: 13px; font-weight: 600; }}
QPushButton#todaySummaryPill {{
    background: {ACCENT_SOFT}; color: {ACCENT};
    border: none; border-radius: 12px; min-height: 18px;
    padding: 4px 12px; font-size: 12px; font-weight: 600;
}}
QPushButton#todaySummaryPill:hover {{ background: #EBDAC5; }}
QPushButton#weekNav {{
    background: {CARD}; color: {TEXT}; border: 1px solid {CARD_BORDER};
    border-radius: 8px; padding: 4px 10px; min-height: 24px; font-size: 12px; font-weight: 600;
}}
QPushButton#weekNav:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QPushButton#weekTodayBtn {{
    background: {CARD}; color: {ACCENT}; border: 1px solid {PANEL_BORDER};
    border-radius: 8px; padding: 4px 12px; min-height: 24px; font-size: 12px; font-weight: 600;
}}
QPushButton#weekTodayBtn:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}

QWidget#planningAddBar {{
    background: {CARD}; border: 1px solid {PANEL_BORDER}; border-radius: 11px;
}}
QWidget#taskTab QPushButton#addBtn {{
    background: {ACCENT}; border: 1px solid {ACCENT}; color: {CARD};
    border-radius: 8px; padding: 5px 14px; font-size: 13px; font-weight: 600;
}}
QWidget#taskTab QPushButton#addBtn:hover {{ background: {ACCENT_DARK}; border-color: {ACCENT_DARK}; }}

/* 七日滚动槽与列卡 */
QWidget#weekBoard, QWidget#weekColumns, QWidget#weekDayContent {{ background: transparent; }}
QScrollArea#weekTimeline, QWidget#weekTimelineViewport {{ background: transparent; border: none; }}
QScrollArea#weekDayScroll, QScrollArea#weekDayScroll > QWidget {{ background: transparent; border: none; }}

QFrame#weekDay, QFrame#weekDayToday {{
    background: {CARD}; border: 1px solid {CARD_BORDER}; border-radius: 12px;
}}
QFrame#weekDayToday {{
    background: {TODAY_BG}; border: 1.5px solid {CROWN_TODAY_BORDER};
}}
QFrame#weekDay[expanded="true"] {{
    background: {CARD}; border: 1.5px solid {ACCENT};
}}
QFrame#weekDayToday[expanded="true"] {{
    background: {TODAY_EXPANDED_BG}; border: 1.5px solid {CROWN_TODAY_BORDER};
}}
QPushButton#weekDayHeading {{
    background: transparent; border: none; color: {TEXT};
    font-size: 14px; font-weight: bold; text-align: left; padding: 2px 0;
}}
QFrame#weekDayToday QPushButton#weekDayHeading {{ color: {ACCENT}; }}
QPushButton#weekDayHeading:hover {{ color: {ACCENT_DARK}; }}
QLabel#weekDayCount {{
    background: {ACCENT_SOFT}; color: {ACCENT};
    border-radius: 6px; padding: 1px 7px; font-size: 11px; font-weight: 600;
}}
QPushButton#weekCollapseBtn {{
    background: {CARD}; color: {ACCENT}; border: 1px solid {PANEL_BORDER};
    border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: 600;
}}
QPushButton#weekCollapseBtn:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QFrame#weekDayDivider {{ background: rgba(140, 90, 60, 28); border: none; }}
QFrame#weekDoneSep {{ background: transparent; border: none; border-top: 1px dashed rgba(140, 90, 60, 56); }}
QLabel#weekEmptyHint {{ color: {STATUS_OVERDUE_TEXT}; font-size: 12px; }}

/* 折叠态超量省略条 */
QPushButton#weekOverflowBtn {{
    background: rgba(140, 90, 60, 18); color: {ACCENT};
    border: none; border-radius: 6px;
    padding: 2px 0; font-size: 14px; font-weight: bold;
}}
QPushButton#weekOverflowBtn:hover {{ background: rgba(140, 90, 60, 36); }}

/* 任务卡片：默认 todo / 进行中(绿) / 已完成(橙) / 暂停(红) / 顺延(灰) */
QFrame#weekTask {{
    background: {CARD};
    border: 1px solid {CARD_BORDER};
    border-left: 3px solid rgba(140, 90, 60, 58);
    border-radius: 7px;
}}
QFrame#weekTask[expanded="true"] {{ border-radius: 9px; }}
QFrame#weekTask:hover {{ border-color: {ACCENT}; }}
QFrame#weekTask[selected="true"] {{ border-color: {ACCENT}; }}

QFrame#weekTask[cardState="running"] {{
    background: {STATUS_RUN_BG};
    border: 1px solid {STATUS_RUN_BORDER};
    border-left: 4px solid {STATUS_RUN};
}}
QFrame#weekTask[cardState="done"] {{
    background: {STATUS_DONE_BG};
    border: 1px solid {STATUS_DONE_BORDER};
    border-left: 4px solid {STATUS_DONE};
}}
QFrame#weekTask[cardState="paused"] {{
    background: {STATUS_PAUSE_BG};
    border: 1px solid {STATUS_PAUSE_BORDER};
    border-left: 4px solid {STATUS_PAUSE};
}}
QFrame#weekTask[cardState="overdue"] {{
    background: {STATUS_OVERDUE_BG};
    border: 1px solid {STATUS_OVERDUE_BORDER};
    border-left: 4px solid {STATUS_OVERDUE};
}}

QFrame#weekTask QLabel#weekTaskTitle {{ color: {TEXT}; font-size: 13px; font-weight: 600; background: transparent; border: none; }}
QFrame#weekTask[cardState="running"] QLabel#weekTaskTitle {{ color: {STATUS_RUN_TEXT}; }}
QFrame#weekTask[cardState="done"] QLabel#weekTaskTitle {{ color: {STATUS_DONE_TEXT}; }}
QFrame#weekTask[cardState="paused"] QLabel#weekTaskTitle {{ color: {STATUS_PAUSE_TEXT}; }}
QFrame#weekTask[cardState="overdue"] QLabel#weekTaskTitle {{ color: {STATUS_OVERDUE_TEXT}; }}

QFrame#weekTask QLabel#weekTaskMeta {{ color: {TEXT_DIM}; font-size: 11px; background: transparent; border: none; }}
QFrame#weekTask[cardState="done"] QLabel#weekTaskMeta {{ color: rgba(154, 52, 18, 185); }}
QFrame#weekTask[cardState="overdue"] QLabel#weekTaskMeta {{ color: {STATUS_OVERDUE_TEXT}; }}

QLabel#weekTaskBadge {{
    border-radius: 4px; padding: 1px 6px; font-size: 11px; font-weight: 600;
}}
QLabel#weekTaskBadge[badgeState="running"] {{ background: rgba(34, 197, 94, 42); color: #15803D; }}
QLabel#weekTaskBadge[badgeState="done"] {{ background: rgba(245, 158, 11, 46); color: #C2610C; }}
QLabel#weekTaskBadge[badgeState="paused"] {{ background: rgba(239, 68, 68, 38); color: #DC2626; }}
QLabel#weekTaskBadge[badgeState="overdue"] {{ background: rgba(156, 163, 175, 48); color: #4B5563; }}

/* 底栏编辑控件 */
QLineEdit#cardEditInput {{
    background: {BG}; color: {TEXT}; border: 1px solid {PANEL_BORDER};
    border-radius: 6px; padding: 4px 8px; font-size: 12px;
}}
QLineEdit#cardEditInput:focus {{ border-color: {ACCENT}; }}
QSpinBox#cardEditMins {{
    background: {BG}; color: {TEXT}; border: 1px solid {PANEL_BORDER};
    border-radius: 6px; padding: 3px 6px; font-size: 12px;
}}
QPushButton#cardSaveBtn {{
    background: {ACCENT}; color: #FFFFFF; border: none;
    border-radius: 6px; padding: 4px 10px; font-size: 12px; font-weight: 600;
}}
QPushButton#cardSaveBtn:hover {{ background: {ACCENT_DARK}; }}
QPushButton#cardCancelBtn {{
    background: transparent; color: {TEXT_DIM}; border: none;
    padding: 4px 8px; font-size: 12px;
}}
QPushButton#cardCancelBtn:hover {{ color: {TEXT}; }}

/* 提示框 */
QToolTip {{
    background: {CARD}; color: {TEXT}; border: 1px solid {PANEL_BORDER};
    padding: 5px 8px; font-size: 12px; border-radius: 6px;
}}
''' + ACTION_QSS
MENU_QSS += SEVEN_DAY_QSS + SCROLLBAR_QSS

# 备忘录样式
MEMO_QSS = f'''
QWidget#memoTab {{ background: transparent; font-family: "Microsoft YaHei UI", "Microsoft YaHei"; }}
QLabel#memoTitle {{ color: {TEXT}; font-size: 20px; font-weight: bold; }}
QLabel#memoStatus {{ color: {TEXT_DIM}; font-size: 12px; }}
QPlainTextEdit#memoEditor {{
    background: {CARD}; color: {TEXT}; border: 1px solid {CARD_BORDER};
    border-radius: 12px; padding: 14px; font-size: 14px;
    selection-background-color: {ACCENT}; selection-color: {CARD};
}}
'''
MENU_QSS += MEMO_QSS


def rgba(color, alpha=1.0):
    """主题色（#hex 或 rgba(...)）× 透明度 → rgba() 串；气泡淡出时逐帧调 alpha"""
    c = color.strip()
    if c.startswith('#'):
        r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
        base = 1.0
    else:
        nums = c[c.index('(') + 1:c.index(')')].split(',')
        r, g, b = (int(float(x)) for x in nums[:3])
        base = float(nums[3]) if len(nums) > 3 else 1.0
    return f'rgba({r}, {g}, {b}, {round(base * alpha, 3)})'


def surface_qss(kind, object_name, alpha=1.0):
    """卡片表面（底色 + 描边 + 统一圆角）的 QSS 块"""
    spec = CARD_SPEC[kind]
    border = (f'border: 1px solid {rgba(spec["border"], alpha)};'
              if spec['border'] else '')
    return (f'#{object_name} {{ background: {rgba(spec["bg"], alpha)}; '
            f'{border} border-radius: {FRAME_RADIUS}px; }}')


def card_qss(kind, alpha=1.0):
    """整张消息卡（表面 + 加粗标题 + 换行正文）的 QSS，淡出时整体调 alpha"""
    spec = CARD_SPEC[kind]
    return f'''
        {surface_qss(kind, 'card', alpha)}
        #head {{
            border: none; font-size: 12px; font-weight: bold;
            color: {rgba(spec['head'], alpha)};
        }}
        #body {{
            border: none; font-size: 14px;
            color: {rgba(spec['body'], alpha)};
        }}
    '''


def apply(panel):
    """把主题挂到 MenuPanel 上（stylesheet 会自动级联到所有子控件）"""
    panel.setObjectName('menuPanel')
    panel.setStyleSheet(MENU_QSS)
    usage = getattr(panel, '_usage_tab', None)
    if usage is not None:
        usage.setObjectName('usageTab')
        usage.setAttribute(Qt.WA_StyledBackground, True)
        lay = usage.layout()
        if lay is not None:
            lay.setContentsMargins(14, 12, 14, 12)

# 通用对话框正文。外层与标题栏单独使用 WINDOW_FRAME_QSS。
BUBBLE_SCROLL_QSS = SCROLLBAR_QSS + """
QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {background: transparent;}
"""
DIALOG_QSS = SCROLLBAR_QSS + f"""

QWidget {{font: 14px "Microsoft YaHei UI"; color:{TEXT};}}
QLabel#heading {{font-size:20px; font-weight:bold; color:{ACCENT_DARK};}}
QLabel#note {{color:{TEXT_DIM}; font-size:13px;}}
QPlainTextEdit, QTextEdit, QLineEdit, QComboBox, QSpinBox, QTimeEdit, QPushButton {{
 background:{CARD}; border:1px solid {CARD_BORDER}; border-radius:10px; padding:8px 12px;
}}
QTextEdit {{padding:14px;}}
QTimeEdit {{font-size:26px;}}
QComboBox::drop-down {{border:0; width:30px;}}
QComboBox::down-arrow {{width:9px; height:9px;}}
QTimeEdit::up-button, QTimeEdit::down-button {{border:0; width:28px; margin-right:6px;}}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QTimeEdit {{selection-background-color:{ACCENT}; selection-color:{CARD};}}
QLineEdit:focus,QTimeEdit:focus,QSpinBox:focus {{border-color:{ACCENT};}}
QPushButton:hover {{background:{ACCENT_SOFT};}}
QPushButton#primary {{background:{ACCENT}; color:{CARD};}}
QPushButton#primary:hover {{background:{ACCENT_DARK};}}
QPushButton:disabled, QPushButton#primary:disabled {{background:{ACCENT_SOFT};color:{TEXT_DIM};}}
"""


STATS_STYLE = f"""
QFrame#companionStats {{background:{CARD}; border:1px solid {CARD_BORDER}; border-radius:14px;}}
QFrame#statsLine {{background:{CARD_BORDER};}}
QLabel#statsHeading {{font-size:16px; font-weight:bold; color:{TEXT};}}
QLabel#statsDuration {{font-size:28px; font-weight:bold; color:{TEXT};}}
QLabel#statsTotal {{font-size:13px; color:{TEXT_DIM};}}
QLabel#chartTitle {{font-size:14px; color:{TEXT}; font-weight:bold;}}
QPushButton {{background:{CARD}; color:{TEXT_DIM}; padding:7px 20px; border:1px solid {CARD_BORDER}; border-radius:10px;}}
QPushButton:hover {{background:{ACCENT_SOFT};}}
QPushButton:checked {{background:{ACCENT}; color:{CARD}; border-color:{ACCENT};}}
"""

# 桌宠右键浮层
POPUP_BG = '#FFFEFA'
POPUP_HOVER = '#F5E9DA'
POPUP_DIVIDER = '#EDE3D7'
POPUP_OFF = '#CDC3B9'
POPUP_SHADOW = '#593419'
POPUP_STYLE = f"""
QFrame#petMenuPanel {{
    background: {POPUP_BG}; border: 1px solid {CARD_BORDER}; border-radius: 16px;
}}
QToolButton {{
    font: 12px "Microsoft YaHei UI"; background: transparent; border: none;
    border-radius: 10px; color: {TEXT}; padding: 0;
}}
QToolButton:hover, QToolButton:focus {{background: {POPUP_HOVER}; color: {ACCENT_DARK};}}
QFrame#petDivider {{background: {POPUP_DIVIDER};}}
"""
