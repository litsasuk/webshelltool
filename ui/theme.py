"""全局主题：深色 / 浅色色板、Qt 样式表与窗口外观工具。"""

from __future__ import annotations

import ctypes
import sys
from string import Template

from PySide6.QtCore import QRectF, QSettings, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPalette,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QWidget

from domain.configs import APP_NAME, SETTINGS_APP, SETTINGS_ORG

THEME_DARK = "dark"
THEME_LIGHT = "light"

_THEME_KEY = "ui/theme"

_DARK_BASE = {
    "BG": "#0E1116",
    "SIDEBAR": "#11151C",
    "CARD": "#131821",
    "CARD_HOVER": "#151B26",
    "DIALOG_BG": "#10141B",
    "BORDER": "#1F2531",
    "BORDER_STRONG": "#2B3445",
    "TEXT": "#E6EAF2",
    "TEXT_DIM": "#9AA4B5",
    "TEXT_FAINT": "#5C6474",
    "ACCENT": "#4F7DFF",
    "ACCENT_HOVER": "#6A92FF",
    "ACCENT_PRESSED": "#3E68E0",
    "GREEN": "#4ADE80",
    "AMBER": "#F5B544",
    "RED": "#FF7373",
    "PURPLE": "#B9A6FF",
    "JSP_TEXT": "#FFB454",
    "NAV_HOVER_BG": "#171C26",
    "NAV_HOVER_TEXT": "#D7DEEA",
    "NAV_ACTIVE_TEXT": "#A8C2FF",
    "NAV_GROUP_TEXT": "#565F70",
    "CONTROL_BG": "#171C26",
    "CONTROL_PRESSED_BG": "#121722",
    "CONTROL_HOVER_BORDER": "#374259",
    "DANGER_SOLID_BG": "#E5484D",
    "DANGER_SOLID_HOVER_BG": "#F05257",
    "ROW_ACTION_HOVER_BG": "#1D2431",
    "ROW_CONNECT_TEXT": "#8FB1FF",
    "ROW_DANGER_TEXT": "#B98088",
    "INPUT_BG": "#0F131A",
    "INPUT_BORDER": "#252D3A",
    "INPUT_HOVER_BORDER": "#2F3948",
    "SELECTION_BG": "#3357C9",
    "COMBO_SELECTED_BG": "#223055",
    "MENU_BG": "#151A23",
    "MENU_BORDER": "#29303D",
    "MENU_SELECTED_BG": "#1F2735",
    "SCROLL_HANDLE": "#2A3242",
    "SCROLL_HANDLE_HOVER": "#38445A",
}

_LIGHT_BASE = {
    "BG": "#F2F5FA",
    "SIDEBAR": "#FFFFFF",
    "CARD": "#FFFFFF",
    "CARD_HOVER": "#F8FAFD",
    "DIALOG_BG": "#FFFFFF",
    "BORDER": "#E3E8F0",
    "BORDER_STRONG": "#D2DAE5",
    "TEXT": "#1B2432",
    "TEXT_DIM": "#5D697C",
    "TEXT_FAINT": "#8B95A7",
    "ACCENT": "#3B6EF6",
    "ACCENT_HOVER": "#2F5FE0",
    "ACCENT_PRESSED": "#2853C8",
    "GREEN": "#16A34A",
    "AMBER": "#B45309",
    "RED": "#DC2626",
    "PURPLE": "#7C3AED",
    "JSP_TEXT": "#B45309",
    "NAV_HOVER_BG": "#F3F6FB",
    "NAV_HOVER_TEXT": "#1B2432",
    "NAV_ACTIVE_TEXT": "#2F5FE0",
    "NAV_GROUP_TEXT": "#98A2B3",
    "CONTROL_BG": "#FFFFFF",
    "CONTROL_PRESSED_BG": "#E9EEF6",
    "CONTROL_HOVER_BORDER": "#BCC7D7",
    "DANGER_SOLID_BG": "#DC2626",
    "DANGER_SOLID_HOVER_BG": "#C81E1E",
    "ROW_ACTION_HOVER_BG": "#EEF2F8",
    "ROW_CONNECT_TEXT": "#2F5FE0",
    "ROW_DANGER_TEXT": "#BE4A52",
    "INPUT_BG": "#FFFFFF",
    "INPUT_BORDER": "#D5DCE7",
    "INPUT_HOVER_BORDER": "#B9C4D4",
    "SELECTION_BG": "#2F5FE0",
    "COMBO_SELECTED_BG": "#EAF0FE",
    "MENU_BG": "#FFFFFF",
    "MENU_BORDER": "#E1E6EF",
    "MENU_SELECTED_BG": "#F1F4FA",
    "SCROLL_HANDLE": "#C9D2E0",
    "SCROLL_HANDLE_HOVER": "#B2BFD2",
}


