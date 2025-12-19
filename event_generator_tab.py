import os
import json
import traceback
from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
    QTableWidget, QTableWidgetItem, QComboBox, QFileDialog, 
    QScrollArea, QFrame, QHeaderView, QSplitter, QTextEdit, QCheckBox, QMessageBox, QLineEdit
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtGui import QColor, QFont

from interfaces.base_tab_module import BaseTabModule
from ui.theme import DARK_STYLES, DARK_COLORS, CUSTOM
from ui.scaling_manager import get_scaled_font_size, get_scaled_size
from ui.modern_menu import setModernStyle

# 캐릭터 상태용 색상 팔레트
STATE_COLORS = ["#FFA7A7", "#FFC19E", "#FFE08C", "#CEF279", "#B2CCFF", "#D1B2FF"]

def get_state_color(index: int) -> str:
    if index <= 0: return "#FFFFFF"
    return STATE_COLORS[(index - 1) % len(STATE_COLORS)]

class EventGeneratorTabModule(BaseTabModule):
    def __init__(self):
        super().__init__()
        self.widget = None
    def get_tab_title(self) -> str: return "📅 Event Matrix Generator" 
    def get_tab_order(self) -> int: return 6 
    def get_tab_type(self) -> str: return 'core'
    def create_widget(self, parent: QWidget) -> QWidget:
        try:
            if self.widget is None: self.widget = EventGeneratorTab(self.app_context, parent)
            return self.widget
        except Exception as e:
            print(f"❌ EventGeneratorTab 생성 실패: {e}")
            traceback.print_exc()
            return QWidget(parent)

class CharacterSlotWidget(QFrame):
    state_changed = pyqtSignal()
    removed = pyqtSignal(object)

    def __init__(self, slot_id: int, wildcard_manager, parent=None):
        super().__init__(parent)
        self.slot_id = slot_id
        self.wm = wildcard_manager
        self.state_files = []
        self.base_line_count = -1 
        self.init_ui()

    def init_ui(self):
        self.setStyleSheet(f"QFrame {{ background-color: {DARK_COLORS['bg_secondary']}; border: 1px solid {DARK_COLORS['border']}; border-radius: 6px; }} QLabel {{ color: {DARK_COLORS['text_primary']}; border: none; background: transparent; }}")
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        self.label = QLabel(f"👤 캐릭터 {self.slot_id}")
        self.label.setStyleSheet(f"font-weight: bold; font-size: {get_scaled_font_size(14)}px;")
        btn_layout = QHBoxLayout()
        add_btn = QPushButton("파일 추가"); add_btn.setStyleSheet(DARK_STYLES['secondary_button']); add_btn.clicked.connect(self.add_state_file)
        del_btn = QPushButton("삭제"); del_btn.setStyleSheet("background-color: #A33; color: white; border-radius: 4px; padding: 2px 8px;"); del_btn.clicked.connect(lambda: self.removed.emit(self))
        btn_layout.addWidget(add_btn); btn_layout.addWidget(del_btn)
        header.addWidget(self.label); header.addStretch(); header.addLayout(btn_layout); layout.addLayout(header)
        self.file_list_layout = QVBoxLayout(); layout.addLayout(self.file_list_layout)

    def add_state_file(self, file_path=None):
        if not file_path:
            p, _ = QFileDialog.getOpenFileName(self, "와일드카드 선택", "wildcards", "*.txt")
        else:
            p = file_path
            
        if not p or not os.path.exists(p): return False
        
        try:
            rel = os.path.relpath(p, os.path.join(os.getcwd(), 'wildcards'))
            name = Path(rel).with_suffix('').as_posix()
            lines = self.wm.wildcard_dict_tree.get(name, [])
            if self.base_line_count == -1: self.base_line_count = len(lines)
            elif self.base_line_count != len(lines):
                if not file_path: QMessageBox.warning(self, "데이터 불일치", f"라인 수가 일치하지 않습니다.")
                return False
            self.state_files.append(name); self.refresh_list(); self.state_changed.emit()
            return True
        except: return False

    def refresh_list(self):
        while self.file_list_layout.count():
            item = self.file_list_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()
            elif item.layout():
                while item.layout().count():
                    si = item.layout().takeAt(0)
                    if si.widget(): si.widget().deleteLater()
        for idx, name in enumerate(self.state_files):
            file_row = QHBoxLayout()
            lbl = QLabel(f"[{idx}] {name.split('/')[-1]}")
            lbl.setStyleSheet(f"color: {get_state_color(idx)}; font-size: {get_scaled_font_size(14)}px;")
            f_del_btn = QPushButton("×"); f_del_btn.setFixedSize(22, 22); f_del_btn.setStyleSheet("background: #444; color: white; border-radius: 11px; font-weight: bold;")
            f_del_btn.clicked.connect(lambda _, i=idx: self.remove_specific_file(i))
            file_row.addWidget(lbl); file_row.addStretch(); file_row.addWidget(f_del_btn); self.file_list_layout.addLayout(file_row)

    def remove_specific_file(self, index):
        if 0 <= index < len(self.state_files):
            self.state_files.pop(index)
            if not self.state_files: self.base_line_count = -1
            self.refresh_list(); self.state_changed.emit()

