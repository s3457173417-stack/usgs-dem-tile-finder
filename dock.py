# -*- coding: utf-8 -*-

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDockWidget, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QCheckBox, QComboBox, QTableWidget, QHeaderView,
    QTextBrowser, QAbstractItemView, QGroupBox, QProgressBar, QSizePolicy,
    QLineEdit, QScrollArea, QFrame, QMenu
)

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from .core_logic import (
    CLIP_MODE_MASK,
    CONTOUR_PRESETS,
    ELEV_UNIT_METERS,
    MODE_AUTO,
)
from .i18n import LANGUAGES, UI_TEXTS


class FinderDock(QDockWidget):
    def __init__(self, parent=None):
        super().__init__("USGS DEM Tile Finder", parent)
        self.setObjectName("USGSDEMTileFinderDock")
        self.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )

        self.lang = "en"
        self.setMinimumWidth(420)
        self.setMinimumHeight(380)

        root = QWidget(self)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        self.setWidget(root)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        root_layout.addWidget(self.scroll)

        self.content = QWidget()
        self.content.setMinimumWidth(390)
        self.scroll.setWidget(self.content)

        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(6)

        # Header Row 1: Title + Support + Language (never clips at 420px)
        top_row1 = QHBoxLayout()
        top_row1.setSpacing(5)
        self.title_label = QLabel("<b>USGS 3DEP DEM Finder</b>")
        self.support_btn = QPushButton("☕ Support")
        self.support_btn.setMaximumWidth(96)
        self.support_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://ko-fi.com/susnzhe"))
        )

        self.lang_combo = QComboBox()
        self.lang_combo.setFixedWidth(108)
        for label, code in LANGUAGES:
            self.lang_combo.addItem(label, code)
        self.lang_btn = self.lang_combo

        top_row1.addWidget(self.title_label)
        top_row1.addStretch(1)
        top_row1.addWidget(self.support_btn)
        top_row1.addWidget(self.lang_combo)
        layout.addLayout(top_row1)

        # Header Row 2: Workspace & Reference Layer Menu buttons
        top_row2 = QHBoxLayout()
        top_row2.setSpacing(5)
        self.basemap_btn = QPushButton("Layers")
        self.basemap_menu = QMenu(self)
        self.act_basemap_esri = QAction(self)
        self.act_basemap_usgs_relief = QAction(self)
        self.act_basemap_usgs_topo = QAction(self)
        self.act_overlay_fema = QAction(self)
        self.basemap_menu.addAction(self.act_basemap_esri)
        self.basemap_menu.addAction(self.act_basemap_usgs_relief)
        self.basemap_menu.addAction(self.act_basemap_usgs_topo)
        self.basemap_menu.addSeparator()
        self.basemap_menu.addAction(self.act_overlay_fema)
        self.basemap_btn.setMenu(self.basemap_menu)

        self.best_size_btn = QPushButton("Best Size")
        self.float_btn = QPushButton("Float")
        for b in (self.basemap_btn, self.best_size_btn, self.float_btn):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        top_row2.addWidget(self.basemap_btn, 2)
        top_row2.addWidget(self.best_size_btn, 1)
        top_row2.addWidget(self.float_btn, 1)
        layout.addLayout(top_row2)

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        layout.addWidget(self.intro)

        # 1. Detection
        self.section1 = QGroupBox()
        s1 = QVBoxLayout(self.section1)
        s1.setContentsMargins(6, 6, 6, 6)
        s1.setSpacing(5)

        source_row = QHBoxLayout()
        self.source_label = QLabel()
        self.source_combo = QComboBox()
        self.source_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._populate_source_combo("en")
        source_row.addWidget(self.source_label)
        source_row.addWidget(self.source_combo, 1)
        s1.addLayout(source_row)

        # Quick Locate by Address or Lat/Lon
        locate_row = QHBoxLayout()
        locate_row.setSpacing(4)
        self.locate_label = QLabel()
        self.locate_edit = QLineEdit()
        self.locate_btn = QPushButton()
        locate_row.addWidget(self.locate_label)
        locate_row.addWidget(self.locate_edit, 1)
        locate_row.addWidget(self.locate_btn)
        s1.addLayout(locate_row)

        detect_row = QHBoxLayout()
        detect_row.setSpacing(5)
        self.pick_btn = QPushButton()
        self.extent_btn = QPushButton()
        self.layer_btn = QPushButton()
        for b in (self.pick_btn, self.extent_btn, self.layer_btn):
            b.setMinimumHeight(29)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        detect_row.addWidget(self.pick_btn, 1)
        detect_row.addWidget(self.extent_btn, 1)
        detect_row.addWidget(self.layer_btn, 1)
        s1.addLayout(detect_row)

        neigh_row = QHBoxLayout()
        self.radius_label = QLabel()
        self.radius_spin = QSpinBox()
        self.radius_spin.setRange(0, 3)
        self.radius_spin.setValue(1)
        self.query_check = QCheckBox()
        self.query_check.setChecked(True)

        neigh_row.addWidget(self.radius_label)
        neigh_row.addWidget(self.radius_spin)
        neigh_row.addWidget(self.query_check)
        neigh_row.addStretch(1)
        s1.addLayout(neigh_row)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        s1.addWidget(self.status_label)

        layout.addWidget(self.section1)

        # 2. DEM Tiles / map state
        self.section2 = QGroupBox()
        s2 = QVBoxLayout(self.section2)
        s2.setContentsMargins(6, 6, 6, 6)
        s2.setSpacing(5)

        result_controls = QHBoxLayout()
        result_controls.setSpacing(4)
        self.result_height_label = QLabel()
        self.result_height_spin = QSpinBox()
        self.result_height_spin.setRange(160, 700)
        self.result_height_spin.setSingleStep(40)
        self.result_height_spin.setValue(240)
        self.result_height_spin.setSuffix(" px")

        self.max_results_btn = QPushButton()
        self.zoom_btn = QPushButton()

        result_controls.addWidget(self.result_height_label)
        result_controls.addWidget(self.result_height_spin)
        result_controls.addWidget(self.max_results_btn)
        result_controls.addWidget(self.zoom_btn)
        result_controls.addStretch(1)
        s2.addLayout(result_controls)

        # Batch selection bar
        select_row = QHBoxLayout()
        select_row.setSpacing(4)
        self.sel_req_btn = QPushButton()
        self.sel_miss_btn = QPushButton()
        self.sel_all_btn = QPushButton()
        self.sel_none_btn = QPushButton()
        for b in (self.sel_req_btn, self.sel_miss_btn, self.sel_all_btn, self.sel_none_btn):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            select_row.addWidget(b)
        s2.addLayout(select_row)

        self.table = QTableWidget(0, 7)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setMinimumHeight(160)
        self.table.setMaximumHeight(700)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.resizeSection(0, 44)
        header.resizeSection(1, 82)
        header.resizeSection(2, 70)
        header.resizeSection(3, 76)
        header.resizeSection(4, 56)
        header.resizeSection(5, 190)
        header.resizeSection(6, 95)
        header.setStretchLastSection(True)
        s2.addWidget(self.table)

        result_btns = QHBoxLayout()
        result_btns.setSpacing(4)
        self.query_btn = QPushButton()
        self.open_btn = QPushButton()
        self.download_btn = QPushButton()
        self.clear_btn = QPushButton()
        for b in (self.query_btn, self.open_btn, self.download_btn, self.clear_btn):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            result_btns.addWidget(b)
        s2.addLayout(result_btns)

        layout.addWidget(self.section2)

        # 3. Local DEM / download / derived terrain products
        self.section3 = QGroupBox()
        s3 = QVBoxLayout(self.section3)
        s3.setContentsMargins(6, 6, 6, 6)
        s3.setSpacing(5)

        cache_row = QHBoxLayout()
        self.cache_path_label = QLabel()
        self.cache_path_edit = QLineEdit()
        self.cache_path_edit.setReadOnly(True)
        self.change_cache_btn = QPushButton()
        cache_row.addWidget(self.cache_path_label)
        cache_row.addWidget(self.cache_path_edit, 1)
        cache_row.addWidget(self.change_cache_btn)
        s3.addLayout(cache_row)

        local_actions1 = QHBoxLayout()
        self.refresh_local_btn = QPushButton()
        self.import_required_btn = QPushButton()
        local_actions1.addWidget(self.refresh_local_btn)
        local_actions1.addWidget(self.import_required_btn)
        s3.addLayout(local_actions1)

        local_actions2 = QHBoxLayout()
        self.import_checked_btn = QPushButton()
        self.clean_partial_btn = QPushButton()
        local_actions2.addWidget(self.import_checked_btn)
        local_actions2.addWidget(self.clean_partial_btn)
        s3.addLayout(local_actions2)

        # Stacked cleanly so long text never clips at 420px dock width
        self.build_vrt_check = QCheckBox()
        self.build_vrt_check.setChecked(True)
        s3.addWidget(self.build_vrt_check)

        self.hillshade_check = QCheckBox()
        self.hillshade_check.setChecked(False)
        s3.addWidget(self.hillshade_check)

        clip_row = QHBoxLayout()
        clip_row.setSpacing(4)
        self.clip_check = QCheckBox()
        self.clip_check.setChecked(False)
        self.clip_mode_combo = QComboBox()
        self.clip_mode_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._populate_clip_mode_combo("en")
        self.clip_mode_combo.setEnabled(False)
        self.clip_buf_label = QLabel()
        self.clip_buf_spin = QSpinBox()
        self.clip_buf_spin.setRange(0, 5000)
        self.clip_buf_spin.setSingleStep(50)
        self.clip_buf_spin.setValue(100)
        self.clip_buf_spin.setSuffix(" m")
        self.clip_buf_spin.setEnabled(False)
        self.clip_check.toggled.connect(self.clip_mode_combo.setEnabled)
        self.clip_check.toggled.connect(self.clip_buf_spin.setEnabled)
        clip_row.addWidget(self.clip_check)
        clip_row.addWidget(self.clip_mode_combo)
        clip_row.addStretch(1)
        clip_row.addWidget(self.clip_buf_label)
        clip_row.addWidget(self.clip_buf_spin)
        s3.addLayout(clip_row)

        output_opts_row = QHBoxLayout()
        output_opts_row.setSpacing(4)
        self.reproject_check = QCheckBox()
        self.reproject_check.setChecked(False)
        self.elev_unit_label = QLabel()
        self.elev_unit_combo = QComboBox()
        self.elev_unit_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._populate_elev_unit_combo("en")
        output_opts_row.addWidget(self.reproject_check)
        output_opts_row.addStretch(1)
        output_opts_row.addWidget(self.elev_unit_label)
        output_opts_row.addWidget(self.elev_unit_combo)
        s3.addLayout(output_opts_row)

        terrain_row = QHBoxLayout()
        terrain_row.setSpacing(5)
        self.contour_check = QCheckBox()
        self.contour_check.setChecked(False)
        self.contour_combo = QComboBox()
        for label, val, unit in CONTOUR_PRESETS:
            self.contour_combo.addItem(label, (val, unit))
        self.contour_combo.setCurrentIndex(1)  # Default 2 ft
        self.contour_combo.setEnabled(False)
        self.contour_check.toggled.connect(self.contour_combo.setEnabled)
        self.slope_check = QCheckBox()
        self.slope_check.setChecked(False)
        terrain_row.addWidget(self.contour_check)
        terrain_row.addWidget(self.contour_combo)
        terrain_row.addSpacing(8)
        terrain_row.addWidget(self.slope_check)
        terrain_row.addStretch(1)
        s3.addLayout(terrain_row)

        self.manual_import_hint = QLabel()
        self.manual_import_hint.setWordWrap(True)
        self.manual_import_hint.setStyleSheet("color: #8a5a00; font-weight: 600;")
        s3.addWidget(self.manual_import_hint)

        self.local_hint = QLabel()
        self.local_hint.setWordWrap(True)
        self.local_hint.setStyleSheet("color: #666;")
        s3.addWidget(self.local_hint)

        self.progress_label = QLabel()
        self.progress_label.setWordWrap(True)
        self.progress_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        s3.addWidget(self.progress_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        s3.addWidget(self.progress_bar)

        self.add_after_download = QCheckBox()
        self.add_after_download.setChecked(False)
        s3.addWidget(self.add_after_download)

        cancel_row = QHBoxLayout()
        self.cancel_download_btn = QPushButton()
        self.cancel_download_btn.setEnabled(False)
        cancel_row.addStretch(1)
        cancel_row.addWidget(self.cancel_download_btn)
        s3.addLayout(cancel_row)

        layout.addWidget(self.section3)

        # 4. Detail & Historical Version Picker
        self.section4 = QGroupBox()
        s4 = QVBoxLayout(self.section4)
        s4.setContentsMargins(6, 6, 6, 6)
        s4.setSpacing(5)

        ver_row = QHBoxLayout()
        ver_row.setSpacing(4)
        self.ver_label = QLabel()
        self.version_combo = QComboBox()
        self.version_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.version_combo.setEnabled(False)
        ver_row.addWidget(self.ver_label)
        ver_row.addWidget(self.version_combo, 1)
        s4.addLayout(ver_row)

        self.details = QTextBrowser()
        self.details.setOpenExternalLinks(True)
        self.details.setMinimumHeight(120)
        self.details.setMaximumHeight(240)
        s4.addWidget(self.details)

        layout.addWidget(self.section4)
        layout.addStretch(1)

        # Signals
        self.result_height_spin.valueChanged.connect(self.set_results_height)
        self.max_results_btn.clicked.connect(self.toggle_max_results)
        self.best_size_btn.clicked.connect(self.apply_best_size)
        self.float_btn.clicked.connect(self.toggle_floating_window)

        self.set_language("en")
        self.apply_best_size()

    def _t(self, key):
        pack = UI_TEXTS.get(self.lang, UI_TEXTS["en"])
        return pack.get(key, UI_TEXTS["en"].get(key, key))

    def _populate_source_combo(self, lang="en"):
        current = self.source_combo.currentData() if self.source_combo.count() else MODE_AUTO
        self.source_combo.blockSignals(True)
        self.source_combo.clear()
        items = UI_TEXTS.get(lang, UI_TEXTS["en"])["modes"]
        for label, code in items:
            self.source_combo.addItem(label, code)
        idx = self.source_combo.findData(current)
        self.source_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.source_combo.blockSignals(False)

    def _populate_clip_mode_combo(self, lang="en"):
        current = self.clip_mode_combo.currentData() if self.clip_mode_combo.count() else CLIP_MODE_MASK
        self.clip_mode_combo.blockSignals(True)
        self.clip_mode_combo.clear()
        for label, code in UI_TEXTS.get(lang, UI_TEXTS["en"])["clip_modes"]:
            self.clip_mode_combo.addItem(label, code)
        idx = self.clip_mode_combo.findData(current)
        self.clip_mode_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.clip_mode_combo.blockSignals(False)

    def _populate_elev_unit_combo(self, lang="en"):
        current = self.elev_unit_combo.currentData() if self.elev_unit_combo.count() else ELEV_UNIT_METERS
        self.elev_unit_combo.blockSignals(True)
        self.elev_unit_combo.clear()
        for label, code in UI_TEXTS.get(lang, UI_TEXTS["en"])["elev_units"]:
            self.elev_unit_combo.addItem(label, code)
        idx = self.elev_unit_combo.findData(current)
        self.elev_unit_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.elev_unit_combo.blockSignals(False)

    def current_source_mode(self):
        return self.source_combo.currentData() or MODE_AUTO

    def current_clip_mode(self):
        return self.clip_mode_combo.currentData() or CLIP_MODE_MASK

    def current_elev_unit(self):
        return self.elev_unit_combo.currentData() or ELEV_UNIT_METERS

    def current_contour_spec(self):
        data = self.contour_combo.currentData()
        if isinstance(data, tuple) and len(data) == 2:
            return float(data[0]), str(data[1])
        return 2.0, "ft"

    def set_results_height(self, value):
        value = max(160, min(700, int(value)))
        self.table.setMinimumHeight(value)
        self.table.setMaximumHeight(value)

    def toggle_max_results(self):
        current = self.table.height()
        if current < 650:
            self.result_height_spin.setValue(650)
            self.max_results_btn.setText(self._t("restore_list"))
        else:
            self.result_height_spin.setValue(240)
            self.max_results_btn.setText(self._t("max_list"))

    def apply_best_size(self):
        self.resize(500, 820)
        self.result_height_spin.blockSignals(True)
        self.result_height_spin.setValue(240)
        self.result_height_spin.blockSignals(False)
        self.set_results_height(240)
        self.best_size_btn.setText(self._t("best_size"))

    def toggle_floating_window(self):
        target = not self.isFloating()
        self.setFloating(target)
        if target:
            self.resize(900, 850)
            self.float_btn.setText(self._t("dock_win"))
        else:
            self.resize(500, 820)
            self.float_btn.setText(self._t("float_win"))

    def set_language(self, lang):
        if lang not in UI_TEXTS:
            lang = "en"
        self.lang = lang

        idx = self.lang_combo.findData(lang)
        if idx >= 0 and self.lang_combo.currentIndex() != idx:
            self.lang_combo.blockSignals(True)
            self.lang_combo.setCurrentIndex(idx)
            self.lang_combo.blockSignals(False)

        self.basemap_btn.setText(self._t("basemap_btn"))
        self.basemap_btn.setToolTip(self._t("basemap_tip"))
        self.act_basemap_esri.setText(self._t("layer_esri_sat"))
        self.act_basemap_usgs_relief.setText(self._t("layer_usgs_relief"))
        self.act_basemap_usgs_topo.setText(self._t("layer_usgs_topo"))
        self.act_overlay_fema.setText(self._t("layer_fema_nfhl"))
        self.best_size_btn.setText(self._t("best_size"))
        self.best_size_btn.setToolTip(self._t("best_size_tip"))
        self.float_btn.setText(self._t("dock_win") if self.isFloating() else self._t("float_win"))
        self.float_btn.setToolTip(self._t("float_tip"))
        self.support_btn.setText(self._t("support_btn"))
        self.support_btn.setToolTip(self._t("support_tip"))
        self._populate_source_combo(lang)

        self.intro.setText(self._t("intro"))
        self.section1.setTitle(self._t("sec1"))
        self.source_label.setText(self._t("source_label"))
        self.locate_label.setText(self._t("locate_label"))
        self.locate_edit.setPlaceholderText(self._t("locate_placeholder"))
        self.locate_btn.setText(self._t("locate_btn"))
        self.pick_btn.setText(self._t("pick_btn"))
        self.extent_btn.setText(self._t("extent_btn"))
        self.layer_btn.setText(self._t("layer_btn"))
        self.layer_btn.setToolTip(self._t("layer_tip"))
        self.radius_label.setText(self._t("radius_label"))
        self.radius_spin.setToolTip(self._t("radius_tip"))
        self.query_check.setText(self._t("query_check"))

        wait_texts = {v["status_wait"] for v in UI_TEXTS.values()} | {""}
        if self.status_label.text() in wait_texts:
            self.status_label.setText(self._t("status_wait"))

        self.section2.setTitle(self._t("sec2"))
        self.result_height_label.setText(self._t("height_label"))
        self.result_height_spin.setToolTip(self._t("height_tip"))
        self.max_results_btn.setText(
            self._t("restore_list") if self.table.height() >= 650 else self._t("max_list")
        )
        self.zoom_btn.setText(self._t("zoom_btn"))
        self.sel_req_btn.setText(self._t("sel_req_btn"))
        self.sel_miss_btn.setText(self._t("sel_miss_btn"))
        self.sel_all_btn.setText(self._t("sel_all_btn"))
        self.sel_none_btn.setText(self._t("sel_none_btn"))
        self.table.setHorizontalHeaderLabels(self._t("headers"))
        self.table.setToolTip(self._t("table_tip"))
        self.query_btn.setText(self._t("query_btn"))
        self.open_btn.setText(self._t("open_btn"))
        self.download_btn.setText(self._t("download_btn"))
        self.clear_btn.setText(self._t("clear_btn"))

        self.section3.setTitle(self._t("sec3"))
        self.cache_path_label.setText(self._t("cache_label"))
        self.change_cache_btn.setText(self._t("change_cache"))
        self.refresh_local_btn.setText(self._t("refresh_local"))
        self.import_required_btn.setText(self._t("import_req"))
        self.import_checked_btn.setText(self._t("import_chk"))
        self.clean_partial_btn.setText(self._t("clean_part"))
        self.build_vrt_check.setText(self._t("build_vrt"))
        self.hillshade_check.setText(self._t("hillshade"))
        self.clip_check.setText(self._t("clip_check"))
        self.clip_check.setToolTip(self._t("clip_tip"))
        self._populate_clip_mode_combo(lang)
        self.clip_mode_combo.setToolTip(self._t("clip_tip"))
        self.clip_buf_label.setText(self._t("clip_buf_label"))
        self.reproject_check.setText(self._t("reproject_check"))
        self.reproject_check.setToolTip(self._t("reproject_tip"))
        self.elev_unit_label.setText(self._t("elev_unit_label"))
        self._populate_elev_unit_combo(lang)
        self.elev_unit_combo.setToolTip(self._t("elev_unit_tip"))
        self.contour_check.setText(self._t("contour_check"))
        self.contour_check.setToolTip(self._t("contour_tip"))
        self.slope_check.setText(self._t("slope_check"))
        self.slope_check.setToolTip(self._t("slope_tip"))
        self.manual_import_hint.setText(self._t("manual_hint"))
        self.local_hint.setText(self._t("local_hint"))

        idle_texts = {v["progress_idle"] for v in UI_TEXTS.values()} | {""}
        if self.progress_label.text() in idle_texts:
            self.progress_label.setText(self._t("progress_idle"))

        self.add_after_download.setText(self._t("add_after"))
        self.cancel_download_btn.setText(self._t("cancel_dl"))
        self.section4.setTitle(self._t("sec4"))
        self.ver_label.setText(self._t("ver_label"))
        self.version_combo.setToolTip(self._t("ver_tip"))

    def set_status(self, text):
        self.status_label.setText(text)