def _rgba(hex_color: str, alpha: float) -> str:
    color = QColor(hex_color)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"


def _build_palette(base: dict[str, str]) -> dict[str, str]:
    """由基础色推导出半透明/状态色，避免两套主题重复维护。"""
    colors = dict(base)
    colors.update(
        {
            "NAV_ACTIVE_BG": _rgba(colors["ACCENT"], 0.12),
            "ONLINE_BG": _rgba(colors["GREEN"], 0.12),
            "OFFLINE_BG": _rgba(colors["RED"], 0.11),
            "CHECKING_BG": _rgba(colors["AMBER"], 0.11),
            "UNKNOWN_BG": _rgba(colors["TEXT_FAINT"], 0.13),
            "PHP_BG": _rgba(colors["PURPLE"], 0.09),
            "PHP_BORDER": _rgba(colors["PURPLE"], 0.25),
            "JSP_BG": _rgba(colors["JSP_TEXT"], 0.09),
            "JSP_BORDER": _rgba(colors["JSP_TEXT"], 0.23),
            "ROW_CONNECT_BG": _rgba(colors["ACCENT"], 0.09),
            "ROW_CONNECT_BORDER": _rgba(colors["ACCENT"], 0.26),
            "ROW_CONNECT_HOVER_BG": _rgba(colors["ACCENT"], 0.16),
            "ROW_DANGER_HOVER_BG": _rgba(colors["RED"], 0.10),
            "HERO_BG": _rgba(colors["ACCENT"], 0.09),
            "HERO_BORDER": _rgba(colors["ACCENT"], 0.22),
            "TOAST_SUCCESS_BORDER": _rgba(colors["GREEN"], 0.45),
            "TOAST_ERROR_BORDER": _rgba(colors["RED"], 0.45),
        }
    )
    return colors


DARK_PALETTE = _build_palette(_DARK_BASE)
LIGHT_PALETTE = _build_palette(_LIGHT_BASE)
PALETTES = {THEME_DARK: DARK_PALETTE, THEME_LIGHT: LIGHT_PALETTE}

_current_mode = THEME_DARK