class EventGeneratorTab(QWidget):
    def __init__(self, app_context, parent=None):
        super().__init__(parent)
        self.app_context = app_context
        self.slots = []; self.event_wildcard = None; self.bg_wildcard = None
        self.pending_tasks = []; self.is_running = False; self.is_processing = False
        self.generated_count = 0
        self.init_ui()
        self.app_context.subscribe("generation_completed_for_redirect", self._on_gen_finished)

    def init_ui(self):
        self.setStyleSheet(f"background-color: {DARK_COLORS['bg_primary']};")
        layout = QHBoxLayout(self); layout.setContentsMargins(8, 8, 8, 8)
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        
        left_panel = QScrollArea(); left_panel.setWidgetResizable(True)
        left_panel.setStyleSheet(f"QScrollArea {{ border: none; background-color: {DARK_COLORS['bg_primary']}; }}")
        left_content = QWidget(); left_content.setStyleSheet(f"background-color: {DARK_COLORS['bg_primary']};")
        self.left_layout = QVBoxLayout(left_content)
        
        slot_header = QHBoxLayout()
        slot_label = QLabel("캐릭터 슬롯"); slot_label.setStyleSheet("color: white; font-weight: bold;")
        add_slot_btn = QPushButton("+ 슬롯 추가"); add_slot_btn.setStyleSheet(DARK_STYLES['secondary_button']); add_slot_btn.clicked.connect(self.add_character_slot)
        slot_header.addWidget(slot_label); slot_header.addWidget(add_slot_btn); self.left_layout.addLayout(slot_header)
        self.slot_container = QVBoxLayout(); self.left_layout.addLayout(self.slot_container)
        
        eb_group = QFrame(); eb_group.setStyleSheet(DARK_STYLES['compact_card']); eb_layout = QVBoxLayout(eb_group)
        self.event_btn = self._create_file_selector("이벤트 추가", self.select_event_wildcard, self.reset_event, eb_layout)
        self.bg_btn = self._create_file_selector("배경 추가 (선택)", self.select_bg_wildcard, self.reset_bg, eb_layout)
        self.left_layout.addWidget(eb_group); self.left_layout.addStretch()
        left_panel.setWidget(left_content)

        right_panel = QWidget(); right_layout = QVBoxLayout(right_panel)
        right_splitter = QSplitter(Qt.Orientation.Vertical)
        self.config_table = self._create_styled_table(["이벤트 리스트", "배경 선택"])
        
        preview_box = QFrame(); preview_v = QVBoxLayout(preview_box); preview_v.setContentsMargins(0,0,0,0)
        preview_header_layout = QHBoxLayout()
        preview_label = QLabel("👁️ 생성 리스트 미리보기")
        preview_label.setStyleSheet("color: #aaa; font-weight: bold;")
        preview_header_layout.addWidget(preview_label)
        
        self.preview_limit_edit = QLineEdit("100")
        self.preview_limit_edit.setFixedWidth(60)
        self.preview_limit_edit.setStyleSheet(DARK_STYLES['compact_lineedit'])
        self.preview_limit_edit.textChanged.connect(self.update_preview_table)
        
        preview_header_layout.addStretch()
        preview_header_layout.addWidget(QLabel("미리보기 최대 제한:", styleSheet="color: #aaa;"))
        preview_header_layout.addWidget(self.preview_limit_edit)
        
        self.preview_table = self._create_styled_table(["ID", "이벤트", "배경"])
        self.preview_table.verticalHeader().setVisible(False); self.config_table.verticalHeader().setVisible(False)
        
        preview_v.addLayout(preview_header_layout)
        preview_v.addWidget(self.preview_table)
        
        right_splitter.addWidget(self._wrap_table("⚙️ 이벤트별 상태/배경 설정", self.config_table))
        right_splitter.addWidget(preview_box) 
        right_splitter.setSizes([400, 600]); right_layout.addWidget(right_splitter, stretch=9)
        
        prompt_frame = QFrame(); prompt_frame.setStyleSheet(DARK_STYLES['compact_card']); pf_layout = QVBoxLayout(prompt_frame)
        pf_layout.setContentsMargins(4, 4, 4, 4); pf_layout.setSpacing(2)
        h_ed = QHBoxLayout()
        self.prefix_edit = self._create_compact_edit("선행 고정 프롬프트", h_ed); self.postfix_edit = self._create_compact_edit("후행 고정 프롬프트", h_ed)
        pf_layout.addLayout(h_ed); self.neg_edit = self._create_compact_edit("네거티브 프롬프트 (UC)", pf_layout); right_layout.addWidget(prompt_frame, stretch=1)
        
        ctrl_layout = QHBoxLayout()
        self.stop_btn = QPushButton("⏹️ 중단"); self.stop_btn.setStyleSheet(DARK_STYLES['secondary_button']); self.stop_btn.clicked.connect(self.stop_generation)
        self.save_cfg_btn = QPushButton("💾 설정 저장"); self.save_cfg_btn.setStyleSheet(DARK_STYLES['secondary_button']); self.save_cfg_btn.clicked.connect(self.save_config)
        self.load_cfg_btn = QPushButton("📂 설정 불러오기"); self.load_cfg_btn.setStyleSheet(DARK_STYLES['secondary_button']); self.load_cfg_btn.clicked.connect(self.load_config)
        
        ctrl_layout.addWidget(self.stop_btn); ctrl_layout.addWidget(self.save_cfg_btn); ctrl_layout.addWidget(self.load_cfg_btn)
        ctrl_layout.addWidget(QLabel("최대 생성 제한:", styleSheet="color: #aaa; margin-left: 10px;"))
        self.max_limit_edit = QLineEdit("0")
        self.max_limit_edit.setFixedWidth(50)
        self.max_limit_edit.setStyleSheet(DARK_STYLES['compact_lineedit'])
        ctrl_layout.addWidget(self.max_limit_edit)
        ctrl_layout.addStretch()
        
        self.loop_gen_cb = QCheckBox("♻️ 반복 순회"); self.loop_gen_cb.setStyleSheet(DARK_STYLES['dark_checkbox'])
        self.external_prompt_cb = QCheckBox("🎨 메인 모듈 프롬프트 설정 사용"); self.external_prompt_cb.setStyleSheet(DARK_STYLES['dark_checkbox'])
        self.automation_delay_cb = QCheckBox("🤖 자동화 지연시간 연동"); self.automation_delay_cb.setStyleSheet(DARK_STYLES['dark_checkbox'])
        ctrl_layout.addWidget(self.loop_gen_cb); ctrl_layout.addWidget(self.external_prompt_cb); ctrl_layout.addWidget(self.automation_delay_cb)
        
        # [수정] 입력창 -> 라벨 순서로 변경
        self.start_id_edit = QLineEdit("1")
        self.start_id_edit.setFixedWidth(40)
        self.start_id_edit.setStyleSheet(DARK_STYLES['compact_lineedit'])
        ctrl_layout.addWidget(self.start_id_edit)
        ctrl_layout.addWidget(QLabel("번부터 생성", styleSheet="color: #aaa; margin-left: 5px;"))

        self.send_btn = QPushButton("🚀 생성 시작"); self.send_btn.setStyleSheet(DARK_STYLES['primary_button'])
        self.send_btn.setFixedHeight(40); self.send_btn.setMinimumWidth(120); self.send_btn.clicked.connect(self.start_generation)
        ctrl_layout.addWidget(self.send_btn); right_layout.addLayout(ctrl_layout)
        
        main_splitter.addWidget(left_panel); main_splitter.addWidget(right_panel); main_splitter.setSizes([280, 1120]); layout.addWidget(main_splitter)

    def _create_styled_table(self, headers):
        t = QTableWidget(); t.setColumnCount(len(headers)); t.setHorizontalHeaderLabels(headers); t.setTextElideMode(Qt.TextElideMode.ElideNone)
        t.setStyleSheet(f"QTableWidget {{ background-color: {DARK_COLORS['bg_secondary']}; color: white; border: 1px solid {DARK_COLORS['border']}; gridline-color: #444; }} QHeaderView::section {{ background-color: {DARK_COLORS['bg_tertiary']}; color: white; padding: 6px; border: 1px solid #444; font-weight: bold; }}")
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive); t.setWordWrap(False); t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded); return t

    def _create_compact_edit(self, label, layout):
        v = QVBoxLayout(); v.setSpacing(2); lbl = QLabel(label); lbl.setStyleSheet("color:#bbb; font-size:12px; font-weight:bold;"); lbl.setFixedHeight(25); v.addWidget(lbl)
        edit = QTextEdit(); edit.setFixedHeight(50); edit.setAcceptRichText(False); setModernStyle(edit); v.addWidget(edit)
        if isinstance(layout, QHBoxLayout): layout.addLayout(v)
        else: layout.addLayout(v)
        return edit

    def _create_drag_cell(self, text, color="#FFFFFF"):
        le = QLineEdit(text); le.setReadOnly(True); le.setStyleSheet(f"background: transparent; color: {color}; border: none; padding: 4px; font-size: {get_scaled_font_size(13)}px;"); le.setCursorPosition(0); return le

    def _create_file_selector(self, text, slot_func, reset_func, layout):
        h = QHBoxLayout(); btn = QPushButton(text); btn.setStyleSheet(DARK_STYLES['secondary_button']); btn.clicked.connect(slot_func); res = QPushButton("X"); res.setFixedWidth(30); res.clicked.connect(reset_func); h.addWidget(btn); h.addWidget(res); layout.addLayout(h); return btn

    def _wrap_table(self, title, table):
        f = QFrame(); v = QVBoxLayout(f); v.setContentsMargins(2,2,2,2); lbl = QLabel(title); lbl.setStyleSheet("color: #aaa; font-weight: bold; margin-bottom: 2px;"); v.addWidget(lbl); v.addWidget(table); return f

    def save_config(self):
        config = {
            "slots": [s.state_files for s in self.slots],
            "event_wildcard": self.event_wildcard,
            "bg_wildcard": self.bg_wildcard,
            "mappings": [],
            "prefix": self.prefix_edit.toPlainText(),
            "postfix": self.postfix_edit.toPlainText(),
            "negative": self.neg_edit.toPlainText(),
            "loop": self.loop_gen_cb.isChecked(),
            "ext_prompt": self.external_prompt_cb.isChecked(),
            "ext_delay": self.automation_delay_cb.isChecked(),
            "max_limit": self.max_limit_edit.text()
        }
        for i in range(self.config_table.rowCount()):
            bg_cb = self.config_table.cellWidget(i, 1)
            char_cbs = [self.config_table.cellWidget(i, 2 + s_idx) for s_idx in range(len(self.slots))]
            config["mappings"].append({
                "bg_idx": bg_cb.currentIndex() if bg_cb else 0,
                "char_idxs": [cb.currentIndex() if cb else 0 for cb in char_cbs]
            })
        
        p, _ = QFileDialog.getSaveFileName(self, "설정 저장", "", "JSON Files (*.json)")
        if p:
            try:
                with open(p, 'w', encoding='utf-8') as f:
                    json.dump(config, f, indent=4, ensure_ascii=False)
                print(f"✅ 설정 저장 완료: {p}")
            except Exception as e:
                QMessageBox.critical(self, "저장 실패", f"설정 저장에 실패했습니다.\n사유: {str(e)}")

    def load_config(self):
        p, _ = QFileDialog.getOpenFileName(self, "설정 불러오기", "", "JSON Files (*.json)")
        if not p: return
        try:
            with open(p, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            wm = self.app_context.wildcard_manager
            base_path = os.path.join(os.getcwd(), 'wildcards')
            
            def check_file(name):
                if not name: return True
                return name in wm.wildcard_dict_tree

            if not check_file(data.get("event_wildcard")) or not check_file(data.get("bg_wildcard")):
                raise FileNotFoundError("이벤트 또는 배경 파일을 찾을 수 없습니다.")

            while self.slots: self.remove_character_slot(self.slots[0])
            
            for slot_files in data.get("slots", []):
                self.add_character_slot()
                current_slot = self.slots[-1]
                for f_name in slot_files:
                    f_path = os.path.join(base_path, f"{f_name}.txt")
                    if not current_slot.add_state_file(f_path):
                        raise FileNotFoundError(f"캐릭터 파일 {f_name}을 찾을 수 없습니다.")

            self.event_wildcard = data.get("event_wildcard")
            self.event_btn.setText(f"이벤트: {self.event_wildcard}" if self.event_wildcard else "이벤트 선택 (필수)")
            self.bg_wildcard = data.get("bg_wildcard")
            self.bg_btn.setText(f"배경: {self.bg_wildcard}" if self.bg_wildcard else "배경 선택 (선택)")

            self.prefix_edit.setPlainText(data.get("prefix", ""))
            self.postfix_edit.setPlainText(data.get("postfix", ""))
            self.neg_edit.setPlainText(data.get("negative", ""))
            self.loop_gen_cb.setChecked(data.get("loop", False))
            self.external_prompt_cb.setChecked(data.get("ext_prompt", False))
            self.automation_delay_cb.setChecked(data.get("ext_delay", False))
            self.max_limit_edit.setText(data.get("max_limit", "0"))

            self.generate_matrix()
            
            mappings = data.get("mappings", [])
            for i, m in enumerate(mappings):
                if i >= self.config_table.rowCount(): break
                bg_cb = self.config_table.cellWidget(i, 1)
                if bg_cb: bg_cb.setCurrentIndex(m.get("bg_idx", 0))
                for s_idx, char_idx in enumerate(m.get("char_idxs", [])):
                    char_cb = self.config_table.cellWidget(i, 2 + s_idx)
                    if char_cb: char_cb.setCurrentIndex(char_idx)
            
            self.update_preview_table()
            print(f"✅ 설정 불러오기 완료: {p}")

        except Exception as e:
            QMessageBox.critical(self, "불러오기 실패", f"불러오기에 실패했습니다.\n사유: {str(e)}")

    def start_generation(self):
        if self.preview_table.rowCount() == 0 or self.is_running: return
        self.is_running = True; self.send_btn.setEnabled(False)
        self.generated_count = 0 
        self._prepare_tasks_list(is_initial=True)
        self._process_next()

    def _prepare_tasks_list(self, is_initial=False):
        self.pending_tasks = []
        wm = self.app_context.wildcard_manager; event_lines = wm.wildcard_dict_tree.get(self.event_wildcard, [])
        bg_lines = wm.wildcard_dict_tree.get(self.bg_wildcard, []) if self.bg_wildcard else [""]
        pe_mod = self._get_module("PromptEngineeringModule"); main_win = self.app_context.main_window
        
        prefix = (pe_mod.pre_textedit.toPlainText() if pe_mod else "") if self.external_prompt_cb.isChecked() else self.prefix_edit.toPlainText()
        postfix = (pe_mod.post_textedit.toPlainText() if pe_mod else "") if self.external_prompt_cb.isChecked() else self.postfix_edit.toPlainText()
        neg = (main_win.negative_prompt_textedit.toPlainText() if hasattr(main_win, 'negative_prompt_textedit') else "") if self.external_prompt_cb.isChecked() else self.neg_edit.toPlainText()
        
        char_count = 1
        if self.slots and self.slots[0].state_files:
             char_count = len(wm.wildcard_dict_tree.get(self.slots[0].state_files[0], []))
             
        for c_idx in range(char_count):
            for e_idx, ev_line in enumerate(event_lines):
                bg_combo = self.config_table.cellWidget(e_idx, 1); bg_text = bg_lines[bg_combo.currentIndex()] if bg_combo and bg_lines else ""
                full_input = ", ".join(filter(None, [prefix, bg_text, ev_line, postfix]))
                char_list = []
                for s_idx, slot in enumerate(self.slots):
                    st_combo = self.config_table.cellWidget(e_idx, 2 + s_idx)
                    char_line = ""
                    if st_combo and slot.state_files:
                        lines = wm.wildcard_dict_tree.get(slot.state_files[st_combo.currentIndex()], [])
                        if c_idx < len(lines): char_line = lines[c_idx]
                    char_list.append(char_line)
                self.pending_tasks.append({"input": full_input, "negative_prompt": neg, "characters": char_list, "uc": [""] * len(char_list)})
        
        if is_initial:
            try:
                start_id = int(self.start_id_edit.text())
                if 1 < start_id <= len(self.pending_tasks):
                    self.pending_tasks = self.pending_tasks[start_id-1:]
                    print(f"🚀 {start_id}번 ID부터 생성을 시작합니다.")
            except ValueError: pass

    def _process_next(self):
        if not self.is_running or self.is_processing: return
        
        # [수정] 시작 전 제한 체크 추가
        try:
            max_limit = int(self.max_limit_edit.text())
            if max_limit > 0 and self.generated_count >= max_limit:
                print(f"⏹️ 최대 생성 제한({max_limit})에 도달하여 중단합니다.")
                self.stop_generation(); return
        except: pass

        if not self.pending_tasks:
            if self.loop_gen_cb.isChecked():
                print("♻️ 반복 순회 활성화: 리스트를 다시 생성하여 시작합니다.")
                self._prepare_tasks_list(is_initial=False)
            else:
                self.stop_generation(); return

        delay = 0.5
        if self.automation_delay_cb.isChecked():
            auto_mod = self._get_module("AutomationModule")
            if auto_mod:
                try: delay = float(auto_mod.delay_input.text())
                except: pass
        QTimer.singleShot(int(delay * 1000), self._execute)

    def _execute(self):
        if not self.pending_tasks or not self.is_running or self.is_processing: return
        self.is_processing = True; task = self.pending_tasks.pop(0)
        try:
            main_window = self.app_context.main_window
            if hasattr(main_window, 'prompt_textedit'): main_window.prompt_textedit.setPlainText(task['input'])
            if hasattr(main_window, 'negative_prompt_textedit'): main_window.negative_prompt_textedit.setPlainText(task['negative_prompt'])
            char_mod = self._get_module("CharacterModule")
            if char_mod:
                char_mod.modifiable_clone = {'characters': task['characters'], 'uc': task['uc']}
                char_mod.activate_checkbox.setChecked(True)
                if hasattr(char_mod, 'hooker_update_prompt'): char_mod.hooker_update_prompt()
            main_window.generation_controller.execute_generation_pipeline(overrides=task)
        except Exception as e: print(f"생성 오류: {e}"); self.stop_generation()

    def _on_gen_finished(self, data=None):
        # [수정] is_processing 가드를 사용하여 이중 카운트 방지
        if self.is_running and self.is_processing:
            self.is_processing = False
            self.generated_count += 1 
            
            try:
                max_limit = int(self.max_limit_edit.text())
                if max_limit > 0 and self.generated_count >= max_limit:
                    print(f"⏹️ 최대 생성 제한({max_limit})에 도달했습니다.")
                    self.stop_generation(); return
            except ValueError: pass
                
            QTimer.singleShot(500, self._process_next)

    def stop_generation(self):
        self.is_running = False; self.is_processing = False; self.pending_tasks = []
        self.send_btn.setEnabled(True); print("✅ Event Generator: 모든 작업 종료")

    def add_character_slot(self):
        slot = CharacterSlotWidget(len(self.slots)+1, self.app_context.wildcard_manager)
        slot.removed.connect(self.remove_character_slot); slot.state_changed.connect(self.generate_matrix)
        self.slots.append(slot); self.slot_container.addWidget(slot); self.generate_matrix()

    def remove_character_slot(self, slot_obj):
        if slot_obj in self.slots:
            self.slots.remove(slot_obj); slot_obj.deleteLater()
            for i, s in enumerate(self.slots): s.label.setText(f"👤 캐릭터 {i+1}")
            self.generate_matrix()

    def select_event_wildcard(self):
        p, _ = QFileDialog.getOpenFileName(self, "이벤트 선택", "wildcards", "*.txt")
        if p: self.event_wildcard = Path(p).with_suffix('').name; self.event_btn.setText(f"이벤트: {self.event_wildcard}"); self.generate_matrix()

    def reset_event(self): self.event_wildcard = None; self.event_btn.setText("이벤트 선택 (필수)"); self.generate_matrix()
    
    def select_bg_wildcard(self):
        p, _ = QFileDialog.getOpenFileName(self, "배경 선택", "wildcards", "*.txt")
        if p: self.bg_wildcard = Path(p).with_suffix('').name; self.bg_btn.setText(f"배경: {self.bg_wildcard}"); self.generate_matrix()

    def reset_bg(self): self.bg_wildcard = None; self.bg_btn.setText("배경 선택 (선택)"); self.generate_matrix()

    def generate_matrix(self):
        if not self.event_wildcard: self.config_table.setRowCount(0); self.preview_table.setRowCount(0); return
        wm = self.app_context.wildcard_manager; event_lines = wm.wildcard_dict_tree.get(self.event_wildcard, [])
        bg_lines = wm.wildcard_dict_tree.get(self.bg_wildcard, []) if self.bg_wildcard else ["기본 배경"]
        self.config_table.setRowCount(len(event_lines)); self.config_table.setColumnCount(2 + len(self.slots))
        self.config_table.setHorizontalHeaderLabels(["이벤트 리스트", "배경 선택"] + [f"캐릭터 {i+1} 상태" for i in range(len(self.slots))])
        for i, ev_text in enumerate(event_lines):
            self.config_table.setCellWidget(i, 0, self._create_drag_cell(ev_text))
            bg_cb = QComboBox(); bg_cb.addItems([f"BG {idx}: {l}" for idx, l in enumerate(bg_lines)])
            bg_cb.setStyleSheet("color: white; selection-background-color: #555;"); bg_cb.currentIndexChanged.connect(self.update_preview_table); self.config_table.setCellWidget(i, 1, bg_cb)
            for s_idx, slot in enumerate(self.slots):
                st_cb = QComboBox()
                if slot.state_files:
                    for f_idx, name in enumerate(slot.state_files):
                        st_cb.addItem(f"[{f_idx}] {name.split('/')[-1]}")
                        st_cb.setItemData(f_idx, QColor(get_state_color(f_idx)), Qt.ItemDataRole.ForegroundRole)
                else: st_cb.addItem("파일 없음")
                st_cb.currentIndexChanged.connect(lambda _, cb=st_cb: cb.setStyleSheet(f"color: {get_state_color(cb.currentIndex())}; background-color: #333;"))
                st_cb.setStyleSheet(f"color: {get_state_color(st_cb.currentIndex())}; background-color: #333;"); st_cb.currentIndexChanged.connect(self.update_preview_table); self.config_table.setCellWidget(i, 2 + s_idx, st_cb)
        self.update_preview_table()

    def update_preview_table(self):
        wm = self.app_context.wildcard_manager; event_lines = wm.wildcard_dict_tree.get(self.event_wildcard, []) if self.event_wildcard else []
        if not event_lines: return
        char_count = len(wm.wildcard_dict_tree.get(self.slots[0].state_files[0], [])) if (self.slots and self.slots[0].state_files) else 1
        has_bg = self.bg_wildcard is not None
        preview_headers = ["ID", "이벤트"]
        if has_bg: preview_headers.append("배경")
        preview_headers.extend([f"캐릭터 {i+1}" for i in range(len(self.slots))])
        self.preview_table.setColumnCount(len(preview_headers)); self.preview_table.setHorizontalHeaderLabels(preview_headers); self.preview_table.setRowCount(0)
        
        try: limit = int(self.preview_limit_edit.text())
        except ValueError: limit = 100
            
        bg_lines = wm.wildcard_dict_tree.get(self.bg_wildcard, []) if self.bg_wildcard else [""]
        row_idx = 0
        for c_idx in range(char_count):
            for e_idx, ev_line in enumerate(event_lines):
                if row_idx >= limit: break
                
                self.preview_table.insertRow(row_idx); col_ptr = 0
                self.preview_table.setItem(row_idx, col_ptr, QTableWidgetItem(str(row_idx + 1))); col_ptr += 1
                self.preview_table.setCellWidget(row_idx, col_ptr, self._create_drag_cell(ev_line)); col_ptr += 1
                if has_bg:
                    bg_combo = self.config_table.cellWidget(e_idx, 1); bg_text = bg_lines[bg_combo.currentIndex()] if bg_combo and bg_lines else ""
                    self.preview_table.setCellWidget(row_idx, col_ptr, self._create_drag_cell(bg_text)); col_ptr += 1
                for s_idx, slot in enumerate(self.slots):
                    st_combo = self.config_table.cellWidget(e_idx, 2 + s_idx); char_text = "N/A"; text_color = "#FFFFFF"
                    if st_combo and slot.state_files:
                        idx = st_combo.currentIndex(); text_color = get_state_color(idx); lines = wm.wildcard_dict_tree.get(slot.state_files[idx], [])
                        if c_idx < len(lines): char_text = lines[c_idx]
                    self.preview_table.setCellWidget(row_idx, col_ptr, self._create_drag_cell(char_text, text_color)); col_ptr += 1
                row_idx += 1
            if row_idx >= limit: break
        self.preview_table.setColumnWidth(0, 45)

    def _get_module(self, name):
        try: return self.app_context.middle_section_controller.get_module_instance(name)
        except: return None
