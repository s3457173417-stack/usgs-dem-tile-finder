# -*- coding: utf-8 -*-

import json
import math
import os
import re
import tempfile
from pathlib import Path

from qgis.PyQt.QtCore import Qt, QTimer, QUrl, QUrlQuery, QSettings
from qgis.PyQt.QtGui import QColor, QDesktopServices, QIcon, QPainter
from qgis.PyQt.QtNetwork import QNetworkRequest, QNetworkReply
from qgis.PyQt.QtWidgets import (
    QAction,
    QApplication,
    QFileDialog,
    QMessageBox,
    QTableWidgetItem,
)

try:
    from qgis.PyQt.QtCore import QMetaType
except ImportError:
    QMetaType = None

try:
    from qgis.PyQt.QtCore import QVariant
except ImportError:
    QVariant = None

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsField,
    QgsFileDownloader,
    QgsFillSymbol,
    QgsGeometry,
    QgsHillshadeRenderer,
    QgsLineSymbol,
    QgsMessageLog,
    QgsNetworkAccessManager,
    QgsPalLayerSettings,
    QgsPointXY,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsUnitTypes,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)
from qgis.gui import QgsMapToolEmitPoint

from .core_logic import (
    CLIP_MODE_BBOX,
    CLIP_MODE_MASK,
    ELEV_UNIT_FEET,
    ELEV_UNIT_METERS,
    FEET_PER_METER,
    METERS_PER_DEGREE_LAT,
    METERS_PER_FOOT,
    MODE_AUTO,
    MODE_USGS_10M,
    MODE_USGS_1M,
    MODE_USGS_30M,
    TILE_SIZE,
    build_vrt_filename,
    choose_recommendations,
    contour_interval_in_dem_units,
    deg_tile_index,
    hillshade_z_factor,
    mode_short_tag,
    normalize_product,
    parse_latlon_input,
    parse_tile_from_title,
    parse_tile_identifier,
    slope_scale,
    tile_bounds,
    tile_index,
    tile_name,
)
from .dock import FinderDock


PLUGIN_VERSION = "0.6.1"
API_URL = "https://tnmaccess.nationalmap.gov/api/v1/products"
ARCGIS_GEOCODER_URL = (
    "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates"
)
DATASET_1M = "Digital Elevation Model (DEM) 1 meter"
DATASET_10M = "National Elevation Dataset (NED) 1/3 arc-second Current"
DATASET_30M = "National Elevation Dataset (NED) 1 arc-second Current"
LAYER_NAME = "USGS 3DEP DEM Tiles"

MAX_CONCURRENT_DOWNLOADS = 3
MAX_DOWNLOAD_RETRIES = 2


def _make_qgs_field(name, is_int=False):
    """Create a QgsField compatible with both QGIS 3.28-3.36 (PyQt5) and QGIS 3.38+/4.x (PyQt6)."""
    if QMetaType is not None:
        mtype = QMetaType.Type.Int if is_int else QMetaType.Type.QString
        try:
            return QgsField(name, mtype)
        except TypeError as exc:
            QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)
    if QVariant is not None:
        vtype = getattr(QVariant, "Int" if is_int else "String", None)
        if vtype is not None:
            return QgsField(name, vtype)
    return QgsField(name)


def _crs_unit_name(crs):
    if not crs or not crs.isValid():
        return ""
    unit = crs.mapUnits()
    if unit == Qgis.DistanceUnit.Feet:
        return "feet"
    if unit == Qgis.DistanceUnit.Meters:
        return "meters"
    return str(QgsUnitTypes.encodeUnit(unit) or "").lower()


def _multiply_blend_mode():
    enum_cls = getattr(QPainter, "CompositionMode", None)
    if enum_cls is not None and hasattr(enum_cls, "CompositionMode_Multiply"):
        return enum_cls.CompositionMode_Multiply
    return getattr(QPainter, "CompositionMode_Multiply", None)


class USGSDEMTileFinderPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.action = None
        self.dock = None
        self.map_tool = None
        self.previous_map_tool = None

        self.active_mode = MODE_USGS_1M
        self._auto_fallback_stage = 0
        self._last_input_kind = None
        self._last_wgs84_lonlat = None
        self._last_geom = None
        self._last_geom_crs = None
        self._last_clip_layer_id = None

        self.utm_crs = None
        self.utm_zone = None
        self.anchor_tile = None
        self.required_tiles = set()
        self.display_tiles = set()
        self.products_by_tile = {}
        self.recommendations = {}
        self.winning_project = ""
        self.tile_layer_id = None

        self.downloaders = []
        self._download_queue = []
        self._download_cancel_requested = False
        self._batch_downloaded_tiles = set()
        self.download_targets = {}
        self.download_progress = {}
        self.download_completed_paths = set()
        self.download_folder = ""
        self.download_total_files = 0
        self._zoom_to_result = True

        self.settings = QSettings()
        self.lang = self.settings.value("USGSDEMTileFinder/ui_lang", "en", type=str)
        if self.lang not in ("en", "zh", "es", "fr"):
            self.lang = "en"
        default_cache = str(Path.home() / "Documents" / "USGS_DEM")
        self.cache_dir = self.settings.value(
            "USGSDEMTileFinder/cache_dir",
            default_cache,
            type=str,
        )
        self.local_product_paths = {}
        self.local_files_by_tile = {}
        self._valid_raster_cache = {}
        self.last_source_layer_id = None

    # ---------------- QGIS plugin lifecycle ----------------

    def initGui(self):
        icon_path = os.path.join(os.path.dirname(__file__), "icon.svg")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon(":/images/themes/default/mActionAddRasterLayer.svg")
        self.action = QAction(
            icon,
            "USGS 3DEP DEM Tile Finder",
            self.iface.mainWindow(),
        )
        self.action.triggered.connect(self.show_dock)
        self.iface.addPluginToRasterMenu("&USGS DEM Tile Finder", self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        self.cancel_all_downloads()
        self._deactivate_map_tool()
        if self.action:
            self.iface.removePluginRasterMenu("&USGS DEM Tile Finder", self.action)
            self.iface.removeToolBarIcon(self.action)
        if self.dock:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        self._remove_tile_layer()

    def _deactivate_map_tool(self):
        try:
            if self.map_tool and self.canvas.mapTool() == self.map_tool:
                if self.previous_map_tool and self.previous_map_tool != self.map_tool:
                    self.canvas.setMapTool(self.previous_map_tool)
                else:
                    self.canvas.unsetMapTool(self.map_tool)
        except Exception as exc:
            QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

    def show_dock(self):
        if self.dock is None:
            self.dock = FinderDock(self.iface.mainWindow())
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)

            self.dock.locate_btn.clicked.connect(self.locate_by_address_or_coord)
            self.dock.locate_edit.returnPressed.connect(self.locate_by_address_or_coord)
            self.dock.pick_btn.clicked.connect(self.activate_pick_point)
            self.dock.extent_btn.clicked.connect(self.use_canvas_extent)
            self.dock.layer_btn.clicked.connect(self.use_active_layer_extent)
            self.dock.act_basemap_esri.triggered.connect(self.add_us_basemap)
            self.dock.act_basemap_usgs_relief.triggered.connect(self.add_usgs_shaded_relief)
            self.dock.act_basemap_usgs_topo.triggered.connect(self.add_usgs_topo)
            self.dock.act_overlay_fema.triggered.connect(self.add_fema_flood_zones)
            self.dock.source_combo.currentIndexChanged.connect(self._on_source_mode_changed)
            self.dock.query_btn.clicked.connect(self.query_usgs)
            self.dock.zoom_btn.clicked.connect(self.zoom_to_tiles)
            self.dock.open_btn.clicked.connect(self.open_selected_product)
            self.dock.download_btn.clicked.connect(self.download_checked)
            self.dock.clear_btn.clicked.connect(self.clear_results)
            self.dock.sel_req_btn.clicked.connect(self.select_required_tiles)
            self.dock.sel_miss_btn.clicked.connect(self.select_missing_tiles)
            self.dock.sel_all_btn.clicked.connect(self.select_all_tiles)
            self.dock.sel_none_btn.clicked.connect(self.uncheck_all_tiles)
            self.dock.table.itemSelectionChanged.connect(self.update_details)
            self.dock.table.cellDoubleClicked.connect(self._on_table_double_clicked)
            self.dock.version_combo.currentIndexChanged.connect(self._on_version_override_changed)
            self.dock.lang_combo.currentIndexChanged.connect(self._on_language_changed)
            self.dock.cancel_download_btn.clicked.connect(self.cancel_all_downloads)
            self.dock.change_cache_btn.clicked.connect(self.choose_cache_directory)
            self.dock.clean_partial_btn.clicked.connect(lambda: self.clean_incomplete_files(silent=False))
            self.dock.refresh_local_btn.clicked.connect(self.refresh_local_status)
            self.dock.import_required_btn.clicked.connect(self.import_required_local_dems)
            self.dock.import_checked_btn.clicked.connect(self.import_checked_local_dems)
            self.dock.set_language(self.lang)
            self._ensure_cache_dir()
            self.dock.cache_path_edit.setText(self.cache_dir)
            # Only clean stale .part files on startup; never auto-delete user .tif files silently.
            self.clean_incomplete_files(silent=True)

            self.dock.setFloating(False)
            self.dock.apply_best_size()

        self.dock.show()
        self.dock.raise_()

    # ---------------- Language ----------------

    def _t(self, zh, en, es="", fr=""):
        """4-language selector: Spanish/French fall back to English (never Chinese)."""
        if self.lang == "zh":
            return zh
        if self.lang == "es":
            return es or en
        if self.lang == "fr":
            return fr or en
        return en

    def _on_language_changed(self, _idx=0):
        if not self.dock:
            return
        lang = self.dock.lang_combo.currentData() or "en"
        self.lang = lang
        self.settings.setValue("USGSDEMTileFinder/ui_lang", self.lang)
        self.dock.set_language(self.lang)
        if self.display_tiles:
            self._update_tile_layer_attributes()
            state = self._tr("queried") if self.recommendations else self._tr("not_queried")
            self._populate_table(query_state=state)
            self._refresh_summary_status()
            self.update_details()

    def toggle_language(self):
        order = ["en", "zh", "es", "fr"]
        nxt = order[(order.index(self.lang) + 1) % len(order)] if self.lang in order else "en"
        self.lang = nxt
        self.settings.setValue("USGSDEMTileFinder/ui_lang", self.lang)
        if self.dock:
            self.dock.set_language(self.lang)
        if self.display_tiles:
            self._update_tile_layer_attributes()
            state = self._tr("queried") if self.recommendations else self._tr("not_queried")
            self._populate_table(query_state=state)
            self._refresh_summary_status()
            self.update_details()

    def _tr(self, key):
        packs = {
            "en": {
                "center": "Center",
                "north": "North",
                "south": "South",
                "east": "East",
                "west": "West",
                "northeast": "Northeast",
                "northwest": "Northwest",
                "southeast": "Southeast",
                "southwest": "Southwest",
                "required": "Required",
                "neighbor": "Neighbor",
                "available": "Downloadable",
                "products_no_url": "Version found, no URL",
                "not_queried": "Not queried",
                "queried": "Queried",
                "api_failed": "API failed",
                "versions": "Available versions",
                "recommended": "★ Selected",
                "full_name": "Full name",
                "published": "Published",
                "updated": "Updated",
                "size_label": "File size",
                "direct_download": "Direct download",
                "metadata": "Metadata / Info",
                "no_product": "No matching USGS DEM product was found for this tile, or the API has not been queried yet.",
                "utm_zone": "UTM Zone",
                "tile_detail": "Selected tile details",
            },
            "zh": {
                "center": "中心",
                "north": "北",
                "south": "南",
                "east": "东",
                "west": "西",
                "northeast": "东北",
                "northwest": "西北",
                "southeast": "东南",
                "southwest": "西南",
                "required": "必须下载",
                "neighbor": "周边参考",
                "available": "可下载",
                "products_no_url": "有版本但无下载URL",
                "not_queried": "未查询",
                "queried": "已查询",
                "api_failed": "API查询失败",
                "versions": "可用版本",
                "recommended": "★ 当前选用",
                "full_name": "完整名称",
                "published": "发布",
                "updated": "更新",
                "size_label": "文件大小",
                "direct_download": "直接下载",
                "metadata": "元数据/信息",
                "no_product": "当前瓦片没有匹配到 USGS DEM 产品，或尚未执行 API 查询。",
                "utm_zone": "UTM Zone",
                "tile_detail": "选中瓦片详情",
            },
            "es": {
                "center": "Centro",
                "north": "Norte",
                "south": "Sur",
                "east": "Este",
                "west": "Oeste",
                "northeast": "Noreste",
                "northwest": "Noroeste",
                "southeast": "Sureste",
                "southwest": "Suroeste",
                "required": "Requerido",
                "neighbor": "Vecino",
                "available": "Descargable",
                "products_no_url": "Sin URL",
                "not_queried": "No consultado",
                "queried": "Consultado",
                "api_failed": "Fallo API",
                "versions": "Versiones disponibles",
                "recommended": "★ Seleccionado",
                "full_name": "Nombre completo",
                "published": "Publicado",
                "updated": "Actualizado",
                "size_label": "Tamaño",
                "direct_download": "Descarga directa",
                "metadata": "Metadatos / Info",
                "no_product": "No se encontró ningún producto USGS DEM para esta celda o aún no se ha consultado la API.",
                "utm_zone": "Zona UTM",
                "tile_detail": "Detalles de celda",
            },
            "fr": {
                "center": "Centre",
                "north": "Nord",
                "south": "Sud",
                "east": "Est",
                "west": "Ouest",
                "northeast": "Nord-Est",
                "northwest": "Nord-Ouest",
                "southeast": "Sud-Est",
                "southwest": "Sud-Ouest",
                "required": "Requis",
                "neighbor": "Voisin",
                "available": "Téléchargeable",
                "products_no_url": "Sans URL",
                "not_queried": "Non interrogé",
                "queried": "Interrogé",
                "api_failed": "Échec API",
                "versions": "Versions disponibles",
                "recommended": "★ Sélectionné",
                "full_name": "Nom complet",
                "published": "Publié",
                "updated": "Mis à jour",
                "size_label": "Taille",
                "direct_download": "Téléchargement direct",
                "metadata": "Métadonnées / Info",
                "no_product": "Aucun produit USGS DEM trouvé pour cette dalle, ou l'API n'a pas encore été interrogée.",
                "utm_zone": "Zone UTM",
                "tile_detail": "Détails de la dalle",
            },
        }
        pack = packs.get(self.lang, packs["en"])
        return pack.get(key, packs["en"].get(key, key))

    def _mode_label(self, mode=None):
        m = mode or self.active_mode
        return {
            MODE_USGS_1M: "USGS 1m DEM (10km UTM)",
            MODE_USGS_10M: "USGS 10m DEM (1/3 arc-sec, 1°×1°)",
            MODE_USGS_30M: "USGS 30m DEM (1 arc-sec, 1°×1°)",
        }.get(m, m)

    def _grid_crs_label(self):
        if self.active_mode == MODE_USGS_1M:
            return f"UTM Zone {self.utm_zone}"
        return "WGS84 1°×1°"

    def _dataset_for_mode(self, mode=None):
        m = mode or self.active_mode
        if m == MODE_USGS_10M:
            return DATASET_10M
        if m == MODE_USGS_30M:
            return DATASET_30M
        return DATASET_1M

    def _layer_title_for_mode(self):
        return {
            MODE_USGS_1M: "USGS 1m DEM Tiles",
            MODE_USGS_10M: "USGS 10m DEM Tiles (1°×1°)",
            MODE_USGS_30M: "USGS 30m DEM Tiles (1°×1°)",
        }.get(self.active_mode, LAYER_NAME)

    def _relation_localized(self, ix, iy):
        ax, ay = self.anchor_tile
        dx = int(ix) - int(ax)
        dy = int(iy) - int(ay)
        if dx == 0 and dy == 0:
            name = self._tr("center")
        elif dx > 0 and dy > 0:
            name = self._tr("northeast")
        elif dx < 0 and dy > 0:
            name = self._tr("northwest")
        elif dx > 0 and dy < 0:
            name = self._tr("southeast")
        elif dx < 0 and dy < 0:
            name = self._tr("southwest")
        elif dx > 0:
            name = self._tr("east")
        elif dx < 0:
            name = self._tr("west")
        elif dy > 0:
            name = self._tr("north")
        else:
            name = self._tr("south")
        if abs(dx) > 1 or abs(dy) > 1:
            name += f" ({dx:+d},{dy:+d})"
        return name

    def _refresh_summary_status(self):
        if not self.dock or not self.display_tiles:
            return
        mode_desc = self._mode_label()
        crs_desc = self._grid_crs_label()
        if self.recommendations:
            available = sum(1 for t in self.display_tiles if self.products_by_tile.get(t))
            req_available = sum(1 for t in self.required_tiles if self.products_by_tile.get(t))
            project_label = self._winning_project_label()
            text = self._t(
                f"【{mode_desc}】{crs_desc}：所需 {len(self.required_tiles)} 块，当前显示 {len(self.display_tiles)} 块。"
                f"USGS 匹配 {available}/{len(self.display_tiles)} 块；所需有数据 {req_available}/{len(self.required_tiles)}。",
                f"[{mode_desc}] {crs_desc}: {len(self.required_tiles)} required tile(s), {len(self.display_tiles)} shown. "
                f"USGS matched {available}/{len(self.display_tiles)}; required with data: {req_available}/{len(self.required_tiles)}.",
                f"[{mode_desc}] {crs_desc}: {len(self.required_tiles)} requerida(s), {len(self.display_tiles)} mostradas. "
                f"USGS: {available}/{len(self.display_tiles)}; requeridas con datos: {req_available}/{len(self.required_tiles)}.",
                f"[{mode_desc}] {crs_desc} : {len(self.required_tiles)} requise(s), {len(self.display_tiles)} affichées. "
                f"USGS : {available}/{len(self.display_tiles)} ; requises avec données : {req_available}/{len(self.required_tiles)}.",
            )
            if project_label:
                text += self._t(
                    f" 推荐项目组合：{project_label}。",
                    f" Recommended collection: {project_label}.",
                    f" Colección recomendada: {project_label}.",
                    f" Collection recommandée : {project_label}.",
                )
        else:
            req = ", ".join(tile_name(t[0], t[1], self.active_mode) for t in sorted(self.required_tiles))
            text = self._t(
                f"【{mode_desc}】{crs_desc}：所需 {len(self.required_tiles)} 块，当前显示 {len(self.display_tiles)} 块。所需：{req}",
                f"[{mode_desc}] {crs_desc}: {len(self.required_tiles)} required tile(s), {len(self.display_tiles)} shown. Required: {req}",
                f"[{mode_desc}] {crs_desc}: {len(self.required_tiles)} requerida(s), {len(self.display_tiles)} mostradas. Requeridas: {req}",
                f"[{mode_desc}] {crs_desc} : {len(self.required_tiles)} requise(s), {len(self.display_tiles)} affichées. Requises : {req}",
            )
        self.dock.set_status(text)

    # ---------------- Source mode & input selection ----------------

    def _resolve_mode(self, forced_mode=None):
        if forced_mode:
            return forced_mode
        selected = self.dock.current_source_mode() if self.dock else MODE_AUTO
        if selected != MODE_AUTO:
            return selected
        return MODE_USGS_1M

    def _on_source_mode_changed(self, _idx=0):
        if not self.display_tiles or not self._last_input_kind:
            return
        self._auto_fallback_stage = 0
        if self._last_input_kind == "point" and self._last_wgs84_lonlat:
            lon, lat = self._last_wgs84_lonlat
            self._build_tiles_from_wgs84_point(lon, lat)
        elif self._last_input_kind == "geom" and self._last_geom and self._last_geom_crs:
            self._build_tiles_from_geometry(self._last_geom, self._last_geom_crs)

    def locate_by_address_or_coord(self):
        """Locate DEM tiles from either a 'lat, lon' coordinate pair or a US address/city/ZIP."""
        if not self.dock:
            return
        query = self.dock.locate_edit.text().strip()
        if not query:
            self._warn(self._t(
                "请输入美国地址、城市/邮编或经纬度（例如 33.4484, -112.0740）。",
                "Enter a US address, city/ZIP, or coordinates (e.g. 33.4484, -112.0740).",
                "Ingrese una dirección de EE. UU., ciudad/CP o coordenadas (ej. 33.4484, -112.0740).",
                "Saisissez une adresse US, ville/CP ou coordonnées (ex. 33.4484, -112.0740).",
            ))
            return

        parsed = parse_latlon_input(query)
        matched_label = query
        if parsed is not None:
            lon, lat = parsed
        else:
            lon, lat, matched_label = self._geocode_us_query(query)
            if lon is None or lat is None:
                return

        self._zoom_to_result = True
        self._last_input_kind = "point"
        self._last_wgs84_lonlat = (lon, lat)
        self._auto_fallback_stage = 0
        self.dock.set_status(self._t(
            f"已定位：{matched_label} ({lat:.5f}, {lon:.5f})",
            f"Located: {matched_label} ({lat:.5f}, {lon:.5f})",
            f"Ubicado: {matched_label} ({lat:.5f}, {lon:.5f})",
            f"Localisé : {matched_label} ({lat:.5f}, {lon:.5f})",
        ))
        self._build_tiles_from_wgs84_point(lon, lat)

    def _geocode_us_query(self, query):
        url = QUrl(ARCGIS_GEOCODER_URL)
        q = QUrlQuery()
        q.addQueryItem("SingleLine", query)
        q.addQueryItem("countryCode", "USA")
        q.addQueryItem("maxLocations", "1")
        q.addQueryItem("f", "json")
        url.setQuery(q)

        request = QNetworkRequest(url)
        request.setRawHeader(b"User-Agent", f"QGIS-USGS-DEM-Tile-Finder/{PLUGIN_VERSION}".encode("utf-8"))
        self.dock.set_status(self._t(
            f"正在地理编码：{query}…",
            f"Geocoding: {query}…",
            f"Geocodificando: {query}…",
            f"Géocodage : {query}…",
        ))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            reply = QgsNetworkAccessManager.blockingGet(request, "", True)
        finally:
            QApplication.restoreOverrideCursor()

        if reply.error() != QNetworkReply.NetworkError.NoError:
            self._warn(self._t(
                f"地址定位失败：{reply.errorString()}",
                f"Address geocoding failed: {reply.errorString()}",
            ))
            return None, None, ""
        try:
            data = json.loads(bytes(reply.content()).decode("utf-8", errors="replace"))
        except Exception as exc:
            self._warn(self._t(f"地理编码响应解析失败：{exc}", f"Failed to parse geocode response: {exc}"))
            return None, None, ""

        cands = data.get("candidates") or []
        if not cands:
            self._warn(self._t(
                f"未找到匹配的美国位置：{query}",
                f"No matching US location found for: {query}",
                f"No se encontró ninguna ubicación en EE. UU. para: {query}",
                f"Aucun lieu américain trouvé pour : {query}",
            ))
            return None, None, ""
        top = cands[0]
        loc = top.get("location") or {}
        if loc.get("x") is None or loc.get("y") is None:
            return None, None, ""
        return float(loc["x"]), float(loc["y"]), top.get("address") or query

    def activate_pick_point(self):
        self._zoom_to_result = False
        if self.map_tool is None:
            self.map_tool = QgsMapToolEmitPoint(self.canvas)
            self.map_tool.canvasClicked.connect(self._point_clicked)
        current_tool = self.canvas.mapTool()
        if current_tool != self.map_tool:
            self.previous_map_tool = current_tool
        self.canvas.setMapTool(self.map_tool)
        msg = self._t(
            "请在地图上左键单击一个位置（右键取消）。该位置所在 Tile 将作为中心。",
            "Left-click a location on the map (right-click to cancel). Its DEM tile will be the center.",
            "Haga clic izquierdo en el mapa (clic derecho para cancelar).",
            "Cliquez gauche sur la carte (clic droit pour annuler).",
        )
        self.dock.set_status(msg)
        self.iface.messageBar().pushMessage(
            "USGS DEM Tile Finder",
            msg,
            level=Qgis.MessageLevel.Info,
            duration=4,
        )

    def _point_clicked(self, point, button):
        if button == Qt.MouseButton.RightButton:
            self._deactivate_map_tool()
            if self.dock:
                self.dock.set_status(self._t(
                    "已取消地图点击拾取。",
                    "Map point picking canceled.",
                    "Selección de punto cancelada.",
                    "Sélection de point annulée.",
                ))
            return
        if button != Qt.MouseButton.LeftButton:
            return
        try:
            canvas_crs = self.canvas.mapSettings().destinationCrs()
            if not canvas_crs.isValid():
                raise ValueError(self._t(
                    "当前工程坐标系无效，请先加载底图或设置有效坐标系。",
                    "Current project CRS is invalid. Load a basemap or set a valid CRS first.",
                ))
            wgs84_point = self._transform_point(
                point,
                canvas_crs,
                QgsCoordinateReferenceSystem("EPSG:4326"),
            )
            lon, lat = wgs84_point.x(), wgs84_point.y()
            self._last_input_kind = "point"
            self._last_wgs84_lonlat = (lon, lat)
            self._auto_fallback_stage = 0
            self._build_tiles_from_wgs84_point(lon, lat)
        except Exception as exc:
            self._error(str(exc))
        finally:
            self._deactivate_map_tool()

    def _build_tiles_from_wgs84_point(self, lon, lat, forced_mode=None):
        self.active_mode = self._resolve_mode(forced_mode=forced_mode)
        r = self.dock.radius_spin.value() if self.dock else 1

        if self.active_mode == MODE_USGS_1M:
            self._setup_utm_from_lonlat(lon, lat)
            utm_point = self._transform_point(
                QgsPointXY(lon, lat),
                QgsCoordinateReferenceSystem("EPSG:4326"),
                self.utm_crs,
            )
            ix, iy = tile_index(utm_point.x(), utm_point.y())
            self.anchor_tile = (ix, iy)
            self.required_tiles = {(ix, iy)}
            self.display_tiles = {
                (x, y)
                for x in range(ix - r, ix + r + 1)
                for y in range(iy - r, iy + r + 1)
            }
        else:
            if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
                raise ValueError(self._t(
                    "无法从当前坐标确定有效经纬度。",
                    "Cannot determine valid geographic coordinates.",
                ))
            self.utm_zone = self._utm_zone_for_lon(lon)
            self.utm_crs = QgsCoordinateReferenceSystem("EPSG:4326")
            ix, iy = deg_tile_index(lon, lat)
            self.anchor_tile = (ix, iy)
            self.required_tiles = {(ix, iy)}
            self.display_tiles = {
                (x, y)
                for x in range(max(-180, ix - r), min(179, ix + r) + 1)
                for y in range(max(-90, iy - r), min(89, iy + r) + 1)
            }

        self._after_tiles_built()

    def _add_reference_raster_layer(
        self,
        layer_name,
        uri,
        provider="wms",
        bottom=True,
        opacity=1.0,
        already_msg="",
        added_msg="",
        failed_msg="",
        fallback_uri=None,
        fallback_provider=None,
    ):
        for lyr in QgsProject.instance().mapLayers().values():
            if lyr.name() == layer_name:
                if self.dock and already_msg:
                    self.dock.set_status(already_msg)
                return False

        layer = QgsRasterLayer(uri, layer_name, provider)
        if not layer.isValid() and fallback_uri and fallback_provider:
            layer = QgsRasterLayer(fallback_uri, layer_name, fallback_provider)

        if layer.isValid():
            if opacity < 1.0:
                layer.setOpacity(opacity)
            QgsProject.instance().addMapLayer(layer, False)
            root = QgsProject.instance().layerTreeRoot()
            if bottom:
                root.insertLayer(-1, layer)
            else:
                root.insertLayer(0, layer)
            self.canvas.refresh()
            if self.dock and added_msg:
                self.dock.set_status(added_msg)
            return True

        QgsMessageLog.logMessage(
            f"Failed to load reference layer {layer_name}: {layer.error().message()}",
            "USGS DEM Tile Finder",
            Qgis.MessageLevel.Warning,
        )
        if self.dock and failed_msg:
            self.dock.set_status(failed_msg)
        return False

    def add_us_basemap(self):
        return self._add_reference_raster_layer(
            layer_name="Esri World Imagery (Satellite)",
            uri=(
                "type=xyz&url=https://server.arcgisonline.com/ArcGIS/rest/services/"
                "World_Imagery/MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D&zmax=19&zmin=0"
            ),
            provider="wms",
            bottom=True,
            already_msg=self._t(
                "卫星底图已在当前工程中。",
                "Satellite basemap is already in the project.",
                "El mapa base satelital ya está en el proyecto.",
                "Le fond satellite est déjà dans le projet.",
            ),
            added_msg=self._t(
                "已在底层加载 Esri World Imagery 高清卫星底图。",
                "Added Esri World Imagery satellite basemap.",
                "Mapa base satelital Esri World Imagery añadido.",
                "Fond satellite Esri World Imagery ajouté.",
            ),
            failed_msg=self._t(
                "加载 Esri 卫星底图失败，请检查网络连接。",
                "Failed to load Esri satellite basemap; check network connection.",
                "Error al cargar el mapa base satelital Esri.",
                "Échec du chargement du fond satellite Esri.",
            ),
        )

    def add_usgs_shaded_relief(self):
        return self._add_reference_raster_layer(
            layer_name="USGS 3DEP Shaded Relief",
            uri=(
                "type=xyz&url=https://basemap.nationalmap.gov/arcgis/rest/services/"
                "USGSShadedReliefOnly/MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D&zmax=16&zmin=0"
            ),
            provider="wms",
            bottom=True,
            already_msg=self._t(
                "USGS 3DEP 山体阴影底图已在当前工程中。",
                "USGS 3DEP Shaded Relief basemap is already in the project.",
                "El mapa base USGS 3DEP Shaded Relief ya está en el proyecto.",
                "Le fond USGS 3DEP Shaded Relief est déjà dans le projet.",
            ),
            added_msg=self._t(
                "已在底层加载 USGS 3DEP 山体阴影参考底图。",
                "Added USGS 3DEP Shaded Relief basemap.",
                "Mapa base USGS 3DEP Shaded Relief añadido.",
                "Fond USGS 3DEP Shaded Relief ajouté.",
            ),
            failed_msg=self._t(
                "加载 USGS 山体阴影底图失败，请检查网络。",
                "Failed to load USGS 3DEP Shaded Relief basemap.",
                "Error al cargar el relieve sombreado USGS 3DEP.",
                "Échec du chargement du relief ombré USGS 3DEP.",
            ),
        )

    def add_usgs_topo(self):
        return self._add_reference_raster_layer(
            layer_name="USGS National Map Topo",
            uri=(
                "type=xyz&url=https://basemap.nationalmap.gov/arcgis/rest/services/"
                "USGSTopo/MapServer/tile/%7Bz%7D/%7By%7D/%7Bx%7D&zmax=16&zmin=0"
            ),
            provider="wms",
            bottom=True,
            already_msg=self._t(
                "USGS 国家地形图底图已在当前工程中。",
                "USGS National Map Topo is already in the project.",
                "El mapa USGS National Map Topo ya está en el proyecto.",
                "La carte USGS National Map Topo est déjà dans le projet.",
            ),
            added_msg=self._t(
                "已在底层加载 USGS 国家地形图 (USGSTopo) 底图。",
                "Added USGS National Map Topo basemap.",
                "Mapa base USGS National Map Topo añadido.",
                "Fond USGS National Map Topo ajouté.",
            ),
            failed_msg=self._t(
                "加载 USGS 国家地形图失败，请检查网络。",
                "Failed to load USGS National Map Topo basemap.",
                "Error al cargar el mapa USGS National Map Topo.",
                "Échec du chargement de la carte USGS National Map Topo.",
            ),
        )

    def add_fema_flood_zones(self):
        return self._add_reference_raster_layer(
            layer_name="FEMA NFHL Flood Hazard Zones + BFE",
            uri="url=https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer",
            provider="arcgismapserver",
            bottom=False,
            opacity=0.72,
            fallback_uri=(
                "contextualWMSLegend=0&crs=EPSG:3857&dpiMode=7&featureCount=10&format=image/png"
                "&layers=12&layers=13&layers=23&styles=default&styles=default&styles=default"
                "&url=https://hazards.fema.gov/arcgis/services/public/NFHLWMS/MapServer/WMSServer"
            ),
            fallback_provider="wms",
            already_msg=self._t(
                "FEMA NFHL 洪泛区图层已在当前工程中。",
                "FEMA NFHL Flood Hazard Zones overlay is already in the project.",
                "La capa FEMA NFHL de zonas de inundación ya está en el proyecto.",
                "La couche FEMA NFHL des zones inondables est déjà dans le projet.",
            ),
            added_msg=self._t(
                "已叠加 FEMA NFHL 官方洪泛区 + 基准洪水位 (BFE) 图层。",
                "Added FEMA NFHL Flood Hazard Zones + BFE overlay (official federal service).",
                "Capa FEMA NFHL Zonas de Inundación + BFE añadida.",
                "Couche FEMA NFHL Zones Inondables + BFE ajoutée.",
            ),
            failed_msg=self._t(
                "加载 FEMA NFHL 洪泛区图层失败，请检查网络连接或稍后重试。",
                "Failed to load FEMA NFHL Flood Hazard Zones; check network or try again later.",
                "Error al cargar las zonas de inundación FEMA NFHL.",
                "Échec du chargement des zones inondables FEMA NFHL.",
            ),
        )

    def _find_target_vector_layer(self):
        tile_layer = QgsProject.instance().mapLayer(self.tile_layer_id) if self.tile_layer_id else None

        def _usable(lyr):
            if lyr is None or lyr == tile_layer or not isinstance(lyr, QgsVectorLayer):
                return False
            if not lyr.isValid():
                return False
            if lyr.geometryType() == QgsWkbTypes.GeometryType.NullGeometry:
                return False
            return True

        active = self.iface.activeLayer()
        if _usable(active):
            return active
        if self._last_clip_layer_id:
            saved = QgsProject.instance().mapLayer(self._last_clip_layer_id)
            if _usable(saved):
                return saved
        for lyr in reversed(list(QgsProject.instance().mapLayers().values())):
            if _usable(lyr):
                return lyr
        return None

    def use_active_layer_extent(self):
        self._zoom_to_result = True
        target = self._find_target_vector_layer()
        if target is None:
            self._warn(self._t(
                "请先加载或选择一个带有空间几何的 Parcel 地块/矢量图层。",
                "Please load or select a spatial Parcel / vector layer first.",
                "Cargue o seleccione primero una capa vectorial o de parcela.",
                "Veuillez d'abord charger ou sélectionner une couche vectorielle ou de parcelle.",
            ))
            return

        self._last_clip_layer_id = target.id()
        rect = target.boundingBoxOfSelected() if target.selectedFeatureCount() > 0 else target.extent()
        if rect.isNull():
            self._warn(self._t(
                "所选图层没有有效空间范围。",
                "The selected layer has no valid spatial extent.",
            ))
            return

        src_crs = target.crs()
        if not src_crs.isValid():
            self._warn(self._t(
                "所选图层缺少有效的坐标系 (CRS)。",
                "The selected layer has no valid CRS.",
            ))
            return

        # Handle single-point layers or single selected point features (width==0 and height==0).
        if rect.isEmpty():
            center = rect.center()
            wgs_pt = self._transform_point(center, src_crs, QgsCoordinateReferenceSystem("EPSG:4326"))
            self._last_input_kind = "point"
            self._last_wgs84_lonlat = (wgs_pt.x(), wgs_pt.y())
            self._auto_fallback_stage = 0
            self._build_tiles_from_wgs84_point(wgs_pt.x(), wgs_pt.y())
            return

        geom = QgsGeometry.fromRect(rect)
        self._last_input_kind = "geom"
        self._last_geom = QgsGeometry(geom)
        self._last_geom_crs = src_crs
        self._auto_fallback_stage = 0
        self._build_tiles_from_geometry(geom, src_crs)

    def use_canvas_extent(self):
        self._zoom_to_result = False
        rect = self.canvas.extent()
        if rect.isNull() or rect.isEmpty() or (
            abs(rect.xMinimum()) < 1e-9
            and abs(rect.xMaximum()) < 1e-9
            and abs(rect.yMinimum()) < 1e-9
            and abs(rect.yMaximum()) < 1e-9
        ):
            self._warn(self._t(
                "当前地图画布为空，请先加载底图/图层，或使用上方“地址/经纬度”快捷定位。",
                "Map canvas extent is empty. Load a basemap/layer first, or use the Address/Lat,Lon locator above.",
            ))
            return
        src_crs = self.canvas.mapSettings().destinationCrs()
        if not src_crs.isValid():
            self._warn(self._t(
                "当前工程坐标系无效。",
                "Current project CRS is invalid.",
            ))
            return
        geom = QgsGeometry.fromRect(rect)
        self._last_input_kind = "geom"
        self._last_geom = QgsGeometry(geom)
        self._last_geom_crs = src_crs
        self._auto_fallback_stage = 0
        self._build_tiles_from_geometry(geom, src_crs)

    def _build_tiles_from_geometry(self, geom, src_crs, forced_mode=None):
        try:
            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            geom_wgs = QgsGeometry(geom)
            if src_crs != wgs84:
                geom_wgs.transform(QgsCoordinateTransform(src_crs, wgs84, QgsProject.instance()))
            c = geom_wgs.centroid().asPoint()
            self.active_mode = self._resolve_mode(forced_mode=forced_mode)

            if self.active_mode == MODE_USGS_1M:
                self._setup_utm_from_lonlat(c.x(), c.y())

                bb_wgs = geom_wgs.boundingBox()
                zones = {
                    self._utm_zone_for_lon(bb_wgs.xMinimum()),
                    self._utm_zone_for_lon(bb_wgs.xMaximum()),
                    self._utm_zone_for_lon(c.x()),
                }
                if len(zones) > 1:
                    self.iface.messageBar().pushMessage(
                        "USGS DEM Tile Finder",
                        self._t(
                            "提示：区域跨越多个 UTM Zone。当前 1m 模式按中心所在分带计算；大范围分析可切换为 10m / 30m (1°×1°) 模式。",
                            "Note: Area spans multiple UTM zones. 1m mode uses the center zone; switch to 10m/30m (1°×1°) for wide areas.",
                        ),
                        level=Qgis.MessageLevel.Warning,
                        duration=10,
                    )

                geom_utm = QgsGeometry(geom)
                geom_utm.transform(QgsCoordinateTransform(src_crs, self.utm_crs, QgsProject.instance()))
                bb = geom_utm.boundingBox()
                eps = 1e-7
                minx = int(math.floor(bb.xMinimum() / TILE_SIZE))
                maxx = int(math.floor((bb.xMaximum() - eps) / TILE_SIZE))
                miny = int(math.floor(bb.yMinimum() / TILE_SIZE)) + 1
                maxy = int(math.floor((bb.yMaximum() - eps) / TILE_SIZE)) + 1

                candidate_count = max(0, maxx - minx + 1) * max(0, maxy - miny + 1)
                if candidate_count > 400:
                    self._warn(self._t(
                        f"当前范围涉及约 {candidate_count} 个 10 km 候选瓦片，范围过大。请缩小地图范围，或切换为 USGS 10m / 30m (1°×1°) 模式。",
                        f"Area covers ~{candidate_count} 10km tiles (too large for 1m grid). Zoom in or switch to USGS 10m / 30m (1°×1°) mode.",
                    ))
                    return

                required = set()
                for ix in range(minx, maxx + 1):
                    for iy in range(miny, maxy + 1):
                        xmin, ymin, xmax, ymax = tile_bounds(ix, iy, mode=MODE_USGS_1M)
                        tile_geom = QgsGeometry.fromRect(QgsRectangle(xmin, ymin, xmax, ymax))
                        if geom_utm.intersects(tile_geom):
                            required.add((ix, iy))

                if not required:
                    self._warn(self._t("没有计算出相交的 DEM Tile。", "No intersecting DEM tiles were found."))
                    return

                center_utm = geom_utm.centroid().asPoint()
                self.anchor_tile = tile_index(center_utm.x(), center_utm.y())
                self.required_tiles = required

                r = self.dock.radius_spin.value()
                rx = [x for x, _ in required]
                ry = [y for _, y in required]
                self.display_tiles = {
                    (x, y)
                    for x in range(min(rx) - r, max(rx) + r + 1)
                    for y in range(min(ry) - r, max(ry) + r + 1)
                }
                if len(self.display_tiles) > 400:
                    self._warn(self._t(
                        "加上周边范围后超过 400 个瓦片，请减小“周边参考圈数”。",
                        "Over 400 tiles with neighbor rings. Reduce extra neighbor rings or zoom in.",
                    ))
                    return
            else:
                self.utm_zone = self._utm_zone_for_lon(c.x())
                self.utm_crs = wgs84
                bb = geom_wgs.boundingBox()
                eps = 1e-9
                minx = max(-180, min(179, int(math.floor(bb.xMinimum()))))
                maxx = max(-180, min(179, int(math.floor(bb.xMaximum() - eps))))
                miny = max(-90, min(89, int(math.floor(bb.yMinimum()))))
                maxy = max(-90, min(89, int(math.floor(bb.yMaximum() - eps))))

                candidate_count = max(0, maxx - minx + 1) * max(0, maxy - miny + 1)
                if candidate_count > 144:
                    self._warn(self._t(
                        f"当前范围涉及约 {candidate_count} 个 1°×1° 候选瓦片（范围过大），请适当放大地图后再查询。",
                        f"Area covers ~{candidate_count} 1°×1° tiles (too large). Zoom in before querying.",
                    ))
                    return

                required = set()
                for ix in range(minx, maxx + 1):
                    for iy in range(miny, maxy + 1):
                        xmin, ymin, xmax, ymax = tile_bounds(ix, iy, mode=self.active_mode)
                        tile_geom = QgsGeometry.fromRect(QgsRectangle(xmin, ymin, xmax, ymax))
                        if geom_wgs.intersects(tile_geom):
                            required.add((ix, iy))

                if not required:
                    self._warn(self._t("没有计算出相交的 1°×1° DEM Tile。", "No intersecting 1°×1° DEM tiles were found."))
                    return

                self.anchor_tile = deg_tile_index(c.x(), c.y())
                self.required_tiles = required

                r = self.dock.radius_spin.value()
                rx = [x for x, _ in required]
                ry = [y for _, y in required]
                self.display_tiles = {
                    (x, y)
                    for x in range(max(-180, min(rx) - r), min(179, max(rx) + r) + 1)
                    for y in range(max(-90, min(ry) - r), min(89, max(ry) + r) + 1)
                }
                if len(self.display_tiles) > 196:
                    self._warn(self._t(
                        "加上周边范围后超过 196 个 1°×1° 瓦片，请减小周边圈数或放大地图。",
                        "Over 196 1°×1° tiles with neighbor rings. Reduce rings or zoom in.",
                    ))
                    return

            self._after_tiles_built()
        except Exception as exc:
            self._error(str(exc))

    # ---------------- Tile and CRS helpers ----------------

    def _utm_zone_for_lon(self, lon):
        return max(1, min(60, int(math.floor((float(lon) + 180.0) / 6.0)) + 1))

    def _setup_utm_from_lonlat(self, lon, lat):
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError(self._t("无法从当前坐标确定经纬度。", "Invalid geographic coordinates."))
        zone = self._utm_zone_for_lon(lon)
        epsg = 32600 + zone if lat >= 0 else 32700 + zone
        self.utm_zone = zone
        self.utm_crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg}")
        if not self.utm_crs.isValid():
            raise ValueError(f"Failed to construct UTM Zone {zone} CRS (EPSG:{epsg}).")

    def _transform_point(self, point, src, dst):
        if src == dst:
            return QgsPointXY(point)
        tr = QgsCoordinateTransform(src, dst, QgsProject.instance())
        return tr.transform(point)

    def _after_tiles_built(self):
        self.products_by_tile = {t: [] for t in self.display_tiles}
        self.recommendations = {}
        self.winning_project = ""
        self.scan_local_cache(auto_import=False)
        self._create_tile_layer()
        self._update_tile_layer_attributes()
        self._populate_table(query_state=self._tr("not_queried"))
        self._refresh_summary_status()
        if self.dock.query_check.isChecked():
            self.query_usgs()

    # ---------------- USGS API ----------------

    def _fetch_tnm_products(self, bbox, dataset, max_items=500):
        url = QUrl(API_URL)
        q = QUrlQuery()
        q.addQueryItem("datasets", dataset)
        q.addQueryItem(
            "bbox",
            f"{bbox[0]:.8f},{bbox[1]:.8f},{bbox[2]:.8f},{bbox[3]:.8f}",
        )
        q.addQueryItem("prodFormats", "GeoTIFF")
        q.addQueryItem("outputFormat", "JSON")
        q.addQueryItem("max", str(int(max_items)))
        url.setQuery(q)

        request = QNetworkRequest(url)
        request.setRawHeader(b"User-Agent", f"QGIS-USGS-DEM-Tile-Finder/{PLUGIN_VERSION}".encode("utf-8"))
        return QgsNetworkAccessManager.blockingGet(request, "", True)

    def query_usgs(self):
        if not self.display_tiles or not self.utm_crs:
            self._warn(self._t("请先选择区域并生成 DEM Tile。", "Select an area first to build DEM tiles."))
            return

        dataset = self._dataset_for_mode()
        try:
            bbox = self._display_bbox_wgs84()
            self.dock.set_status(self._t(
                f"正在查询 {self._mode_label()}…",
                f"Querying {self._mode_label()}…",
                f"Consultando {self._mode_label()}…",
                f"Requête {self._mode_label()}…",
            ))
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                reply = self._fetch_tnm_products(bbox, dataset, max_items=500)
                if reply.error() != QNetworkReply.NetworkError.NoError:
                    # Retry with tighter required-tiles bbox (or smaller page) when USGS API Gateway times out (504).
                    fallback_tiles = self.required_tiles if (self.required_tiles and len(self.required_tiles) < len(self.display_tiles)) else self.display_tiles
                    fallback_bbox = self._display_bbox_wgs84(fallback_tiles)
                    QgsMessageLog.logMessage(
                        f"USGS TNMAccess initial query failed ({reply.errorString()}); retrying with tighter bbox.",
                        "USGS DEM Tile Finder",
                        Qgis.MessageLevel.Info,
                    )
                    reply = self._fetch_tnm_products(fallback_bbox, dataset, max_items=200)
            finally:
                QApplication.restoreOverrideCursor()

            if reply.error() != QNetworkReply.NetworkError.NoError:
                msg = reply.errorString() or "Unknown network error"
                self.scan_local_cache(auto_import=False)
                self._update_tile_layer_attributes()
                self._populate_table(query_state=self._tr("api_failed"))
                self.dock.set_status(self._t(
                    "瓦片网格已生成，但 USGS API 查询失败。可稍后点击“重新查询 USGS”。",
                    "Tile grid built, but the USGS API query failed. Click 'Re-query USGS' to retry.",
                ))
                self._warn(self._t(f"USGS TNMAccess 查询失败：{msg}", f"USGS TNMAccess query failed: {msg}"))
                return

            content = bytes(reply.content()).decode("utf-8", errors="replace")
            data = json.loads(content)
            raw_items = data.get("items") or data.get("results") or data.get("products") or []

            by_tile = {t: [] for t in self.display_tiles}
            for raw in raw_items:
                p = normalize_product(raw, mode=self.active_mode)
                tile = p.get("tile")
                if tile in by_tile:
                    by_tile[tile].append(p)

            self.products_by_tile = by_tile
            self.winning_project, self.recommendations, _coverage = choose_recommendations(
                self.products_by_tile, self.required_tiles
            )

            # In Auto mode, fall back 1m -> 10m -> 30m if required tiles have zero coverage.
            req_matched = sum(1 for t in self.required_tiles if self.products_by_tile.get(t))
            if (
                self.dock
                and self.dock.current_source_mode() == MODE_AUTO
                and req_matched == 0
            ):
                next_mode = None
                fallback_msg = ""
                if self.active_mode == MODE_USGS_1M and self._auto_fallback_stage < 1:
                    self._auto_fallback_stage = 1
                    next_mode = MODE_USGS_10M
                    fallback_msg = self._t(
                        "当前区域暂无 USGS 1m DEM 覆盖，已自动切换为全美无缝覆盖的 USGS 10m (1/3 arc-sec) DEM。",
                        "No USGS 1m DEM covers this area; automatically switched to USGS 10m (1/3 arc-sec) DEM.",
                        "Sin cobertura USGS 1m; cambiado automáticamente a USGS 10m (1/3 arc-sec).",
                        "Aucune couverture USGS 1m ; bascule auto vers USGS 10m (1/3 arc-sec).",
                    )
                elif self.active_mode == MODE_USGS_10M and self._auto_fallback_stage < 2:
                    self._auto_fallback_stage = 2
                    next_mode = MODE_USGS_30M
                    fallback_msg = self._t(
                        "当前区域暂无 USGS 10m DEM 覆盖，已自动切换为 USGS 30m (1 arc-sec) DEM。",
                        "No USGS 10m DEM covers this area; automatically switched to USGS 30m (1 arc-sec) DEM.",
                        "Sin cobertura USGS 10m; cambiado automáticamente a USGS 30m (1 arc-sec).",
                        "Aucune couverture USGS 10m ; bascule auto vers USGS 30m (1 arc-sec).",
                    )

                if next_mode:
                    self.iface.messageBar().pushMessage(
                        "USGS DEM Tile Finder",
                        fallback_msg,
                        level=Qgis.MessageLevel.Info,
                        duration=8,
                    )
                    if self._last_input_kind == "point" and self._last_wgs84_lonlat:
                        self._build_tiles_from_wgs84_point(
                            self._last_wgs84_lonlat[0],
                            self._last_wgs84_lonlat[1],
                            forced_mode=next_mode,
                        )
                        return
                    if self._last_input_kind == "geom" and self._last_geom and self._last_geom_crs:
                        self._build_tiles_from_geometry(
                            self._last_geom,
                            self._last_geom_crs,
                            forced_mode=next_mode,
                        )
                        return

            self.scan_local_cache(auto_import=False)
            self._update_tile_layer_attributes()
            self._populate_table(query_state=self._tr("queried"))
            self._refresh_summary_status()
        except Exception as exc:
            self._populate_table(query_state=self._tr("api_failed"))
            self._error(self._t(f"USGS 查询或解析失败：{exc}", f"USGS query/parse error: {exc}"))

    def _display_bbox_wgs84(self, tiles=None):
        target_tiles = tiles if tiles else self.display_tiles
        xs = [x for x, _ in target_tiles]
        ys = [y for _, y in target_tiles]
        if self.active_mode in (MODE_USGS_10M, MODE_USGS_30M):
            return float(min(xs)), float(min(ys)), float(max(xs) + 1), float(max(ys) + 1)

        xmin = min(xs) * TILE_SIZE
        xmax = (max(xs) + 1) * TILE_SIZE
        ymin = (min(ys) - 1) * TILE_SIZE
        ymax = max(ys) * TILE_SIZE

        tr = QgsCoordinateTransform(
            self.utm_crs,
            QgsCoordinateReferenceSystem("EPSG:4326"),
            QgsProject.instance(),
        )
        corners = [
            tr.transform(xmin, ymin),
            tr.transform(xmin, ymax),
            tr.transform(xmax, ymin),
            tr.transform(xmax, ymax),
        ]
        lons = [p.x() for p in corners]
        lats = [p.y() for p in corners]
        return min(lons), min(lats), max(lons), max(lats)

    # ---------------- Map layer ----------------

    def _create_tile_layer(self):
        self._remove_tile_layer()

        layer = QgsVectorLayer(
            f"Polygon?crs={self.utm_crs.authid()}",
            self._layer_title_for_mode(),
            "memory",
        )
        pr = layer.dataProvider()
        pr.addAttributes([
            _make_qgs_field("tile"),
            _make_qgs_field("relation"),
            _make_qgs_field("kind"),
            _make_qgs_field("display"),
            _make_qgs_field("versions", is_int=True),
            _make_qgs_field("recommended"),
            _make_qgs_field("project"),
            _make_qgs_field("status"),
            _make_qgs_field("label"),
        ])
        layer.updateFields()

        feats = []
        for ix, iy in sorted(self.display_tiles, key=lambda t: (-t[1], t[0])):
            xmin, ymin, xmax, ymax = tile_bounds(ix, iy, mode=self.active_mode)
            f = QgsFeature(layer.fields())
            f.setGeometry(QgsGeometry.fromRect(QgsRectangle(xmin, ymin, xmax, ymax)))
            kind = "required" if (ix, iy) in self.required_tiles else "neighbor"
            display = f"{kind}_missing"
            tn = tile_name(ix, iy, mode=self.active_mode)
            rel_local = self._relation_localized(ix, iy)
            kind_local = self._tr("required") if kind == "required" else self._tr("neighbor")
            f.setAttributes([
                tn, rel_local, kind, display, 0, "", "",
                self._tr("not_queried"),
                f"{tn}\n{rel_local}\n{kind_local}",
            ])
            feats.append(f)

        pr.addFeatures(feats)
        layer.updateExtents()

        required_missing_symbol = QgsFillSymbol.createSimple({
            "color": "255,196,0,65",
            "outline_color": "255,120,0,255",
            "outline_width": "0.8",
        })
        neighbor_missing_symbol = QgsFillSymbol.createSimple({
            "color": "80,150,255,28",
            "outline_color": "65,105,160,210",
            "outline_width": "0.45",
        })
        required_local_symbol = QgsFillSymbol.createSimple({
            "color": "50,190,90,95",
            "outline_color": "20,130,55,255",
            "outline_width": "1.0",
        })
        neighbor_local_symbol = QgsFillSymbol.createSimple({
            "color": "70,200,110,55",
            "outline_color": "30,150,70,230",
            "outline_width": "0.7",
        })

        renderer = QgsCategorizedSymbolRenderer(
            "display",
            [
                QgsRendererCategory(
                    "required_local",
                    required_local_symbol,
                    self._t("必须下载 · 已下载", "Required · Local", "Requerido · Local", "Requis · Local"),
                ),
                QgsRendererCategory(
                    "neighbor_local",
                    neighbor_local_symbol,
                    self._t("周边参考 · 已下载", "Neighbor · Local", "Vecino · Local", "Voisin · Local"),
                ),
                QgsRendererCategory(
                    "required_missing",
                    required_missing_symbol,
                    self._tr("required"),
                ),
                QgsRendererCategory(
                    "neighbor_missing",
                    neighbor_missing_symbol,
                    self._tr("neighbor"),
                ),
            ],
        )
        layer.setRenderer(renderer)

        pal = QgsPalLayerSettings()
        pal.enabled = True
        pal.fieldName = "label"
        pal.placement = Qgis.LabelPlacement.OverPoint
        fmt = QgsTextFormat()
        fmt.setSize(9)
        fmt.setColor(QColor(255, 255, 255))
        buffer = QgsTextBufferSettings()
        buffer.setEnabled(True)
        buffer.setSize(1.1)
        buffer.setColor(QColor(0, 0, 0))
        fmt.setBuffer(buffer)
        pal.setFormat(fmt)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
        layer.setLabelsEnabled(True)

        previous_active = self.iface.activeLayer()
        QgsProject.instance().addMapLayer(layer)
        self.tile_layer_id = layer.id()

        if previous_active and QgsProject.instance().mapLayer(previous_active.id()):
            try:
                self.iface.setActiveLayer(previous_active)
            except Exception as exc:
                QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

        if self._zoom_to_result:
            self.zoom_to_tiles()

        self.canvas.refresh()

    def zoom_to_tiles(self):
        layer = QgsProject.instance().mapLayer(self.tile_layer_id) if self.tile_layer_id else None
        if not layer:
            self._warn(self._t(
                "当前还没有 DEM 网格。请先进行点定位、地址定位或范围查询。",
                "No DEM grid exists yet. Pick a point, locate an address, or query extent first.",
            ))
            return

        try:
            canvas_crs = self.canvas.mapSettings().destinationCrs()
            rect = layer.extent()

            if layer.crs() != canvas_crs:
                ct = QgsCoordinateTransform(
                    layer.crs(),
                    canvas_crs,
                    QgsProject.instance(),
                )
                rect = ct.transformBoundingBox(rect)

            rect.scale(1.08)
            self.canvas.setExtent(rect)
            self.canvas.refresh()
        except Exception as exc:
            self._error(self._t(f"缩放到 DEM 网格失败：{exc}", f"Failed to zoom to DEM grid: {exc}"))

    def _on_table_double_clicked(self, row, _col):
        if not self.dock or row < 0:
            return
        item = self.dock.table.item(row, 1)
        tile = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not tile:
            return
        self.zoom_to_single_tile(tuple(tile))

    def zoom_to_single_tile(self, tile):
        layer = QgsProject.instance().mapLayer(self.tile_layer_id) if self.tile_layer_id else None
        if not layer:
            return
        tn = tile_name(tile[0], tile[1], mode=self.active_mode)
        matched_ids = [f.id() for f in layer.getFeatures() if f["tile"] == tn]
        if matched_ids:
            layer.selectByIds(matched_ids)
        try:
            xmin, ymin, xmax, ymax = tile_bounds(tile[0], tile[1], mode=self.active_mode)
            rect = QgsRectangle(xmin, ymin, xmax, ymax)
            canvas_crs = self.canvas.mapSettings().destinationCrs()
            if layer.crs() != canvas_crs:
                ct = QgsCoordinateTransform(layer.crs(), canvas_crs, QgsProject.instance())
                rect = ct.transformBoundingBox(rect)
            rect.scale(1.25)
            self.canvas.setExtent(rect)
            self.canvas.refresh()
        except Exception as exc:
            QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

    def _update_tile_layer_attributes(self):
        layer = QgsProject.instance().mapLayer(self.tile_layer_id) if self.tile_layer_id else None
        if not layer:
            return
        idx_versions = layer.fields().indexOf("versions")
        idx_rec = layer.fields().indexOf("recommended")
        idx_proj = layer.fields().indexOf("project")
        idx_status = layer.fields().indexOf("status")
        idx_label = layer.fields().indexOf("label")
        idx_rel = layer.fields().indexOf("relation")
        idx_display = layer.fields().indexOf("display")

        renderer = layer.renderer()
        if isinstance(renderer, QgsCategorizedSymbolRenderer):
            label_map = {
                "required_local": self._t("必须下载 · 已下载", "Required · Local", "Requerido · Local", "Requis · Local"),
                "neighbor_local": self._t("周边参考 · 已下载", "Neighbor · Local", "Vecino · Local", "Voisin · Local"),
                "required_missing": self._tr("required"),
                "neighbor_missing": self._tr("neighbor"),
            }
            for i, cat in enumerate(renderer.categories()):
                new_label = label_map.get(cat.value())
                if new_label is not None:
                    renderer.updateCategoryLabel(i, new_label)
            if self.iface.layerTreeView():
                self.iface.layerTreeView().refreshLayerSymbology(layer.id())

        changes = {}
        for f in layer.getFeatures():
            tn = f["tile"]
            tile = parse_tile_identifier(tn)
            if not tile:
                continue
            products = self.products_by_tile.get(tile, [])
            rec = self.recommendations.get(tile)
            version_count = len(products)
            rec_tail = rec.get("project_tail", "") if rec else ""
            local_path = self.local_product_paths.get(tile)
            is_local = bool(local_path and os.path.exists(local_path))
            status = (
                self._t("本地已有 / 可用", "Local / Ready", "Local / Listo", "Local / Prêt")
            ) if is_local else (
                self._tr("available") if rec and rec.get("download_url") else (
                    self._tr("queried") if products else self._tr("not_queried")
                )
            )

            rel_local = self._relation_localized(tile[0], tile[1])
            kind_code = str(f["kind"])
            kind_local = self._tr("required") if kind_code == "required" else self._tr("neighbor")
            display_code = f"{kind_code}_{'local' if is_local else 'missing'}"

            label_lines = [tn, rel_local, kind_local]
            if is_local:
                label_lines.append(self._t("✓ 已下载", "✓ Downloaded", "✓ Descargado", "✓ Téléchargé"))
            if rec_tail:
                label_lines.append(self._short(rec_tail, 30))

            changes[f.id()] = {
                idx_versions: version_count,
                idx_rel: rel_local,
                idx_display: display_code,
                idx_rec: rec.get("title", "") if rec else "",
                idx_proj: rec_tail,
                idx_status: status,
                idx_label: "\n".join(label_lines),
            }
        layer.dataProvider().changeAttributeValues(changes)
        layer.triggerRepaint()
        self.canvas.refresh()

    def _remove_tile_layer(self):
        if self.tile_layer_id:
            QgsProject.instance().removeMapLayer(self.tile_layer_id)
            self.tile_layer_id = None

    # ---------------- Table, batch check & version override ----------------

    def select_required_tiles(self):
        if not self.dock:
            return
        for row in range(self.dock.table.rowCount()):
            item = self.dock.table.item(row, 0)
            if not item:
                continue
            tile = tuple(item.data(Qt.ItemDataRole.UserRole))
            rec = self.recommendations.get(tile)
            has_data = bool(
                (rec and rec.get("download_url"))
                or (tile in self.local_product_paths)
            )
            item.setCheckState(
                Qt.CheckState.Checked if (tile in self.required_tiles and has_data) else Qt.CheckState.Unchecked
            )

    def select_missing_tiles(self):
        if not self.dock:
            return
        for row in range(self.dock.table.rowCount()):
            item = self.dock.table.item(row, 0)
            if not item:
                continue
            tile = tuple(item.data(Qt.ItemDataRole.UserRole))
            rec = self.recommendations.get(tile)
            is_local = bool(self.local_product_paths.get(tile) and os.path.exists(self.local_product_paths[tile]))
            downloadable = bool(rec and rec.get("download_url"))
            item.setCheckState(
                Qt.CheckState.Checked
                if (tile in self.required_tiles and downloadable and not is_local)
                else Qt.CheckState.Unchecked
            )

    def select_all_tiles(self):
        if not self.dock:
            return
        for row in range(self.dock.table.rowCount()):
            item = self.dock.table.item(row, 0)
            if item:
                item.setCheckState(Qt.CheckState.Checked)

    def uncheck_all_tiles(self):
        if not self.dock:
            return
        for row in range(self.dock.table.rowCount()):
            item = self.dock.table.item(row, 0)
            if item:
                item.setCheckState(Qt.CheckState.Unchecked)

    def _populate_table(self, query_state=None):
        if not self.dock:
            return
        if query_state is None:
            query_state = self._tr("not_queried")
        table = self.dock.table
        selected_tile = self._current_tile()
        table.setRowCount(0)

        ordered = sorted(
            self.display_tiles,
            key=lambda t: (0 if t in self.required_tiles else 1, -t[1], t[0]),
        )
        select_row = 0
        for tile in ordered:
            row = table.rowCount()
            table.insertRow(row)
            if selected_tile and tuple(tile) == tuple(selected_tile):
                select_row = row
            ix, iy = tile
            products = self.products_by_tile.get(tile, [])
            rec = self.recommendations.get(tile)
            downloadable = bool(rec and rec.get("download_url"))

            check = QTableWidgetItem("")
            check.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsSelectable
            )
            check.setCheckState(
                Qt.CheckState.Checked
                if (tile in self.required_tiles and (downloadable or tile in self.local_product_paths))
                else Qt.CheckState.Unchecked
            )
            check.setData(Qt.ItemDataRole.UserRole, tile)
            table.setItem(row, 0, check)

            local_path = self.local_product_paths.get(tile)
            if local_path:
                status_text = self._t("本地已有 / 可用", "Local / Ready", "Local / Listo", "Local / Prêt")
            else:
                status_text = (
                    self._tr("available") if downloadable
                    else (self._tr("products_no_url") if products else query_state)
                )

            values = [
                tile_name(ix, iy, mode=self.active_mode),
                self._relation_localized(ix, iy),
                self._tr("required") if tile in self.required_tiles else self._tr("neighbor"),
                str(len(products)),
                self._short(rec.get("project_tail", ""), 48) if rec else "",
                status_text,
            ]
            for col, value in enumerate(values, start=1):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, tile)
                table.setItem(row, col, item)

        if table.rowCount():
            table.selectRow(select_row)
            self.update_details()
        else:
            self.dock.details.clear()
            self.dock.version_combo.blockSignals(True)
            self.dock.version_combo.clear()
            self.dock.version_combo.setEnabled(False)
            self.dock.version_combo.blockSignals(False)

    def _on_version_override_changed(self, idx):
        if not self.dock or idx < 0:
            return
        tile = self._current_tile()
        if not tile:
            return
        chosen = self.dock.version_combo.itemData(idx)
        if not isinstance(chosen, dict):
            return
        self.recommendations[tile] = chosen
        # Re-match local cache preference for the newly chosen historical version
        self._refresh_preferred_local_for_tile(tile)
        # Update table row directly without resetting check states
        row = self.dock.table.currentRow()
        if row >= 0:
            proj_item = self.dock.table.item(row, 5)
            if proj_item:
                proj_item.setText(self._short(chosen.get("project_tail") or chosen.get("title", ""), 48))
        self._update_tile_layer_attributes()
        self.update_details(sync_combo=False)

    def update_details(self, sync_combo=True):
        row = self.dock.table.currentRow() if self.dock else -1
        if row < 0:
            return
        item = self.dock.table.item(row, 1)
        tile = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not tile:
            return

        tile = tuple(tile)
        products = self.products_by_tile.get(tile, [])
        sorted_products = sorted(
            products,
            key=lambda x: (x.get("year", 0), x.get("date_score", 0)),
            reverse=True,
        )
        rec = self.recommendations.get(tile)

        if sync_combo and self.dock:
            combo = self.dock.version_combo
            combo.blockSignals(True)
            combo.clear()
            selected_idx = 0
            for idx, p in enumerate(sorted_products):
                yr = p.get("year") or "—"
                tail = p.get("project_tail") or p.get("title") or "Product"
                combo.addItem(f"[{yr}] {self._short(tail, 56)}", p)
                if rec is p or (rec and rec.get("title") == p.get("title")):
                    selected_idx = idx
            combo.setEnabled(len(sorted_products) > 1)
            if sorted_products:
                combo.setCurrentIndex(selected_idx)
            combo.blockSignals(False)

        required = tile in self.required_tiles
        rel = self._relation_localized(tile[0], tile[1])
        grid_desc = "10,000 × 10,000 m" if self.active_mode == MODE_USGS_1M else "1° × 1° (WGS84)"
        html = [
            f"<b>{tile_name(tile[0], tile[1], mode=self.active_mode)}</b> &nbsp; | &nbsp; {rel} &nbsp; | &nbsp; "
            f"{self._tr('required') if required else self._tr('neighbor')}",
            f"<br>{self._mode_label()} &nbsp; | &nbsp; {self._grid_crs_label()} &nbsp; | &nbsp; {grid_desc}",
        ]
        local_path = self.local_product_paths.get(tile)
        local_versions = self.local_files_by_tile.get(tile, [])
        if local_path:
            local_label = self._t("本地文件", "Local file", "Archivo local", "Fichier local")
            local_count_label = self._t("本地版本数", "Local versions", "Versiones locales", "Versions locales")
            html.append(
                f"<p><b>{local_label}: </b>{self._html(local_path)}"
                f"<br><b>{local_count_label}: </b>{len(local_versions)}</p>"
            )

        if not sorted_products:
            html.append(f"<p>{self._tr('no_product')}</p>")
        else:
            html.append(f"<p>{self._tr('versions')}: <b>{len(sorted_products)}</b></p>")
            for i, p in enumerate(sorted_products, start=1):
                star = self._tr("recommended") if rec is p or (rec and rec.get("title") == p.get("title")) else ""
                size_bytes = self._expected_size_bytes(p)
                size_line = (
                    f"{self._tr('size_label')}: {self._format_bytes(size_bytes)}<br>"
                    if size_bytes > 0
                    else ""
                )
                html.append(
                    "<hr>"
                    f"<b>{i}. {self._html(p.get('project_tail') or p.get('title'))}</b> {star}<br>"
                    f"{self._tr('full_name')}: {self._html(p.get('title'))}<br>"
                    f"{size_line}"
                    f"{self._tr('published')}: {self._html(p.get('published')) or '-'}<br>"
                    f"{self._tr('updated')}: {self._html(p.get('updated')) or '-'}<br>"
                )
                if p.get("download_url"):
                    html.append(
                        f'<a href="{self._html_attr(p["download_url"])}">{self._tr("direct_download")}</a> '
                    )
                if p.get("info_url"):
                    html.append(
                        f' | <a href="{self._html_attr(p["info_url"])}">{self._tr("metadata")}</a>'
                    )
        self.dock.details.setHtml("".join(html))

    # ---------------- Open / Queued Concurrent Download ----------------

    def open_selected_product(self):
        tile = self._current_tile()
        if not tile:
            self._warn(self._t("请先在表格中选择一个瓦片。", "Select a tile in the table first."))
            return
        rec = self.recommendations.get(tile)
        if not rec:
            self._warn(self._t("该瓦片当前没有可用产品。", "No USGS product is available for this tile."))
            return
        url = rec.get("info_url") or rec.get("download_url")
        if not url:
            self._warn(self._t("该产品没有可打开的 URL。", "This product has no URL to open."))
            return
        QDesktopServices.openUrl(QUrl(url))

    def _target_paths_for_product(self, tile, rec, folder):
        url = QUrl(rec["download_url"])
        filename = url.fileName()
        if not filename:
            filename = self._safe_filename(rec.get("title") or tile_name(tile[0], tile[1], self.active_mode)) + ".tif"
        final_path = os.path.join(folder, filename)
        return final_path, final_path + ".part"

    def download_checked(self):
        if not self.dock:
            return

        self._ensure_cache_dir()
        folder = self.cache_dir

        selected = []
        skipped_local = []
        for row in range(self.dock.table.rowCount()):
            item = self.dock.table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                tile = tuple(item.data(Qt.ItemDataRole.UserRole))
                rec = self.recommendations.get(tile)
                if rec and rec.get("download_url"):
                    final_path, _part_path = self._target_paths_for_product(tile, rec, folder)
                    if os.path.exists(final_path) and self._raster_file_looks_valid(final_path):
                        self.local_product_paths[tile] = final_path
                        skipped_local.append((tile, final_path))
                        continue
                    selected.append((tile, rec))
                else:
                    local_path = self.local_product_paths.get(tile)
                    if local_path and os.path.exists(local_path):
                        skipped_local.append((tile, local_path))

        for tile, _path in skipped_local:
            self._set_tile_download_status(tile, 100, "local")

        if not selected:
            if skipped_local:
                if self.dock.add_after_download.isChecked():
                    self._import_tile_set([t for t, _ in skipped_local])
                self.dock.set_status(self._t(
                    f"勾选的 {len(skipped_local)} 个 DEM 本地已经完整存在，可直接使用。",
                    f"{len(skipped_local)} checked DEM(s) already exist locally and are ready to use.",
                ))
                return
            self._warn(self._t(
                "请先勾选至少一个具有下载 URL 的 DEM。",
                "Check at least one tile with an available download URL first.",
            ))
            return

        is_busy = bool(self.downloaders or self._download_queue)
        if not is_busy:
            self.clean_incomplete_files(silent=True)
            self._download_cancel_requested = False
            self._batch_downloaded_tiles = {t for t, _ in skipped_local}
            self.download_targets.clear()
            self.download_progress.clear()
            self.download_completed_paths.clear()
            self.download_folder = folder
            self.download_total_files = 0
            self.dock.progress_bar.setRange(0, 100)
            self.dock.progress_bar.setValue(0)
        else:
            self._download_cancel_requested = False

        queued_now = 0
        for tile, rec in selected:
            _final_path, part_path = self._target_paths_for_product(tile, rec, folder)
            existing_state = self.download_progress.get(part_path)
            if existing_state and existing_state.get("status") in ("queued", "downloading"):
                continue
            self.download_targets[part_path] = tile
            self.download_progress[part_path] = {
                "received": 0,
                "total": self._expected_size_bytes(rec),
                "finished": False,
                "status": "queued",
            }
            self._download_queue.append((tile, rec, 0))
            self.download_total_files += 1
            self._set_tile_download_status(tile, 0, "queued")
            queued_now += 1

        if queued_now == 0:
            self.dock.set_status(self._t(
                "所选 DEM 已在下载队列中。",
                "Selected DEM tile(s) are already queued or downloading.",
            ))
            return

        self.dock.cancel_download_btn.setEnabled(True)
        self.dock.cache_path_edit.setText(folder)
        self.dock.set_status(self._t(
            f"已加入 {queued_now} 个 DEM 下载任务（最多 {MAX_CONCURRENT_DOWNLOADS} 并发，失败自动重试）→ {folder}",
            f"Queued {queued_now} DEM download(s) (max {MAX_CONCURRENT_DOWNLOADS} concurrent, auto-retry) → {folder}",
        ))
        self._pump_download_queue()
        self._update_overall_download_progress()

    def _pump_download_queue(self):
        while (
            not self._download_cancel_requested
            and len(self.downloaders) < MAX_CONCURRENT_DOWNLOADS
            and self._download_queue
        ):
            tile, rec, attempt = self._download_queue.pop(0)
            self._start_single_download(tile, rec, attempt)

    def _start_single_download(self, tile, rec, attempt=0):
        folder = self.download_folder or self.cache_dir
        url = QUrl(rec["download_url"])
        final_path, part_path = self._target_paths_for_product(tile, rec, folder)

        if os.path.exists(part_path):
            try:
                os.remove(part_path)
            except Exception as exc:
                QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

        state = self.download_progress.setdefault(
            part_path,
            {"received": 0, "total": self._expected_size_bytes(rec), "finished": False, "status": "downloading"},
        )
        state["received"] = 0
        state["finished"] = False
        state["status"] = "downloading"
        state["attempt"] = attempt

        downloader = QgsFileDownloader(url, part_path, "", True)
        downloader.downloadCompleted.connect(
            lambda *_args, p=part_path, final=final_path, t=tile, r=rec, att=attempt:
                self._download_completed_atomic(p, final, t, r, att)
        )
        downloader.downloadProgress.connect(
            lambda received, total, p=part_path:
                self._download_progress(p, received, total)
        )
        downloader.downloadError.connect(
            lambda messages, p=part_path, t=tile, r=rec, att=attempt:
                self._download_error(p, messages, t, r, att)
        )
        downloader.downloadExited.connect(
            lambda *_args, d=downloader: self._download_exited(d)
        )

        self.downloaders.append(downloader)
        self._set_tile_download_status(tile, 0, "downloading")
        downloader.startDownload()

    def _download_completed_atomic(self, part_path, final_path, tile, rec, attempt=0):
        state = self.download_progress.setdefault(
            part_path, {"received": 0, "total": 0, "finished": False, "status": "downloading"}
        )

        try:
            expected = self._expected_size_bytes(rec)
            actual = os.path.getsize(part_path) if os.path.exists(part_path) else 0

            # Avoid falsely rejecting re-compressed USGS COGs: only reject if clearly truncated (<50%)
            # or GDAL/QGIS cannot open the GeoTIFF cleanly.
            if expected and actual and actual < expected * 0.50:
                raise IOError(f"Truncated file: {actual} bytes < 50% of expected {expected} bytes")

            if not self._raster_file_looks_valid(part_path):
                raise IOError("Downloaded GeoTIFF cannot be opened as a valid raster.")

            if os.path.exists(final_path):
                os.remove(final_path)
            os.replace(part_path, final_path)

            state["finished"] = True
            state["status"] = "completed"
            if state.get("total", 0) > 0:
                state["received"] = state["total"]
            else:
                state["total"] = actual
                state["received"] = actual

            self.local_product_paths[tile] = final_path
            self.local_files_by_tile.setdefault(tile, [])
            if final_path not in self.local_files_by_tile[tile]:
                self.local_files_by_tile[tile].append(final_path)
            self.download_completed_paths.add(final_path)
            self._batch_downloaded_tiles.add(tile)
            self._set_tile_download_status(tile, 100, "completed")
            self._update_tile_layer_attributes()
            self._update_overall_download_progress()

            self.iface.messageBar().pushMessage(
                "USGS DEM Tile Finder",
                self._t(
                    f"下载完成：{os.path.basename(final_path)}",
                    f"Download complete: {os.path.basename(final_path)}",
                ),
                level=Qgis.MessageLevel.Success,
                duration=4,
            )
        except Exception as exc:
            try:
                if os.path.exists(part_path):
                    os.remove(part_path)
            except Exception as rm_exc:
                QgsMessageLog.logMessage(str(rm_exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

            if not self._download_cancel_requested and attempt < MAX_DOWNLOAD_RETRIES:
                state["status"] = "queued"
                state["finished"] = False
                self._download_queue.append((tile, rec, attempt + 1))
                self._set_tile_download_status(tile, None, "retrying")
                return

            state["finished"] = True
            state["status"] = "failed"
            self._set_tile_download_status(tile, 0, "failed")
            self._update_overall_download_progress()
            self._warn(self._t(
                f"下载文件校验失败，已删除未完成文件：{exc}",
                f"Downloaded file failed validation: {exc}",
            ))

    def _download_error(self, path, messages, tile=None, rec=None, attempt=0):
        state = self.download_progress.setdefault(
            path, {"received": 0, "total": 0, "finished": False, "status": "downloading"}
        )
        tile = tile or self.download_targets.get(path)

        if self._download_cancel_requested:
            state["finished"] = True
            state["status"] = "canceled"
            if tile:
                self._set_tile_download_status(tile, None, "canceled")
            self._update_overall_download_progress()
            return

        if rec is not None and attempt < MAX_DOWNLOAD_RETRIES:
            state["status"] = "queued"
            state["finished"] = False
            self._download_queue.append((tile, rec, attempt + 1))
            if tile:
                self._set_tile_download_status(tile, None, "retrying")
            self._update_overall_download_progress()
            return

        state["finished"] = True
        state["status"] = "failed"
        if tile:
            self._set_tile_download_status(tile, 0, "failed")
        self._update_overall_download_progress()
        err_text = "; ".join(messages) if isinstance(messages, (list, tuple)) else str(messages)
        self._warn(self._t(
            f"下载失败 {os.path.basename(path)}：{err_text}",
            f"Download failed {os.path.basename(path)}: {err_text}",
        ))

    def _download_exited(self, downloader):
        if downloader in self.downloaders:
            self.downloaders.remove(downloader)
        else:
            return

        self._pump_download_queue()

        if not self.downloaders and not self._download_queue and self.dock:
            self.dock.cancel_download_btn.setEnabled(False)
            self._update_overall_download_progress()
            # Defer .part cleanup until QgsFileDownloader finishes closing its QFile handle on Windows.
            QTimer.singleShot(350, lambda: self.clean_incomplete_files(silent=True))
            # Run unified import (VRT + Clip + Hillshade + Contours + Slope) when batch finishes!
            if (
                not self._download_cancel_requested
                and self.dock.add_after_download.isChecked()
                and self._batch_downloaded_tiles
            ):
                tiles_to_import = sorted(self._batch_downloaded_tiles)
                self._batch_downloaded_tiles.clear()
                self._import_tile_set(tiles_to_import)

    # ---------------- Local DEM cache ----------------

    def _ensure_cache_dir(self):
        if not self.cache_dir:
            self.cache_dir = str(Path.home() / "Documents" / "USGS_DEM")
        os.makedirs(self.cache_dir, exist_ok=True)
        if self.dock:
            self.dock.cache_path_edit.setText(self.cache_dir)

    def choose_cache_directory(self):
        self._ensure_cache_dir()
        folder = QFileDialog.getExistingDirectory(
            self.iface.mainWindow(),
            self._t("选择 USGS DEM 固定目录", "Choose USGS DEM Cache Folder"),
            self.cache_dir,
        )
        if not folder:
            return
        self.cache_dir = folder
        self.settings.setValue("USGSDEMTileFinder/cache_dir", folder)
        if self.dock:
            self.dock.cache_path_edit.setText(folder)

        removed = self.clean_incomplete_files(silent=True)
        self.scan_local_cache(auto_import=False)
        self._update_tile_layer_attributes()
        self._populate_table(query_state=self._tr("queried") if self.recommendations else self._tr("not_queried"))
        self.update_details()

        msg = self._t(f"固定 DEM 目录已改为：{folder}", f"Fixed DEM folder changed to: {folder}")
        if removed:
            msg += self._t(f"（同时清理 {removed} 个 .part 临时文件）", f" ({removed} stale .part file(s) removed)")
        self.dock.set_status(msg)

    def clean_incomplete_files(self, silent=False):
        """Remove stale .part files safely. Only check/remove broken .tif files on explicit user confirmation."""
        self._ensure_cache_dir()
        removed_parts = 0
        active_part_paths = {
            os.path.normcase(os.path.abspath(p))
            for p, s in self.download_progress.items()
            if not s.get("finished")
        }

        for path in Path(self.cache_dir).glob("*.part"):
            if os.path.normcase(os.path.abspath(str(path))) in active_part_paths:
                continue
            try:
                path.unlink()
                removed_parts += 1
            except Exception as exc:
                QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

        if silent:
            return removed_parts

        broken_tifs = []
        for ext in ("*.tif", "*.tiff", "*.TIF", "*.TIFF"):
            for path in Path(self.cache_dir).glob(ext):
                if path.is_file() and not self._raster_file_looks_valid(str(path)):
                    broken_tifs.append(path)

        removed_tifs = 0
        if broken_tifs and self.dock:
            names_preview = "\n".join(p.name for p in broken_tifs[:8])
            if len(broken_tifs) > 8:
                names_preview += f"\n… (+{len(broken_tifs) - 8})"
            answer = QMessageBox.question(
                self.dock,
                "USGS DEM Tile Finder",
                self._t(
                    f"检测到 {len(broken_tifs)} 个无法作为有效栅格打开的 .tif 文件：\n\n{names_preview}\n\n确认删除这些损坏文件？",
                    f"Found {len(broken_tifs)} unreadable .tif file(s) in cache:\n\n{names_preview}\n\nDelete these corrupted files?",
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                for p in broken_tifs:
                    try:
                        p.unlink()
                        removed_tifs += 1
                    except Exception as exc:
                        QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

        total_removed = removed_parts + removed_tifs
        if self.dock:
            self.dock.set_status(self._t(
                f"未完成文件清理完成：删除 {removed_parts} 个 .part 临时文件、{removed_tifs} 个损坏 .tif。",
                f"Cleanup finished: removed {removed_parts} .part file(s) and {removed_tifs} corrupted .tif file(s).",
            ))
            if self.display_tiles:
                try:
                    self.scan_local_cache(auto_import=False)
                    self._update_tile_layer_attributes()
                    self._populate_table(
                        query_state=self._tr("queried") if self.recommendations else self._tr("not_queried")
                    )
                except Exception as exc:
                    QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)
        return total_removed

    def _refresh_preferred_local_for_tile(self, tile):
        paths = self.local_files_by_tile.get(tile) or []
        if not paths:
            self.local_product_paths.pop(tile, None)
            return
        rec = self.recommendations.get(tile)
        preferred = None
        if rec:
            url_name = QUrl(rec.get("download_url", "")).fileName()
            if url_name:
                for p in paths:
                    if os.path.basename(p).lower() == url_name.lower():
                        preferred = p
                        break
            if preferred is None:
                title_name = self._safe_filename(rec.get("title") or "")
                for p in paths:
                    if title_name and title_name.lower() in os.path.basename(p).lower():
                        preferred = p
                        break
        if preferred is None:
            preferred = max(paths, key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0)
        self.local_product_paths[tile] = preferred

    def scan_local_cache(self, auto_import=True):
        """Scan GeoTIFFs in the fixed cache and index them by the active mode's tile key."""
        self._ensure_cache_dir()
        self.local_product_paths = {}
        self.local_files_by_tile = {}

        cache_root = Path(self.cache_dir)
        valid_files = []

        for path in cache_root.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in (".tif", ".tiff"):
                continue

            name = path.name
            # Skip plugin-derived clipped/slope rasters when indexing raw USGS tiles
            low_name = name.lower()
            if "_clipped." in low_name or "_slope." in low_name:
                continue

            tile = self._parse_tile_from_filename(name, mode=self.active_mode)
            if tile is None:
                continue

            if self.active_mode == MODE_USGS_1M:
                zone = self._parse_zone_from_filename(name)
                if self.utm_zone and zone and zone != self.utm_zone:
                    continue

            if not self._raster_file_looks_valid(str(path)):
                continue

            self.local_files_by_tile.setdefault(tile, []).append(str(path))
            valid_files.append(str(path))

        for tile in list(self.local_files_by_tile.keys()):
            self._refresh_preferred_local_for_tile(tile)

        return len(valid_files), 0

    def _parse_tile_from_filename(self, filename, mode=None):
        m_mode = mode or self.active_mode
        if m_mode == MODE_USGS_10M:
            low = filename.lower()
            if "usgs_1_" in low and "usgs_13_" not in low:
                return None
            return parse_tile_from_title(filename, mode=MODE_USGS_10M)
        if m_mode == MODE_USGS_30M:
            low = filename.lower()
            if "usgs_13_" in low:
                return None
            return parse_tile_from_title(filename, mode=MODE_USGS_30M)

        m = re.search(r"(?<![A-Za-z0-9])x\s*0*(\d{1,3})\s*y\s*0*(\d{2,4})(?!\d)", filename, re.IGNORECASE)
        if not m:
            m = re.search(r"(?:^|[_\s-])x0*(\d{1,3})y0*(\d{2,4})(?:[_\s.-]|$)", filename, re.IGNORECASE)
        if not m:
            return None
        return int(m.group(1)), int(m.group(2))

    def _parse_zone_from_filename(self, filename):
        patterns = [
            r"USGS[_\s-]*1M[_\s-]*(\d{1,2})[_\s-]*x",
            r"USGS[_\s-]*1[_\s-]*Meter[_\s-]*(\d{1,2})[_\s-]*x",
        ]
        for pat in patterns:
            m = re.search(pat, filename, re.IGNORECASE)
            if m:
                try:
                    return int(m.group(1))
                except Exception:
                    return None
        return None

    def refresh_local_status(self):
        found, _imported = self.scan_local_cache(auto_import=False)
        self._update_tile_layer_attributes()
        self._populate_table(
            query_state=self._tr("queried") if self.recommendations else self._tr("not_queried")
        )
        self.update_details()

        shown_local = sum(1 for t in self.display_tiles if t in self.local_product_paths)
        if self.dock:
            self.dock.set_status(self._t(
                f"本地缓存已刷新（{self._mode_label()}）：共识别 {found} 个有效 DEM；当前地图网格中有 {shown_local} 个区块已下载。",
                f"Local cache refreshed ({self._mode_label()}): {found} valid DEM(s) indexed; {shown_local} tile(s) ready in grid.",
            ))

    # ---------------- Terrain derivatives: Hillshade, Clip, Reproject, Elev Units, Contours, Slope ----------------

    def _raster_center_lat(self, raster_layer):
        try:
            if not raster_layer or not raster_layer.isValid():
                return None
            crs = raster_layer.crs()
            center = raster_layer.extent().center()
            if not crs.isValid():
                return None
            if crs.isGeographic():
                return float(center.y())
            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            tr = QgsCoordinateTransform(crs, wgs84, QgsProject.instance())
            pt = tr.transform(center)
            return float(pt.y())
        except Exception:
            return None

    def _add_hillshade_for_layer(self, dem_path, base_name, elev_unit=ELEV_UNIT_METERS):
        hs_name = f"{base_name} [Hillshade]"
        for lyr in QgsProject.instance().mapLayers().values():
            if lyr.name() == hs_name:
                return False
        hs_layer = QgsRasterLayer(dem_path, hs_name)
        if not hs_layer.isValid():
            return False
        try:
            crs = hs_layer.crs()
            is_geo = bool(crs.isValid() and crs.isGeographic())
            unit_name = _crs_unit_name(crs)
            center_lat = self._raster_center_lat(hs_layer) if is_geo else None
            z_factor = hillshade_z_factor(
                is_geo,
                unit_name,
                vertical_unit=elev_unit,
                center_lat=center_lat,
            )

            renderer = QgsHillshadeRenderer(hs_layer.dataProvider(), 1, 315.0, 45.0)
            renderer.setZFactor(z_factor)
            if hasattr(renderer, "setMultiDirectional"):
                renderer.setMultiDirectional(True)
            hs_layer.setRenderer(renderer)

            mult = _multiply_blend_mode()
            if mult is not None:
                hs_layer.setBlendMode(mult)
                hs_layer.setOpacity(0.55)
            else:
                hs_layer.setOpacity(0.45)
        except Exception as exc:
            QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)
        QgsProject.instance().addMapLayer(hs_layer)
        return True

    def _local_metric_crs_for_layer(self, layer):
        crs = layer.crs()
        if crs.isValid() and not crs.isGeographic():
            unit_str = _crs_unit_name(crs)
            if "meter" in unit_str or "metre" in unit_str:
                return crs
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        center = layer.extent().center()
        if crs.isValid() and crs != wgs84:
            tr = QgsCoordinateTransform(crs, wgs84, QgsProject.instance())
            center = tr.transform(center)
        zone = self._utm_zone_for_lon(center.x())
        epsg = (32600 + zone) if center.y() >= 0 else (32700 + zone)
        return QgsCoordinateReferenceSystem(f"EPSG:{epsg}")

    def _build_buffered_mask_gpkg(self, target, dst_crs, buf_m, out_gpkg_path, clip_bounds_dst=None):
        """Build a dissolved polygonal cutline GeoPackage in dst_crs with accurate metric buffer."""
        from osgeo import ogr, osr

        feats = (
            list(target.getSelectedFeatures())
            if target.selectedFeatureCount() > 0
            else list(target.getFeatures())
        )
        if not feats:
            return None

        src_crs = target.crs()
        metric_crs = self._local_metric_crs_for_layer(target) if buf_m > 0 else src_crs
        to_metric = (
            QgsCoordinateTransform(src_crs, metric_crs, QgsProject.instance())
            if src_crs.isValid() and metric_crs.isValid() and src_crs != metric_crs
            else None
        )
        to_dst = (
            QgsCoordinateTransform(metric_crs, dst_crs, QgsProject.instance())
            if metric_crs.isValid() and dst_crs.isValid() and metric_crs != dst_crs
            else None
        )

        polys = []
        for feat in feats:
            geom = feat.geometry()
            if geom is None or geom.isEmpty():
                continue
            g = QgsGeometry(geom)
            if not g.isGeosValid():
                g = g.makeValid()
            if g.isEmpty():
                continue
            if to_metric is not None:
                g.transform(to_metric)
            if buf_m > 0:
                g = g.buffer(float(buf_m), 12)
            if g.isEmpty() or g.type() != QgsWkbTypes.GeometryType.PolygonGeometry:
                continue
            if to_dst is not None:
                g.transform(to_dst)
            if not g.isGeosValid():
                g = g.makeValid()
            if not g.isEmpty():
                polys.append(g)

        if not polys:
            return None

        merged = QgsGeometry.unaryUnion(polys) if len(polys) > 1 else polys[0]
        if merged is None or merged.isEmpty():
            return None
        if clip_bounds_dst is not None and not clip_bounds_dst.isEmpty():
            clipped_geom = merged.intersection(QgsGeometry.fromRect(clip_bounds_dst))
            if clipped_geom is not None and not clipped_geom.isEmpty():
                merged = clipped_geom

        srs = osr.SpatialReference()
        if dst_crs.isValid():
            srs.ImportFromWkt(dst_crs.toWkt())

        drv = ogr.GetDriverByName("GPKG")
        if os.path.exists(out_gpkg_path):
            drv.DeleteDataSource(out_gpkg_path)
        ds = drv.CreateDataSource(out_gpkg_path)
        if ds is None:
            return None
        lyr = ds.CreateLayer("cutline", srs=srs if dst_crs.isValid() else None, geom_type=ogr.wkbMultiPolygon)
        ogr_geom = ogr.CreateGeometryFromWkt(merged.asWkt())
        if ogr_geom is None:
            ds = None
            return None
        if ogr_geom.GetGeometryType() == ogr.wkbPolygon:
            ogr_geom = ogr.ForceToMultiPolygon(ogr_geom)
        f = ogr.Feature(lyr.GetLayerDefn())
        f.SetGeometry(ogr_geom)
        lyr.CreateFeature(f)
        f = None
        ds = None
        return out_gpkg_path if os.path.exists(out_gpkg_path) else None

    def _convert_dem_to_feet(self, src_path, dst_path):
        """Convert DEM raster vertical elevation values from meters to international feet strip-by-strip."""
        try:
            import numpy as np
            from osgeo import gdal

            src_ds = gdal.Open(src_path)
            if src_ds is None:
                return None
            xsize = src_ds.RasterXSize
            ysize = src_ds.RasterYSize
            src_band = src_ds.GetRasterBand(1)
            nodata = src_band.GetNoDataValue()
            nodata_out = float(nodata) if nodata is not None else -9999.0

            drv = gdal.GetDriverByName("GTiff")
            dst_ds = drv.Create(
                dst_path,
                xsize,
                ysize,
                1,
                gdal.GDT_Float32,
                options=["COMPRESS=DEFLATE", "TILED=YES"],
            )
            if dst_ds is None:
                src_ds = None
                return None

            dst_ds.SetGeoTransform(src_ds.GetGeoTransform())
            dst_ds.SetProjection(src_ds.GetProjection())
            dst_ds.SetMetadataItem("ELEVATION_UNITS", "ft")

            dst_band = dst_ds.GetRasterBand(1)
            dst_band.SetNoDataValue(nodata_out)
            dst_band.SetUnitType("ft")

            strip_rows = 1024
            factor = np.float32(FEET_PER_METER)
            for y in range(0, ysize, strip_rows):
                rows = min(strip_rows, ysize - y)
                arr = src_band.ReadAsArray(0, y, xsize, rows).astype(np.float32, copy=False)
                if nodata is not None:
                    mask = np.isnan(arr) | np.isclose(arr, float(nodata), rtol=0.0, atol=1e-5)
                else:
                    mask = np.isnan(arr)
                converted = np.where(mask, np.float32(nodata_out), arr * factor)
                dst_band.WriteArray(converted, 0, y)

            dst_ds.FlushCache()
            dst_ds = None
            src_ds = None

            if os.path.exists(dst_path):
                chk = QgsRasterLayer(dst_path, "__usgs_feet_validation__")
                if chk.isValid() and chk.width() > 0 and chk.height() > 0:
                    return dst_path
        except Exception as exc:
            QgsMessageLog.logMessage(
                f"Elevation unit conversion to feet failed: {exc}",
                "USGS DEM Tile Finder",
                Qgis.MessageLevel.Warning,
            )
        return None

    def _compute_clip_bounds_in_crs(self, target, dst_crs, dem_crs, dem_ext, buf_m):
        """Compute buffered target bounding box intersected with DEM extent, expressed in dst_crs."""
        rect = target.boundingBoxOfSelected() if target.selectedFeatureCount() > 0 else target.extent()
        if rect.isNull():
            return None

        if target.crs() != dem_crs and target.crs().isValid() and dem_crs.isValid():
            tr = QgsCoordinateTransform(target.crs(), dem_crs, QgsProject.instance())
            rect = tr.transformBoundingBox(rect)

        if dem_crs.isValid() and dem_crs.isGeographic():
            lat_rad = math.radians(max(-80.0, min(80.0, rect.center().y())))
            dy = buf_m / METERS_PER_DEGREE_LAT
            dx = buf_m / max(1000.0, METERS_PER_DEGREE_LAT * math.cos(lat_rad))
            clip_rect = QgsRectangle(
                rect.xMinimum() - dx,
                rect.yMinimum() - dy,
                rect.xMaximum() + dx,
                rect.yMaximum() + dy,
            )
        else:
            unit_str = _crs_unit_name(dem_crs)
            buf_units = buf_m * FEET_PER_METER if ("foot" in unit_str or "feet" in unit_str) else buf_m
            clip_rect = QgsRectangle(
                rect.xMinimum() - buf_units,
                rect.yMinimum() - buf_units,
                rect.xMaximum() + buf_units,
                rect.yMaximum() + buf_units,
            )

        clip_rect = clip_rect.intersect(dem_ext)
        if clip_rect.isEmpty():
            return None

        if dst_crs.isValid() and dem_crs.isValid() and dst_crs != dem_crs:
            tr_dst = QgsCoordinateTransform(dem_crs, dst_crs, QgsProject.instance())
            return tr_dst.transformBoundingBox(clip_rect)
        return clip_rect

    def _prepare_output_dem(self, src_dem_path, base_name):
        """Apply optional Clip (exact polygon mask or bbox), Project CRS reprojection, and ft elevation conversion."""
        use_clip = bool(self.dock and self.dock.clip_check.isChecked())
        clip_mode = self.dock.current_clip_mode() if self.dock else CLIP_MODE_MASK
        use_reproj = bool(self.dock and self.dock.reproject_check.isChecked())
        elev_unit = self.dock.current_elev_unit() if self.dock else ELEV_UNIT_METERS

        if not use_clip and not use_reproj and elev_unit == ELEV_UNIT_METERS:
            return src_dem_path, base_name, ELEV_UNIT_METERS

        dem_layer = QgsRasterLayer(src_dem_path, "__dem_prep_probe__")
        if not dem_layer.isValid():
            return src_dem_path, base_name, ELEV_UNIT_METERS

        dem_crs = dem_layer.crs()
        dem_ext = dem_layer.extent()
        proj_crs = QgsProject.instance().crs()
        do_reproj = bool(
            use_reproj
            and proj_crs.isValid()
            and dem_crs.isValid()
            and proj_crs.authid() != dem_crs.authid()
        )
        dst_crs = proj_crs if do_reproj else dem_crs

        target = None
        if use_clip:
            target = self._find_target_vector_layer()
            if target is None:
                self._warn(self._t(
                    "未找到可裁剪的目标 Parcel/矢量图层，已跳过裁剪。",
                    "No target Parcel/vector layer found for clipping; clipping skipped.",
                    "No se encontró capa vectorial de parcela para recortar; recorte omitido.",
                    "Aucune couche vectorielle/parcelle trouvée pour le découpage ; ignoré.",
                ))
                use_clip = False

        cur_path = src_dem_path
        cur_base = base_name

        if use_clip or do_reproj:
            try:
                from osgeo import gdal

                src_ds = gdal.Open(src_dem_path)
                src_nodata = src_ds.GetRasterBand(1).GetNoDataValue() if src_ds is not None else None
                src_ds = None
                dst_nodata = float(src_nodata) if src_nodata is not None else -9999.0

                buf_m = float(self.dock.clip_buf_spin.value()) if self.dock else 100.0
                suffix_parts = []
                warp_kwargs = {
                    "resampleAlg": gdal.GRA_Bilinear,
                    "dstNodata": dst_nodata,
                    "creationOptions": ["COMPRESS=DEFLATE", "TILED=YES"],
                }
                if do_reproj:
                    warp_kwargs["dstSRS"] = dst_crs.toWkt()
                    crs_tag = self._safe_filename(dst_crs.authid() or "projcrs")
                    suffix_parts.append(crs_tag)

                with tempfile.TemporaryDirectory() as tmpdir:
                    if use_clip and target is not None:
                        clip_rect = self._compute_clip_bounds_in_crs(target, dst_crs, dem_crs, dem_ext, buf_m)
                        if clip_rect is None:
                            self._warn(self._t(
                                "目标地块图层与所选 DEM 没有重叠区域，已跳过裁剪。",
                                "Target Parcel/vector layer does not overlap the DEM; clipping skipped.",
                                "La capa de parcela no se superpone con el DEM; recorte omitido.",
                                "La couche de parcelle ne chevauche pas le MNT ; découpage ignoré.",
                            ))
                            use_clip = False
                        else:
                            safe_target = self._safe_filename(target.name())[:28]
                            used_mask = False
                            if clip_mode == CLIP_MODE_MASK:
                                mask_gpkg = os.path.join(tmpdir, "cutline.gpkg")
                                built = self._build_buffered_mask_gpkg(
                                    target,
                                    dst_crs,
                                    buf_m,
                                    mask_gpkg,
                                    clip_bounds_dst=clip_rect,
                                )
                                if built:
                                    warp_kwargs["cutlineDSName"] = built
                                    warp_kwargs["cropToCutline"] = True
                                    used_mask = True
                                    suffix_parts.insert(0, f"{safe_target}_mask_buf{int(buf_m)}m")
                            if not used_mask:
                                warp_kwargs["outputBounds"] = (
                                    clip_rect.xMinimum(),
                                    clip_rect.yMinimum(),
                                    clip_rect.xMaximum(),
                                    clip_rect.yMaximum(),
                                )
                                if dst_crs.isValid():
                                    warp_kwargs["outputBoundsSRS"] = dst_crs.toWkt()
                                suffix_parts.insert(0, f"{safe_target}_bbox_buf{int(buf_m)}m")

                    if use_clip or do_reproj:
                        suffix = "_".join(suffix_parts) if suffix_parts else "processed"
                        out_path = os.path.join(self.cache_dir, f"{base_name}_{suffix}.tif")
                        opts = gdal.WarpOptions(**warp_kwargs)
                        ds = gdal.Warp(out_path, src_dem_path, options=opts)
                        if ds is not None:
                            ds.FlushCache()
                            ds = None
                        if os.path.exists(out_path):
                            chk = QgsRasterLayer(out_path, "__usgs_warp_validation__")
                            if chk.isValid() and chk.width() > 0 and chk.height() > 0:
                                cur_path = out_path
                                cur_base = os.path.splitext(os.path.basename(out_path))[0]
            except Exception as exc:
                QgsMessageLog.logMessage(
                    f"DEM clip/reproject error: {exc}",
                    "USGS DEM Tile Finder",
                    Qgis.MessageLevel.Warning,
                )

        out_unit = ELEV_UNIT_METERS
        if elev_unit == ELEV_UNIT_FEET:
            ft_path = os.path.join(self.cache_dir, f"{cur_base}_ft.tif")
            converted = self._convert_dem_to_feet(cur_path, ft_path)
            if converted:
                cur_path = converted
                cur_base = os.path.splitext(os.path.basename(converted))[0]
                out_unit = ELEV_UNIT_FEET

        return cur_path, cur_base, out_unit

    def _clip_dem_to_target_layer(self, src_dem_path, base_name):
        """Backward-compatible wrapper that clips the DEM/VRT using current dock clip mode + buffer."""
        if not self.dock:
            return None
        prev_clip = self.dock.clip_check.isChecked()
        prev_reproj = self.dock.reproject_check.isChecked()
        prev_unit = self.dock.elev_unit_combo.currentIndex()
        try:
            self.dock.clip_check.setChecked(True)
            self.dock.reproject_check.setChecked(False)
            self.dock.elev_unit_combo.setCurrentIndex(0)
            out_path, _, _ = self._prepare_output_dem(src_dem_path, base_name)
            return out_path if out_path != src_dem_path else None
        finally:
            self.dock.clip_check.setChecked(prev_clip)
            self.dock.reproject_check.setChecked(prev_reproj)
            self.dock.elev_unit_combo.setCurrentIndex(prev_unit)

    def _generate_contours(self, dem_path, base_name, elev_unit=ELEV_UNIT_METERS):
        """Generate contours in feet or meters via GDAL with both ELEV_M and ELEV_FT attributes."""
        if not self.dock:
            return None
        interval_val, unit = self.dock.current_contour_spec()
        interval_native = contour_interval_in_dem_units(interval_val, unit, dem_elev_unit=elev_unit)
        tag = f"{interval_val:g}{unit}"
        out_path = os.path.join(self.cache_dir, f"{base_name}_contours_{tag}.gpkg")

        try:
            from osgeo import gdal, ogr, osr

            ds = gdal.Open(dem_path)
            if ds is None:
                return None
            band = ds.GetRasterBand(1)
            nodata = band.GetNoDataValue()
            use_nodata = 1 if nodata is not None else 0
            nodata_val = float(nodata) if nodata is not None else 0.0

            srs = osr.SpatialReference()
            wkt = ds.GetProjection()
            if wkt:
                srs.ImportFromWkt(wkt)

            drv = ogr.GetDriverByName("GPKG")
            if os.path.exists(out_path):
                try:
                    drv.DeleteDataSource(out_path)
                except Exception as exc:
                    QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

            out_ds = drv.CreateDataSource(out_path)
            layer = out_ds.CreateLayer("contours", srs=srs if wkt else None, geom_type=ogr.wkbLineString)
            layer.CreateField(ogr.FieldDefn("ID", ogr.OFTInteger))
            layer.CreateField(ogr.FieldDefn("ELEV_M", ogr.OFTReal))
            layer.CreateField(ogr.FieldDefn("ELEV_FT", ogr.OFTReal))

            dem_is_ft = str(elev_unit or ELEV_UNIT_METERS).lower().startswith("f")
            elev_field_idx = 2 if dem_is_ft else 1

            gdal.ContourGenerate(
                band,
                float(interval_native),
                0.0,
                [],
                use_nodata,
                nodata_val,
                layer,
                0,
                elev_field_idx,
            )

            layer.StartTransaction()
            layer.ResetReading()
            feat = layer.GetNextFeature()
            while feat is not None:
                if dem_is_ft:
                    elev_ft = feat.GetField("ELEV_FT")
                    if elev_ft is not None:
                        feat.SetField("ELEV_M", round(float(elev_ft) * METERS_PER_FOOT, 3))
                        layer.SetFeature(feat)
                else:
                    elev_m = feat.GetField("ELEV_M")
                    if elev_m is not None:
                        feat.SetField("ELEV_FT", round(float(elev_m) * FEET_PER_METER, 2))
                        layer.SetFeature(feat)
                feat = layer.GetNextFeature()
            layer.CommitTransaction()

            out_ds = None
            ds = None

            if not os.path.exists(out_path):
                return None

            layer_name = f"{base_name} [Contours {tag}]"
            vlayer = QgsVectorLayer(out_path, layer_name, "ogr")
            if vlayer.isValid():
                line_sym = QgsLineSymbol.createSimple({
                    "color": "122,74,26,210",
                    "width": "0.32",
                })
                vlayer.setRenderer(QgsSingleSymbolRenderer(line_sym))

                pal = QgsPalLayerSettings()
                pal.enabled = True
                pal.isExpression = True
                pal.fieldName = (
                    "round(\"ELEV_FT\", 1) || ' ft'"
                    if unit == "ft"
                    else "round(\"ELEV_M\", 2) || ' m'"
                )
                pal.placement = Qgis.LabelPlacement.Curved
                fmt = QgsTextFormat()
                fmt.setSize(7.5)
                fmt.setColor(QColor(95, 52, 14))
                buf = QgsTextBufferSettings()
                buf.setEnabled(True)
                buf.setSize(0.8)
                buf.setColor(QColor(255, 255, 255, 220))
                fmt.setBuffer(buf)
                pal.setFormat(fmt)
                vlayer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
                vlayer.setLabelsEnabled(True)
                QgsProject.instance().addMapLayer(vlayer)
                return out_path
        except Exception as exc:
            QgsMessageLog.logMessage(f"Contour generation failed: {exc}", "USGS DEM Tile Finder", Qgis.MessageLevel.Warning)
        return None

    def _generate_slope(self, dem_path, base_name, elev_unit=ELEV_UNIT_METERS):
        """Generate terrain slope raster in degrees via GDAL DEMProcessing with latitude & unit scaling."""
        out_path = os.path.join(self.cache_dir, f"{base_name}_slope.tif")
        try:
            from osgeo import gdal

            probe = QgsRasterLayer(dem_path, "__slope_crs_probe__")
            crs = probe.crs() if probe.isValid() else QgsCoordinateReferenceSystem()
            is_geo = bool(crs.isValid() and crs.isGeographic())
            unit_name = _crs_unit_name(crs)
            center_lat = self._raster_center_lat(probe) if is_geo else None
            scale = slope_scale(
                is_geo,
                horizontal_unit=unit_name,
                vertical_unit=elev_unit,
                center_lat=center_lat,
            )

            ds = gdal.DEMProcessing(
                out_path,
                dem_path,
                "slope",
                scale=scale,
                computeEdges=True,
                creationOptions=["COMPRESS=DEFLATE", "TILED=YES"],
            )
            if ds is not None:
                ds.FlushCache()
                ds = None

            if os.path.exists(out_path):
                self._add_raster_if_needed(out_path, display_name=f"{base_name} [Slope °]")
                return out_path
        except Exception as exc:
            QgsMessageLog.logMessage(f"Slope generation failed: {exc}", "USGS DEM Tile Finder", Qgis.MessageLevel.Warning)
        return None

    def _apply_terrain_derivatives(self, dem_path, base_name, elev_unit=ELEV_UNIT_METERS):
        if not self.dock:
            return
        if self.dock.hillshade_check.isChecked():
            self._add_hillshade_for_layer(dem_path, base_name, elev_unit=elev_unit)
        if self.dock.contour_check.isChecked():
            self._generate_contours(dem_path, base_name, elev_unit=elev_unit)
        if self.dock.slope_check.isChecked():
            self._generate_slope(dem_path, base_name, elev_unit=elev_unit)

    def _import_tile_set(self, tiles):
        self.scan_local_cache(auto_import=False)
        imported = 0
        already = 0
        missing = []
        valid_paths = []
        tile_codes = []

        for tile in sorted(tiles):
            code = tile_name(tile[0], tile[1], self.active_mode)
            path = self.local_product_paths.get(tile)
            if not path:
                missing.append(code)
                continue
            valid_paths.append(path)
            tile_codes.append(code)

        if not valid_paths:
            return 0, 0, missing

        use_vrt = bool(self.dock and self.dock.build_vrt_check.isChecked() and len(valid_paths) >= 2)

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            if use_vrt:
                try:
                    from osgeo import gdal
                    vrt_name = build_vrt_filename(self.active_mode, tile_codes)
                    vrt_path = os.path.join(self.cache_dir, vrt_name)
                    ds = gdal.BuildVRT(vrt_path, valid_paths)
                    if ds is not None:
                        ds.FlushCache()
                        ds = None
                    if os.path.exists(vrt_path):
                        vrt_base = os.path.splitext(vrt_name)[0]
                        target_path, target_base, elev_unit = self._prepare_output_dem(vrt_path, vrt_base)
                        if self._add_raster_if_needed(target_path):
                            imported = 1
                        else:
                            already = 1
                        self._apply_terrain_derivatives(target_path, target_base, elev_unit=elev_unit)
                        return imported, already, missing
                except Exception as exc:
                    QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

            for path in valid_paths:
                src_base = os.path.splitext(os.path.basename(path))[0]
                target_path, target_base, elev_unit = self._prepare_output_dem(path, src_base)
                if self._add_raster_if_needed(target_path):
                    imported += 1
                else:
                    already += 1
                self._apply_terrain_derivatives(target_path, target_base, elev_unit=elev_unit)
        finally:
            QApplication.restoreOverrideCursor()

        return imported, already, missing

    def import_required_local_dems(self):
        imported, already, missing = self._import_tile_set(self.required_tiles)

        self._update_tile_layer_attributes()
        self._populate_table(
            query_state=self._tr("queried") if self.recommendations else self._tr("not_queried")
        )

        if self.dock:
            msg = self._t(
                f"所需 DEM 一键导入完成：新加入 {imported} 个，已在 QGIS 中 {already} 个，本地缺少 {len(missing)} 个。",
                f"Required DEM import: {imported} added, {already} already in QGIS, {len(missing)} missing locally.",
            )
            if missing:
                msg += self._t(" 缺少：" + "、".join(missing), " Missing: " + ", ".join(missing))
            self.dock.set_status(msg)

    def import_checked_local_dems(self):
        if not self.dock:
            return

        checked_tiles = []
        for row in range(self.dock.table.rowCount()):
            item = self.dock.table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                value = item.data(Qt.ItemDataRole.UserRole)
                if value:
                    checked_tiles.append(tuple(value))

        if not checked_tiles:
            self._warn(self._t("请先勾选至少一个 Tile。", "Check at least one Tile first."))
            return

        imported, already, missing = self._import_tile_set(checked_tiles)
        self._update_tile_layer_attributes()

        msg = self._t(
            f"勾选区块导入完成：新加入 {imported} 个，已加载 {already} 个，本地未找到 {len(missing)} 个。",
            f"Checked DEM import: {imported} added, {already} already loaded, {len(missing)} not found locally.",
        )
        if missing:
            msg += self._t(" 未找到：" + "、".join(missing), " Missing: " + ", ".join(missing))
        self.dock.set_status(msg)

    def _expected_size_bytes(self, rec):
        if not rec:
            return 0
        raw = rec.get("raw") or {}
        value = raw.get("sizeInBytes") or raw.get("size") or rec.get("size") or 0
        try:
            if isinstance(value, str):
                m = re.search(r"\d+", value.replace(",", ""))
                return int(m.group(0)) if m else 0
            return int(value)
        except Exception:
            return 0

    def _raster_file_looks_valid(self, path):
        try:
            if not os.path.exists(path):
                return False
            st = os.stat(path)
            if st.st_size < 256:
                return False
            key = os.path.normcase(os.path.abspath(path))
            sig = (getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)), st.st_size)
            if self._valid_raster_cache.get(key) == sig:
                return True
            layer = QgsRasterLayer(path, "__usgs_dem_validation__")
            if not layer.isValid():
                return False
            provider = layer.dataProvider()
            valid = layer.width() > 0 and layer.height() > 0 and provider is not None
            if valid:
                self._valid_raster_cache[key] = sig
            return valid
        except Exception:
            return False

    def _add_raster_if_needed(self, path, display_name=None):
        path_norm = os.path.normcase(os.path.abspath(path))
        for layer in QgsProject.instance().mapLayers().values():
            try:
                if isinstance(layer, QgsRasterLayer):
                    source = layer.source().split("|", 1)[0]
                    if os.path.normcase(os.path.abspath(source)) == path_norm:
                        layer.triggerRepaint()
                        return False
            except Exception as exc:
                QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

        layer = self.iface.addRasterLayer(path, display_name or os.path.basename(path))
        return bool(layer and layer.isValid())

    # ---------------- Download progress ----------------

    def _download_progress(self, path, received, total):
        state = self.download_progress.setdefault(
            path, {"received": 0, "total": 0, "finished": False, "status": "downloading"}
        )
        state["received"] = max(0, int(received))
        if int(total) > 0:
            state["total"] = int(total)

        eff_total = state.get("total", 0)
        tile = self.download_targets.get(path)
        if tile and eff_total > 0:
            percent = max(0, min(100, int(round(received * 100.0 / eff_total))))
            self._set_tile_download_status(tile, percent, "downloading")
        elif tile:
            self._set_tile_download_status(tile, None, "downloading")

        self._update_overall_download_progress()

    def _set_tile_download_status(self, tile, percent=None, state="downloading"):
        if not self.dock:
            return
        table = self.dock.table
        for row in range(table.rowCount()):
            item = table.item(row, 1)
            if not item:
                continue
            item_tile = item.data(Qt.ItemDataRole.UserRole)
            if not item_tile or tuple(item_tile) != tuple(tile):
                continue

            status_item = table.item(row, 6)
            if not status_item:
                return

            if state == "completed":
                text = self._t("下载完成", "Downloaded", "Descargado", "Téléchargé")
            elif state == "failed":
                text = self._t("下载失败", "Failed", "Fallido", "Échoué")
            elif state == "canceled":
                text = self._t("已取消", "Canceled", "Cancelado", "Annulé")
            elif state == "queued":
                text = self._t("排队中", "Queued", "En cola", "En file")
            elif state == "retrying":
                text = self._t("重试中…", "Retrying…", "Reintentando…", "Nouvel essai…")
            elif state == "local":
                text = self._t("本地已有 / 可用", "Local / Ready", "Local / Listo", "Local / Prêt")
            else:
                if percent is None:
                    text = self._t("下载中…", "Downloading…", "Descargando…", "Téléchargement…")
                else:
                    text = self._t(
                        f"下载中 {percent}%",
                        f"Downloading {percent}%",
                        f"Descargando {percent}%",
                        f"Téléchargement {percent}%",
                    )
            status_item.setText(text)
            break

    def _update_overall_download_progress(self):
        if not self.dock:
            return

        states = list(self.download_progress.values())
        if not states:
            self.dock.progress_bar.setRange(0, 100)
            self.dock.progress_bar.setValue(0)
            self.dock.progress_label.setText(self._t("尚未开始下载。", "No active downloads."))
            return

        completed_cnt = sum(1 for s in states if s.get("status") == "completed")
        failed_cnt = sum(1 for s in states if s.get("status") == "failed")
        canceled_cnt = sum(1 for s in states if s.get("status") == "canceled")
        finished_cnt = sum(1 for s in states if s.get("finished"))

        known_total = sum(s.get("total", 0) for s in states if s.get("total", 0) > 0)
        known_received = sum(
            min(s.get("received", 0), s.get("total", 0))
            for s in states
            if s.get("total", 0) > 0 and s.get("status") not in ("failed", "canceled")
        )

        all_done = finished_cnt >= self.download_total_files and self.download_total_files > 0
        if all_done:
            self.dock.progress_bar.setRange(0, 100)
            if failed_cnt == 0 and canceled_cnt == 0:
                self.dock.progress_bar.setValue(100)
            else:
                pct = int(round(completed_cnt * 100.0 / max(1, self.download_total_files)))
                self.dock.progress_bar.setValue(pct)
            self.dock.cancel_download_btn.setEnabled(False)
        elif known_total > 0:
            percent = max(0, min(99, int(round(known_received * 100.0 / known_total))))
            self.dock.progress_bar.setRange(0, 100)
            self.dock.progress_bar.setValue(percent)
        else:
            self.dock.progress_bar.setRange(0, 0)

        rec_text = self._format_bytes(known_received)
        total_text = self._format_bytes(known_total) if known_total > 0 else "—"
        folder = self.download_folder
        extra_fail = (
            self._t(f" / {failed_cnt} 失败", f" / {failed_cnt} failed")
            if failed_cnt
            else ""
        )
        label = self._t(
            f"文件：{completed_cnt}/{self.download_total_files} 成功{extra_fail}  |  数据：{rec_text} / {total_text}",
            f"Files: {completed_cnt}/{self.download_total_files} done{extra_fail}  |  Data: {rec_text} / {total_text}",
        )
        if folder:
            label += self._t(f"\n固定目录：{folder}", f"\nCache folder: {folder}")

        self.dock.progress_label.setText(label)

    def cancel_all_downloads(self):
        self._download_cancel_requested = True
        self._download_queue.clear()
        active = list(self.downloaders)
        for downloader in active:
            try:
                downloader.cancelDownload()
            except Exception as exc:
                QgsMessageLog.logMessage(str(exc), "USGS DEM Tile Finder", Qgis.MessageLevel.Info)

        for path, tile in self.download_targets.items():
            state = self.download_progress.get(path, {})
            if not state.get("finished"):
                state["finished"] = True
                state["status"] = "canceled"
                self._set_tile_download_status(tile, None, "canceled")

        self._update_overall_download_progress()
        if self.dock:
            self.dock.cancel_download_btn.setEnabled(False)
            self.dock.set_status(self._t("已请求取消全部下载。", "Download cancellation requested."))

    def _format_bytes(self, value):
        try:
            value = float(value)
        except Exception:
            return "0 B"
        units = ["B", "KB", "MB", "GB", "TB"]
        i = 0
        while value >= 1024.0 and i < len(units) - 1:
            value /= 1024.0
            i += 1
        if i == 0:
            return f"{int(value)} {units[i]}"
        return f"{value:.1f} {units[i]}"

    # ---------------- Clear / utility ----------------

    def clear_results(self):
        self.cancel_all_downloads()
        self._remove_tile_layer()
        self.required_tiles = set()
        self.display_tiles = set()
        self.products_by_tile = {}
        self.recommendations = {}
        self.winning_project = ""
        self.anchor_tile = None
        self.utm_crs = None
        self.utm_zone = None
        self._last_input_kind = None
        self._last_wgs84_lonlat = None
        self._last_geom = None
        self._last_geom_crs = None
        self._auto_fallback_stage = 0
        self._batch_downloaded_tiles.clear()
        self.download_progress.clear()
        self.download_targets.clear()
        self.download_completed_paths.clear()
        self.download_folder = ""
        self.download_total_files = 0
        if self.dock:
            self.dock.table.setRowCount(0)
            self.dock.details.clear()
            self.dock.version_combo.blockSignals(True)
            self.dock.version_combo.clear()
            self.dock.version_combo.setEnabled(False)
            self.dock.version_combo.blockSignals(False)
            self.dock.progress_bar.setRange(0, 100)
            self.dock.progress_bar.setValue(0)
            self.dock.progress_label.setText(self._t("尚未开始下载。", "No active downloads."))
            self.dock.cancel_download_btn.setEnabled(False)
            self.dock.set_status(self._t("结果已清除。", "Results cleared."))

    def _current_tile(self):
        if not self.dock:
            return None
        row = self.dock.table.currentRow()
        if row < 0:
            return None
        item = self.dock.table.item(row, 1)
        value = item.data(Qt.ItemDataRole.UserRole) if item else None
        return tuple(value) if value else None

    def _winning_project_label(self):
        if not self.winning_project:
            return ""
        for products in self.products_by_tile.values():
            for p in products:
                if p.get("project_key") == self.winning_project:
                    return p.get("project_tail") or p.get("title") or ""
        return self.winning_project

    def _short(self, s, n):
        s = str(s or "")
        return s if len(s) <= n else s[: n - 1] + "…"

    def _safe_filename(self, s):
        s = re.sub(r'[\\/:*?"<>|]+', "_", str(s))
        return s.strip(" ._") or "USGS_DEM"

    def _html(self, s):
        return (
            str(s or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    def _html_attr(self, s):
        return self._html(s).replace('"', "&quot;")

    def _warn(self, text):
        if self.dock:
            self.dock.set_status(text)
        self.iface.messageBar().pushMessage(
            "USGS DEM Tile Finder", text, level=Qgis.MessageLevel.Warning, duration=8
        )

    def _error(self, text):
        if self.dock:
            self.dock.set_status(text)
        self.iface.messageBar().pushMessage(
            "USGS DEM Tile Finder", text, level=Qgis.MessageLevel.Critical, duration=10
        )