_QSS_TEMPLATE = """
* { outline: none; }

QWidget { color: $TEXT; font-size: 13px; }
QMainWindow, #Root { background: $BG; }
QDialog { background: $DIALOG_BG; }

/* ---------- 侧边栏 ---------- */
#Sidebar { background: $SIDEBAR; border-right: 1px solid $BORDER; }
#LogoMark {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 $ACCENT, stop:1 #7C5CFF);
    border-radius: 9px; color: #FFFFFF; font-size: 17px; font-weight: 700;
}
#BrandName { font-size: 15px; font-weight: 700; color: $TEXT; }
#BrandCaption { font-size: 9px; color: $TEXT_FAINT; }
#NavGroup { font-size: 10px; color: $NAV_GROUP_TEXT; padding-left: 6px; }
QPushButton#NavButton {
    text-align: left; padding: 0 12px; border: none; border-radius: 8px;
    background: transparent; color: $TEXT_DIM; font-size: 13px;
}
QPushButton#NavButton:hover { background: $NAV_HOVER_BG; color: $NAV_HOVER_TEXT; }
QPushButton#NavButton:checked { background: $NAV_ACTIVE_BG; color: $NAV_ACTIVE_TEXT; font-weight: 600; }
QPushButton#ThemeToggle {
    text-align: left; padding: 0 12px; border: 1px solid $BORDER;
    border-radius: 8px; background: $SIDEBAR; color: $TEXT_DIM; font-size: 12px;
}
QPushButton#ThemeToggle:hover { background: $NAV_HOVER_BG; border-color: $BORDER_STRONG; color: $NAV_HOVER_TEXT; }
#SidebarDivider { background: $BORDER; border: none; }
#SidebarFooter { font-size: 10px; color: $TEXT_FAINT; }

/* ---------- 页面标题 ---------- */
QLabel#PageTitle { font-size: 20px; font-weight: 700; color: $TEXT; }
QLabel#PageSubtitle { font-size: 12px; color: $TEXT_DIM; }
QLabel#FilterHint { font-size: 11px; color: $TEXT_FAINT; }

/* ---------- 统计卡片 ---------- */
QFrame#StatCard { background: $CARD; border: 1px solid $BORDER; border-radius: 10px; }
QLabel#StatTitle { font-size: 12px; color: $TEXT_DIM; }
QLabel#StatValue { font-size: 22px; font-weight: 700; color: $TEXT; }
QLabel#CardDot { border-radius: 4px; }
QLabel#CardDot[tone="accent"] { background: $ACCENT; }
QLabel#CardDot[tone="green"] { background: $GREEN; }
QLabel#CardDot[tone="red"] { background: $RED; }
QLabel#CardDot[tone="amber"] { background: $AMBER; }

/* ---------- 资产列表 ---------- */
QFrame#AssetRow { background: $CARD; border: 1px solid $BORDER; border-radius: 10px; }
QFrame#AssetRow:hover { background: $CARD_HOVER; border-color: $BORDER_STRONG; }
QFrame#AssetRow[selected="true"] { background: $NAV_ACTIVE_BG; border-color: $ACCENT; }
QFrame#AssetRow[selected="true"]:hover { background: $NAV_ACTIVE_BG; border-color: $ACCENT_HOVER; }
QLabel#AssetName { font-size: 14px; font-weight: 600; color: $TEXT; }
QLabel#AssetUrl { color: $TEXT_DIM; }
QLabel#AssetOs { font-size: 10px; color: $TEXT_FAINT; }
QLabel#AssetOs[known="true"] { color: $TEXT_DIM; }
QLabel#Latency { font-size: 12px; color: $TEXT_DIM; }
QLabel#Latency[tone="good"] { color: $GREEN; }
QLabel#Latency[tone="warn"] { color: $AMBER; }
QLabel#Latency[tone="bad"] { color: $RED; }
QLabel#Latency[tone="muted"] { color: $TEXT_FAINT; }
QLabel#CheckedAt { font-size: 10px; color: $TEXT_FAINT; }

QLabel#StatusDot { border-radius: 4px; }
QLabel#StatusDot[state="online"] { background: $GREEN; }
QLabel#StatusDot[state="offline"] { background: $RED; }
QLabel#StatusDot[state="checking"] { background: $AMBER; }
QLabel#StatusDot[state="unknown"] { background: $TEXT_FAINT; }

QLabel#StatusPill { border-radius: 9px; padding: 1px 9px; font-size: 11px; font-weight: 600; }
QLabel#StatusPill[state="online"] { background: $ONLINE_BG; color: $GREEN; }
QLabel#StatusPill[state="offline"] { background: $OFFLINE_BG; color: $RED; }
QLabel#StatusPill[state="checking"] { background: $CHECKING_BG; color: $AMBER; }
QLabel#StatusPill[state="unknown"] { background: $UNKNOWN_BG; color: $TEXT_DIM; }

QLabel#TypeBadge {
    border: 1px solid transparent; border-radius: 5px; padding: 0px 7px;
    font-size: 10px; font-weight: 600;
}
QLabel#TypeBadge[shell="PHP"] { color: $PURPLE; background: $PHP_BG; border-color: $PHP_BORDER; }
QLabel#TypeBadge[shell="JSP"] { color: $JSP_TEXT; background: $JSP_BG; border-color: $JSP_BORDER; }

/* ---------- 按钮 ---------- */
QPushButton {
    background: $CONTROL_BG;
    border: 1px solid $BORDER_STRONG;
    border-radius: 7px;
    padding: 6px 14px;
    color: $TEXT;
    font-size: 12px;
}
QPushButton:hover { background: $ROW_ACTION_HOVER_BG; border-color: $CONTROL_HOVER_BORDER; }
QPushButton:pressed { background: $CONTROL_PRESSED_BG; }
QPushButton:disabled { color: $TEXT_FAINT; background: $BG; border-color: $BORDER; }

QPushButton[variant="primary"] {
    background: $ACCENT; border-color: $ACCENT; color: #FFFFFF; font-weight: 600;
}
QPushButton[variant="primary"]:hover { background: $ACCENT_HOVER; border-color: $ACCENT_HOVER; }
QPushButton[variant="primary"]:pressed { background: $ACCENT_PRESSED; }
QPushButton[variant="primary"]:disabled { background: $BORDER; border-color: $BORDER; color: $TEXT_FAINT; }

QPushButton[variant="ghost"] { background: transparent; border-color: transparent; color: $TEXT_DIM; }
QPushButton[variant="ghost"]:hover { background: $NAV_HOVER_BG; color: $TEXT; }

QPushButton[variant="danger"] { background: transparent; border-color: transparent; color: $RED; }
QPushButton[variant="danger"]:hover { background: $ROW_DANGER_HOVER_BG; }

QPushButton[variant="dangerSolid"] {
    background: $DANGER_SOLID_BG; border-color: $DANGER_SOLID_BG;
    color: #FFFFFF; font-weight: 600;
}
QPushButton[variant="dangerSolid"]:hover { background: $DANGER_SOLID_HOVER_BG; border-color: $DANGER_SOLID_HOVER_BG; }

QPushButton[variant="rowAction"] {
    background: transparent; border-color: transparent; color: $TEXT_DIM; padding: 4px 10px;
}
QPushButton[variant="rowAction"]:hover { background: $ROW_ACTION_HOVER_BG; color: $TEXT; }
QPushButton[variant="rowAction"]:disabled { background: transparent; border-color: transparent; color: $TEXT_FAINT; }

QPushButton[variant="rowConnect"] {
    background: $ROW_CONNECT_BG; border-color: $ROW_CONNECT_BORDER;
    color: $ROW_CONNECT_TEXT; padding: 4px 12px;
}
QPushButton[variant="rowConnect"]:hover { background: $ROW_CONNECT_HOVER_BG; }
QPushButton[variant="rowConnect"]:disabled {
    background: transparent; border-color: $BORDER; color: $TEXT_FAINT;
}

QPushButton[variant="rowDanger"] {
    background: transparent; border-color: transparent; color: $ROW_DANGER_TEXT; padding: 4px 10px;
}
QPushButton[variant="rowDanger"]:hover { background: $ROW_DANGER_HOVER_BG; color: $RED; }
QPushButton[variant="rowDanger"]:disabled { background: transparent; border-color: transparent; color: $TEXT_FAINT; }

/* ---------- 输入框 ---------- */
QLineEdit, QComboBox {
    background: $INPUT_BG; border: 1px solid $INPUT_BORDER; border-radius: 7px;
    padding: 7px 10px; color: $TEXT;
    selection-background-color: $SELECTION_BG; selection-color: #FFFFFF;
}
QLineEdit:hover, QComboBox:hover { border-color: $INPUT_HOVER_BORDER; }
QLineEdit:focus, QComboBox:focus { border-color: $ACCENT; }
QLineEdit:disabled, QComboBox:disabled {
    color: $TEXT_FAINT; background: $BG; border-color: $BORDER;
}
QLineEdit[invalid="true"] { border-color: $DANGER_SOLID_BG; }
QLineEdit#Search { padding: 6px 10px; }

QComboBox { padding-right: 28px; }
QComboBox::drop-down { border: none; width: 26px; background: transparent; }
QComboBox::down-arrow { image: none; width: 0px; height: 0px; }
QComboBox QAbstractItemView {
    background: $MENU_BG; border: none; border-radius: 0;
    padding: 4px; outline: 0;
    selection-background-color: transparent; selection-color: $TEXT;
}
QComboBox QAbstractItemView::item {
    min-height: 28px; padding: 4px 10px; border-radius: 5px;
    margin: 1px 2px;
}
QComboBox QAbstractItemView::item:hover { background: $NAV_HOVER_BG; }
QComboBox QAbstractItemView::item:selected {
    background: $COMBO_SELECTED_BG; color: $TEXT;
}
QComboBoxPrivateContainer { background: $MENU_BG; border: none; }

QLabel#FieldLabel { font-size: 12px; color: $TEXT_DIM; }
QLabel#FieldHint { font-size: 11px; color: $TEXT_FAINT; }
QLabel#ErrorLabel { font-size: 12px; color: $RED; }

/* ---------- 在线资产选择 ---------- */
QFrame#PickerRow { background: $CARD; border: 1px solid $BORDER; border-radius: 8px; }
QFrame#PickerRow:hover { background: $CARD_HOVER; border-color: $BORDER_STRONG; }
QLabel#PickerName { font-size: 13px; font-weight: 600; color: $TEXT; }
QLabel#PickerUrl { color: $TEXT_DIM; }
QLabel#PickerArrow { color: $ACCENT; font-size: 15px; font-weight: 700; }
QLabel#PickerCount { font-size: 11px; color: $TEXT_FAINT; }
QLabel#PickerEmptyGlyph { font-size: 22px; color: $TEXT_FAINT; }
QLabel#PickerEmptyTitle { font-size: 14px; font-weight: 600; color: $TEXT; }
QLabel#PickerEmptyHint { font-size: 12px; color: $TEXT_FAINT; }

/* ---------- 对话框 ---------- */
QLabel#DialogTitle { font-size: 18px; font-weight: 700; }
QLabel#DialogSubtitle { font-size: 12px; color: $TEXT_DIM; }
QLabel#DialogMessage { font-size: 12px; color: $TEXT_DIM; }
QLabel#DialogErrorGlyph {
    background: $OFFLINE_BG; border: 1px solid $TOAST_ERROR_BORDER;
    border-radius: 19px; color: $RED; font-size: 20px; font-weight: 700;
}

/* ---------- 空状态 ---------- */
QFrame#EmptyState { background: $BG; border: 1px dashed $BORDER_STRONG; border-radius: 12px; }
QLabel#EmptyGlyph { font-size: 26px; color: $TEXT_FAINT; }
QLabel#EmptyTitle { font-size: 15px; font-weight: 600; color: $TEXT; }
QLabel#EmptyHint { font-size: 12px; color: $TEXT_FAINT; }

/* ---------- 占位页 ---------- */
QFrame#PlaceholderCard { background: $CARD; border: 1px solid $BORDER; border-radius: 14px; }
QLabel#PlaceholderGlyph {
    background: $HERO_BG; border: 1px solid $HERO_BORDER; border-radius: 14px;
    color: $ROW_CONNECT_TEXT; font-size: 24px;
}
QLabel#PlaceholderTitle { font-size: 18px; font-weight: 700; }
QLabel#PlaceholderDesc { font-size: 12px; color: $TEXT_DIM; }
QLabel#Chip {
    background: $NAV_HOVER_BG; border: 1px solid $BORDER_STRONG; border-radius: 11px;
    padding: 4px 12px; font-size: 11px; color: $TEXT_DIM;
}
QLabel#PlaceholderNote { font-size: 11px; color: $TEXT_FAINT; }

/* ---------- 滚动区域 ---------- */
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollArea::corner { background: transparent; }
QAbstractScrollArea::corner { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: $SCROLL_HANDLE; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $SCROLL_HANDLE_HOVER; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal {
    background: $SCROLL_HANDLE; border-radius: 4px; min-width: 30px;
}
QScrollBar::handle:horizontal:hover { background: $SCROLL_HANDLE_HOVER; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}

/* ---------- 菜单与提示 ---------- */
QMenu { background: $MENU_BG; border: 1px solid $MENU_BORDER; border-radius: 8px; padding: 6px; }
QMenu::item { padding: 7px 26px 7px 12px; border-radius: 6px; color: $TEXT; font-size: 12px; }
QMenu::item:selected { background: $MENU_SELECTED_BG; }
QMenu::item:disabled { color: $TEXT_FAINT; }
QMenu::separator { height: 1px; background: $BORDER; margin: 5px 6px; }

QToolTip {
    background: $MENU_BG; border: 1px solid $BORDER_STRONG; color: $TEXT;
    padding: 5px 8px; border-radius: 6px; font-size: 11px;
}

/* ---------- Toast ---------- */
QLabel#Toast {
    background: $MENU_BG; border: 1px solid $BORDER_STRONG; border-radius: 8px;
    padding: 8px 18px; font-size: 12px; color: $TEXT;
}
QLabel#Toast[tone="success"] { border-color: $TOAST_SUCCESS_BORDER; color: $GREEN; }
QLabel#Toast[tone="error"] { border-color: $TOAST_ERROR_BORDER; color: $RED; }

/* ---------- 虚拟终端（Termius 风格，固定深色画布） ---------- */
QFrame#TerminalCard { background: #0B0F16; border: 1px solid #232C3A; border-radius: 12px; }
QFrame#TerminalBar {
    background: #121A26; border: none; border-bottom: 1px solid #232C3A;
    border-top-left-radius: 12px; border-top-right-radius: 12px;
}
QFrame#TerminalTab { background: transparent; border: 1px solid transparent; border-radius: 7px; }
QFrame#TerminalTab:hover { background: #1A2431; }
QFrame#TerminalTab[selected="true"] { background: #1E2937; border-color: #2F3B4E; }
QLabel#TerminalTabTitle { color: #9AA8BC; font-size: 12px; font-weight: 600; }
QLabel#TerminalTabTitle[active="true"] { color: #E8EEF7; }
QPushButton#TerminalTabClose {
    background: transparent; border: none; border-radius: 5px; padding: 0;
    color: #66758A; font-size: 13px;
}
QPushButton#TerminalTabClose:hover { background: #2A3546; color: #E8EEF7; }
QPushButton#TerminalAddTab {
    background: transparent; border: 1px solid transparent; border-radius: 6px;
    padding: 0; color: #8B98AC; font-size: 15px;
}
QPushButton#TerminalAddTab:hover {
    background: #1A2431; border-color: #2A3546; color: #E8EEF7;
}
QLabel#TerminalStatus { color: #8B98AC; font-size: 11px; }
QLabel#TerminalMeta { color: #66758A; font-size: 11px; }
QLabel#TerminalStatusDot { border-radius: 4px; }
QLabel#TerminalStatusDot[state="online"] { background: #3DDC84; }
QLabel#TerminalStatusDot[state="connecting"] { background: #F5B544; }
QLabel#TerminalStatusDot[state="offline"] { background: #FF6B6B; }
QPushButton#TerminalBarButton {
    background: transparent; border: 1px solid #2A3546; border-radius: 6px;
    color: #A8B6C9; padding: 3px 9px; font-size: 11px;
}
QPushButton#TerminalBarButton:hover { background: #1A2431; color: #E8EEF7; border-color: #3A475C; }
QPushButton#TerminalBarButton:disabled { color: #5F6C7F; border-color: #232C3A; background: transparent; }
QFrame#TerminalScreen {
    background: #0B0F16; border: none;
    border-bottom-left-radius: 12px; border-bottom-right-radius: 12px;
}
QStackedWidget#TerminalSessionStack {
    background: #0B0F16;
    border-bottom-left-radius: 12px; border-bottom-right-radius: 12px;
}
QTextEdit#TerminalOutput {
    background: transparent; border: none; color: #D7E1EE;
    selection-background-color: #254B73; selection-color: #FFFFFF;
}
QTextEdit#TerminalOutput QScrollBar:vertical { background: transparent; width: 8px; }
QTextEdit#TerminalOutput QScrollBar::handle:vertical {
    background: #2A3546; border-radius: 4px; min-height: 24px;
}

/* ---------- 文件管理 ---------- */
QFrame#FileBrowserPane, QFrame#EditorPane {
    background: $CARD; border: 1px solid $BORDER; border-radius: 10px;
}
QLabel#PaneTitle { font-size: 13px; font-weight: 600; color: $TEXT; }
QLabel#PaneHint { font-size: 10px; color: $TEXT_FAINT; }
QLabel#StatusChip {
    font-size: 11px; color: $TEXT_FAINT; background: transparent;
    border: 1px solid $BORDER; border-radius: 10px; padding: 2px 10px;
}
QFrame#FileTargetBar { background: transparent; border: none; }
QFrame#FileTargetTab { background: $CARD; border: 1px solid $BORDER; border-radius: 7px; }
QFrame#FileTargetTab:hover { background: $CARD_HOVER; border-color: $BORDER_STRONG; }
QFrame#FileTargetTab[selected="true"] { background: $NAV_ACTIVE_BG; border-color: $ACCENT; }
QLabel#FileTargetTabTitle { color: $TEXT_DIM; font-size: 12px; font-weight: 600; }
QLabel#FileTargetTabTitle[active="true"] { color: $NAV_ACTIVE_TEXT; }
QPushButton#FileTargetClose {
    background: transparent; border: none; border-radius: 5px; padding: 0;
    color: $TEXT_FAINT; font-size: 13px;
}
QPushButton#FileTargetClose:hover { background: $ROW_ACTION_HOVER_BG; color: $TEXT; }
QPushButton#FileAddTarget {
    background: transparent; border: 1px solid transparent; border-radius: 6px;
    padding: 0; color: $TEXT_DIM; font-size: 15px;
}
QPushButton#FileAddTarget:hover { background: $NAV_HOVER_BG; border-color: $BORDER; color: $TEXT; }
QTreeWidget#FileTree {
    background: transparent; border: none; color: $TEXT; font-size: 12px; outline: 0;
}
QTreeWidget#FileTree::item { height: 26px; padding-left: 4px; border-radius: 6px; }
QTreeWidget#FileTree::item:hover { background: $NAV_HOVER_BG; }
QFrame#EditorHeader { background: transparent; border: none; border-bottom: 1px solid $BORDER; }
QLabel#EditorFileName { font-size: 13px; font-weight: 600; color: $TEXT; }
QLabel#EditorPath { font-size: 10px; color: $TEXT_FAINT; }
QLabel#EditorLang {
    font-size: 10px; font-weight: 600; color: $ROW_CONNECT_TEXT;
    background: $HERO_BG; border: 1px solid $HERO_BORDER; border-radius: 5px;
    padding: 1px 7px;
}
QLabel#EditorDirty { font-size: 11px; color: $AMBER; }
QPlainTextEdit#CodeEditor {
    background: $CARD; border: none; color: $TEXT;
    selection-background-color: $SELECTION_BG; selection-color: #FFFFFF;
}
QPlainTextEdit#CodeEditor:disabled { color: $TEXT_FAINT; background: $BG; }
QFrame#EditorStatusBar { background: transparent; border: none; border-top: 1px solid $BORDER; }
QLabel#EditorStatus { font-size: 10px; color: $TEXT_FAINT; }
QSplitter::handle { background: transparent; }

/* ---------- 数据库管理 ---------- */
QFrame#DbBrowserPane, QFrame#SqlPane {
    background: $CARD; border: 1px solid $BORDER; border-radius: 10px;
}
QListWidget#DbList, QListWidget#TableList {
    background: transparent; border: none; outline: 0; color: $TEXT; font-size: 12px;
}
QListWidget#DbList::item, QListWidget#TableList::item {
    height: 28px; padding-left: 6px; border-radius: 6px;
}
QListWidget#DbList::item:hover, QListWidget#TableList::item:hover {
    background: $NAV_HOVER_BG;
}
QListWidget#DbList::item:selected, QListWidget#TableList::item:selected {
    background: $NAV_ACTIVE_BG; color: $NAV_ACTIVE_TEXT;
}
QTableWidget#SqlResult {
    background: $CARD; alternate-background-color: $CARD_HOVER; border: none;
    color: $TEXT; selection-background-color: $NAV_ACTIVE_BG;
    selection-color: $TEXT; gridline-color: $BORDER;
}
QTableWidget#SqlResult::item { padding: 3px 6px; }
QTableWidget#SqlResult QHeaderView::section {
    background: $BG; color: $TEXT_DIM; border: none;
    border-bottom: 1px solid $BORDER; padding: 6px 8px; font-weight: 600;
}
QTableWidget#SqlResult QTableCornerButton::section { background: $BG; border: none; }
QLabel#SqlMessage { font-size: 12px; color: $TEXT_DIM; padding: 24px; }
QLabel#SqlMessage[error="true"] { color: $RED; }

/* ---------- 设置 ---------- */
QFrame#SettingsCard { background: $CARD; border: 1px solid $BORDER; border-radius: 10px; }
QLabel#SettingsTitle { font-size: 14px; font-weight: 600; color: $TEXT; }
QLabel#SettingsDesc { font-size: 11px; color: $TEXT_FAINT; }
QFrame#SettingsDivider { background: $BORDER; border: none; max-height: 1px; }
QLabel#ProxyStatus { font-size: 11px; color: $TEXT_FAINT; }
QLabel#ProxyStatus[active="true"] { color: $GREEN; }
QCheckBox { color: $TEXT; font-size: 12px; spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid $BORDER_STRONG;
    border-radius: 4px; background: $INPUT_BG;
}
QCheckBox::indicator:hover { border-color: $ACCENT; }
QCheckBox::indicator:checked { background: $ACCENT; border-color: $ACCENT; }
QCheckBox::indicator:disabled { background: $BG; border-color: $BORDER; }
QCheckBox:disabled { color: $TEXT_FAINT; }

/* ---------- WebShell 生成 ---------- */
QFrame#GeneratorCard, QFrame#GeneratorPreviewCard {
    background: $CARD; border: 1px solid $BORDER; border-radius: 10px;
}
QLabel#GeneratorCardTitle { font-size: 14px; font-weight: 600; color: $TEXT; }
QLabel#GeneratorSectionLabel { font-size: 11px; font-weight: 600; color: $TEXT_DIM; }
QLabel#GeneratorPreviewTitle { font-size: 14px; font-weight: 600; color: $TEXT; }
QFrame#GeneratorStepRow { background: $BG; border: 1px solid $BORDER; border-radius: 8px; }
QPushButton#StepIconButton {
    background: transparent; border: 1px solid $BORDER; border-radius: 5px;
    padding: 0; color: $TEXT_DIM; font-size: 12px;
}
QPushButton#StepIconButton:hover { border-color: $ACCENT; color: $TEXT; }
QPushButton#StepIconButton:disabled { color: $TEXT_FAINT; border-color: $BORDER; }
QPushButton#GeneratorSegment {
    background: $BG; border: 1px solid $BORDER_STRONG; border-radius: 6px;
    color: $TEXT_DIM; padding: 4px 18px; font-size: 12px;
}
QPushButton#GeneratorSegment:hover { border-color: $ACCENT; color: $TEXT; }
QPushButton#GeneratorSegment:checked {
    background: $ACCENT; border-color: $ACCENT; color: #FFFFFF;
}
QPlainTextEdit#GeneratorRequestPreview {
    background: $INPUT_BG; border: 1px solid $BORDER; border-radius: 6px;
    color: $TEXT; padding: 8px; font-size: 11px;
    selection-background-color: $SELECTION_BG; selection-color: #FFFFFF;
}
QPlainTextEdit#GeneratorRequestPreview:focus {
    border-color: $ACCENT;
}
"""


def get_mode() -> str:
    return _current_mode


def is_dark() -> bool:
    return _current_mode == THEME_DARK


def palette(mode: str | None = None) -> dict[str, str]:
    return PALETTES.get(mode or _current_mode, DARK_PALETTE)


def build_qss(mode: str | None = None) -> str:
    return Template(_QSS_TEMPLATE).substitute(palette(mode))


def apply_theme(app: QApplication, mode: str, persist: bool = False) -> None:
    global _current_mode
    if mode not in PALETTES:
        mode = THEME_DARK
    _current_mode = mode
    colors = PALETTES[mode]

    qt_palette = app.palette()
    qt_palette.setColor(QPalette.Window, QColor(colors["BG"]))
    qt_palette.setColor(QPalette.Base, QColor(colors["CARD"]))
    qt_palette.setColor(QPalette.Text, QColor(colors["TEXT"]))
    qt_palette.setColor(QPalette.WindowText, QColor(colors["TEXT"]))
    qt_palette.setColor(QPalette.Button, QColor(colors["CARD"]))
    qt_palette.setColor(QPalette.ButtonText, QColor(colors["TEXT"]))
    qt_palette.setColor(QPalette.PlaceholderText, QColor(colors["TEXT_FAINT"]))
    qt_palette.setColor(QPalette.Highlight, QColor(colors["SELECTION_BG"]))
    qt_palette.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    qt_palette.setColor(QPalette.ToolTipBase, QColor(colors["MENU_BG"]))
    qt_palette.setColor(QPalette.ToolTipText, QColor(colors["TEXT"]))
    app.setPalette(qt_palette)

    app.setStyleSheet(build_qss(mode))
    if persist:
        settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
        settings.setValue(_THEME_KEY, mode)
        settings.sync()


def mono_font(pixel_size: int = 11) -> QFont:
    font = QFont()
    font.setFamilies(["Cascadia Mono", "Consolas", "Courier New"])
    font.setPixelSize(pixel_size)
    return font


def make_app_icon(size: int = 64) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    rect = QRectF(2, 2, size - 4, size - 4)
    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor("#4F7DFF"))
    gradient.setColorAt(1.0, QColor("#7C5CFF"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(rect, size * 0.26, size * 0.26)

    painter.setPen(QColor("#FFFFFF"))
    font = QFont()
    font.setFamilies(["Segoe UI", "Microsoft YaHei UI"])
    font.setPixelSize(int(size * 0.44))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(rect, Qt.AlignCenter, "W")
    painter.end()
    return QIcon(pixmap)


def apply_dark_title_bar(widget: QWidget, dark: bool | None = None) -> None:
    """Windows 10/11 标题栏明暗切换；其他平台静默跳过。"""
    if sys.platform != "win32":
        return
    if dark is None:
        dark = _current_mode == THEME_DARK
    try:
        hwnd = int(widget.winId())
        value = ctypes.c_int(1 if dark else 0)
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_uint,
        ]
        set_attribute.restype = ctypes.c_long
        for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE 新旧编号
            set_attribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


def configure_application(app: QApplication, mode: str | None = None) -> None:
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(SETTINGS_ORG)
    app.setStyle("Fusion")

    font = QFont()
    font.setFamilies(["Microsoft YaHei UI", "Segoe UI", "PingFang SC"])
    font.setPointSizeF(9.5)
    app.setFont(font)

    if mode is None:
        saved = QSettings(SETTINGS_ORG, SETTINGS_APP).value(_THEME_KEY, THEME_DARK)
        mode = str(saved) if str(saved) in PALETTES else THEME_DARK
    apply_theme(app, mode)
    app.setWindowIcon(make_app_icon())
