# -*- coding: utf-8 -*-

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QAction, QDockWidget, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QCheckBox, QComboBox, QTableWidget, QHeaderView,
    QTextBrowser, QAbstractItemView, QGroupBox, QProgressBar, QSizePolicy,
    QLineEdit, QScrollArea, QFrame, QMenu
)

from .core_logic import (
    CLIP_MODE_BBOX,
    CLIP_MODE_MASK,
    CONTOUR_PRESETS,
    ELEV_UNIT_FEET,
    ELEV_UNIT_METERS,
    MODE_AUTO,
    MODE_USGS_10M,
    MODE_USGS_1M,
    MODE_USGS_30M,
)

LANGUAGES = [
    ("English", "en"),
    ("简体中文", "zh"),
    ("Español", "es"),
    ("Français", "fr"),
]

UI_TEXTS = {
    "en": {
        "basemap_btn": "Layers",
        "basemap_tip": "Add US reference basemaps (Esri Satellite, USGS Relief/Topo) or FEMA NFHL Flood Hazard Zones.",
        "layer_esri_sat": "Esri World Imagery (Satellite)",
        "layer_usgs_relief": "USGS 3DEP Shaded Relief",
        "layer_usgs_topo": "USGS National Map Topo",
        "layer_fema_nfhl": "FEMA NFHL Flood Hazard Zones + BFE",
        "best_size": "Best Size",
        "best_size_tip": "Restore recommended right-dock width and tile list height.",
        "float_win": "Float",
        "dock_win": "Dock",
        "float_tip": "Switch to a floating window when a larger workspace is needed.",
        "support_btn": "☕ Support",
        "support_tip": "Support open-source development on Ko-fi: https://ko-fi.com/susnzhe",
        "intro": (
            "Nationwide US USGS 3DEP DEM toolkit (1m 10km UTM + 10m/30m 1°×1°). "
            "Locate by address, coordinates, map click, extent, or Parcel layer; import with VRT mosaic, "
            "parcel clipping, contours (ft/m), hillshade & slope."
        ),
        "sec1": "1. Area Detection && Resolution",
        "source_label": "Resolution:",
        "locate_label": "Address / Lat,Lon:",
        "locate_placeholder": "e.g. Scottsdale, AZ  or  33.4484, -112.0740  or  85255",
        "locate_btn": "Locate",
        "pick_btn": "① Pick Point",
        "extent_btn": "② Map Extent",
        "layer_btn": "③ Parcel / Layer",
        "layer_tip": "Detect DEM tiles covering the active Parcel or vector layer (or its selected features).",
        "radius_label": "Extra neighbor rings:",
        "radius_tip": "1 ring = show one ring of reference tiles around the required DEM tiles.",
        "query_check": "Auto-query USGS versions",
        "status_wait": "Waiting for area selection.",
        "sec2": "2. DEM Tiles / Map Status",
        "height_label": "List height:",
        "height_tip": "Adjust the height of the Section 2 tile list.",
        "max_list": "Maximize",
        "restore_list": "Restore",
        "zoom_btn": "Zoom to Grid",
        "sel_req_btn": "Required",
        "sel_miss_btn": "Missing",
        "sel_all_btn": "All",
        "sel_none_btn": "None",
        "headers": ["Get", "Tile", "Direction", "Type", "Versions", "Selected / Recommended", "Status"],
        "table_tip": "Double-click any row to zoom and highlight that tile on the map.",
        "query_btn": "Re-query USGS",
        "open_btn": "Open Product",
        "download_btn": "Download Checked",
        "clear_btn": "Clear",
        "sec3": "3. Local Cache, Download && Terrain Products",
        "cache_label": "Cache folder:",
        "change_cache": "Change",
        "refresh_local": "Refresh Local Status",
        "import_req": "Import Required DEMs",
        "import_chk": "Import Checked DEMs",
        "clean_part": "Clean Incomplete Files",
        "build_vrt": "Merge multiple tiles into seamless VRT mosaic",
        "hillshade": "Auto-generate multidirectional Hillshade (Multiply blend)",
        "clip_check": "Clip DEM:",
        "clip_buf_label": "Buf:",
        "clip_tip": "Clip imported DEM/VRT using exact polygon mask (NoData outside) or bounding box plus buffer.",
        "clip_modes": [
            ("Polygon Mask", CLIP_MODE_MASK),
            ("Bounding Box", CLIP_MODE_BBOX),
        ],
        "reproject_check": "Match Project CRS",
        "reproject_tip": "Reproject output DEM to the current QGIS project CRS (e.g. State Plane) in a single bilinear warp.",
        "elev_unit_label": "Elev:",
        "elev_unit_tip": "Keep native USGS meters or convert DEM raster elevation values to US feet (ft).",
        "elev_units": [
            ("Meters (m)", ELEV_UNIT_METERS),
            ("US Feet (ft)", ELEV_UNIT_FEET),
        ],
        "contour_check": "Contours:",
        "contour_tip": "Generate elevation contours (supports US feet and meters) directly via GDAL.",
        "slope_check": "Slope (°)",
        "slope_tip": "Generate a terrain slope raster in degrees.",
        "manual_hint": (
            "Tip: Double-click any tile row to locate it. Click Import (or enable Auto-add) to generate VRT/Clip/Hillshade/Contours."
        ),
        "local_hint": "Map colors: Green = local ready; Orange = required & missing; Blue = neighbor reference.",
        "progress_idle": "No active downloads.",
        "add_after": "Auto-import after download (applies VRT / Clip / Terrain options)",
        "cancel_dl": "Cancel Downloads",
        "sec4": "4. Selected Tile Details && Historical Versions",
        "ver_label": "Download version:",
        "ver_tip": "Switch to a specific historical LiDAR year/project for the selected tile.",
        "modes": [
            ("Auto (Prefer 1m → Fallback 10m / 30m)", MODE_AUTO),
            ("USGS 1m DEM (10km UTM Grid, xNNyNNN)", MODE_USGS_1M),
            ("USGS 10m DEM (1/3 arc-sec, 1°×1°, Nationwide)", MODE_USGS_10M),
            ("USGS 30m DEM (1 arc-sec, 1°×1°, Nationwide)", MODE_USGS_30M),
        ],
    },
    "zh": {
        "basemap_btn": "参考图层",
        "basemap_tip": "一键加载美国参考底图（Esri 卫星 / USGS 地形阴影 / Topo）或 FEMA NFHL 官方洪泛区图层。",
        "layer_esri_sat": "Esri 高清卫星底图 (Satellite)",
        "layer_usgs_relief": "USGS 3DEP 山体阴影底图",
        "layer_usgs_topo": "USGS 国家地形图 (Topo)",
        "layer_fema_nfhl": "FEMA NFHL 洪泛区 + 基准洪水位 (BFE)",
        "best_size": "最佳尺寸",
        "best_size_tip": "恢复推荐右侧停靠宽度和区块列表高度。",
        "float_win": "浮动",
        "dock_win": "停靠",
        "float_tip": "需要更大工作区时，可临时切换为浮动窗口。",
        "support_btn": "☕ 赞赏",
        "support_tip": "如果本插件帮到了您的项目，欢迎在 Ko-fi 支持作者：https://ko-fi.com/susnzhe",
        "intro": (
            "全美 USGS 3DEP 多精度地形工具（1m 10km 网格 + 10m/30m 1°×1° 网格）。"
            "支持地址/坐标定位、点击、范围或地块检测，一键无缝 VRT 拼接、按地块裁剪、英尺/米等高线、山体阴影与坡度。"
        ),
        "sec1": "1. 区域定位 / 检测",
        "source_label": "数据精度：",
        "locate_label": "地址 / 经纬度：",
        "locate_placeholder": "例如 Scottsdale, AZ 或 33.4484, -112.0740 或 85255",
        "locate_btn": "定位",
        "pick_btn": "① 地图点击",
        "extent_btn": "② 当前屏幕",
        "layer_btn": "③ 地块/图层",
        "layer_tip": "直接按当前激活的 Parcel 地块或矢量图层范围检测所需 DEM 瓦片。",
        "radius_label": "周边参考圈数：",
        "radius_tip": "1圈=在检测到的必要 Tile 外再显示一圈参考 Tile。",
        "query_check": "自动查询 USGS 版本",
        "status_wait": "等待选择区域。",
        "sec2": "2. DEM 区块 / 地图状态",
        "height_label": "列表高度：",
        "height_tip": "只调整第 2 区区块列表的高度。",
        "max_list": "最大化",
        "restore_list": "恢复",
        "zoom_btn": "缩放到网格",
        "sel_req_btn": "选必须",
        "sel_miss_btn": "仅选缺失",
        "sel_all_btn": "全选",
        "sel_none_btn": "全不选",
        "headers": ["下载", "Tile", "方位", "类型", "版本数", "已选 / 推荐版本", "状态"],
        "table_tip": "双击表格任意一行可直接缩放并高亮定位到地图上对应瓦片。",
        "query_btn": "重新查询 USGS",
        "open_btn": "打开产品页",
        "download_btn": "下载勾选 DEM",
        "clear_btn": "清除",
        "sec3": "3. 本地缓存 / 下载 / 地形衍生产品",
        "cache_label": "固定目录：",
        "change_cache": "更改",
        "refresh_local": "刷新本地状态",
        "import_req": "一键导入所需 DEM",
        "import_chk": "导入勾选本地 DEM",
        "clean_part": "清理未完成文件",
        "build_vrt": "多瓦片自动无缝拼接为单图层 (VRT)",
        "hillshade": "自动生成多方向山体阴影 (Multiply 叠加)",
        "clip_check": "裁剪 DEM：",
        "clip_buf_label": "外扩：",
        "clip_tip": "按目标地块/流域图层的精确多边形掩膜（外部设 NoData）或外包框裁剪 DEM。",
        "clip_modes": [
            ("多边形掩膜", CLIP_MODE_MASK),
            ("矩形外包框", CLIP_MODE_BBOX),
        ],
        "reproject_check": "对齐项目坐标系",
        "reproject_tip": "导出时自动将 DEM 重投影到当前 QGIS 工程坐标系（如 State Plane），双线性重采样。",
        "elev_unit_label": "高程：",
        "elev_unit_tip": "保持 USGS 原始米制，或将栅格像元高程转换为美国工程常用英尺 (ft)。",
        "elev_units": [
            ("米 (m)", ELEV_UNIT_METERS),
            ("英尺 (ft)", ELEV_UNIT_FEET),
        ],
        "contour_check": "生成等高线：",
        "contour_tip": "直接通过 GDAL 生成等高线矢量图层，支持美国工程常用英尺 (ft) 与米 (m)。",
        "slope_check": "坡度图 (°)",
        "slope_tip": "自动生成地形坡度栅格图层（单位：度）。",
        "manual_hint": (
            "提示：双击瓦片行可地图定位；点击导入（或勾选下载后自动导入）将自动应用 VRT / 裁剪 / 山体阴影 / 等高线。"
        ),
        "local_hint": "地图颜色：绿色=本地已下载；橙色=必须但未下载；蓝色=周边参考。",
        "progress_idle": "尚未开始下载。",
        "add_after": "下载完成后自动导入 QGIS（应用 VRT / 裁剪 / 地形选项）",
        "cancel_dl": "取消全部下载",
        "sec4": "4. 选中瓦片详情与历史年份切换",
        "ver_label": "指定下载版本：",
        "ver_tip": "可为当前选中瓦片手动切换不同年份的历史 USGS LiDAR 版本进行下载。",
        "modes": [
            ("自动（优先 1m → 无覆盖自动回退 10m / 30m）", MODE_AUTO),
            ("USGS 1m DEM（10km UTM 网格，xNNyNNN）", MODE_USGS_1M),
            ("USGS 10m DEM（1/3 arc-sec，1°×1° 网格，全美无缝）", MODE_USGS_10M),
            ("USGS 30m DEM（1 arc-sec，1°×1° 网格，大范围分析）", MODE_USGS_30M),
        ],
    },
    "es": {
        "basemap_btn": "Capas",
        "basemap_tip": "Añadir mapas base de EE. UU. (Esri, USGS Relieve/Topo) o Zonas de Inundación FEMA NFHL.",
        "layer_esri_sat": "Esri World Imagery (Satélite)",
        "layer_usgs_relief": "USGS 3DEP Relieve Sombreado",
        "layer_usgs_topo": "USGS National Map Topo",
        "layer_fema_nfhl": "FEMA NFHL Zonas de Inundación + BFE",
        "best_size": "Tamaño",
        "best_size_tip": "Restaurar el ancho del panel y la altura de la lista recomendados.",
        "float_win": "Flotar",
        "dock_win": "Acoplar",
        "float_tip": "Cambiar a ventana flotante para obtener más espacio.",
        "support_btn": "☕ Apoyar",
        "support_tip": "Apoyar el desarrollo en Ko-fi: https://ko-fi.com/susnzhe",
        "intro": (
            "Herramienta nacional USGS 3DEP (1m UTM 10km + 10m/30m 1°×1°). "
            "Ubique por dirección, coordenadas, clic, extensión o parcela; importe con VRT, recorte, curvas (ft/m), sombreado y pendiente."
        ),
        "sec1": "1. Detección de Área y Resolución",
        "source_label": "Resolución:",
        "locate_label": "Dirección / Lat,Lon:",
        "locate_placeholder": "ej. Scottsdale, AZ  o  33.4484, -112.0740  o  85255",
        "locate_btn": "Ubicar",
        "pick_btn": "① Punto",
        "extent_btn": "② Extensión",
        "layer_btn": "③ Parcela/Capa",
        "layer_tip": "Detectar celdas DEM que cubren la capa de parcela o vectorial activa.",
        "radius_label": "Anillos vecinos:",
        "radius_tip": "1 anillo = mostrar un anillo de referencia alrededor de las celdas requeridas.",
        "query_check": "Consultar versiones USGS automáticamente",
        "status_wait": "Esperando selección de área.",
        "sec2": "2. Celdas DEM / Estado del Mapa",
        "height_label": "Altura:",
        "height_tip": "Ajustar la altura de la tabla de celdas DEM.",
        "max_list": "Maximizar",
        "restore_list": "Restaurar",
        "zoom_btn": "Zoom cuadrícula",
        "sel_req_btn": "Requeridos",
        "sel_miss_btn": "Faltantes",
        "sel_all_btn": "Todos",
        "sel_none_btn": "Ninguno",
        "headers": ["Bajar", "Tile", "Dirección", "Tipo", "Versiones", "Seleccionado / Recomendado", "Estado"],
        "table_tip": "Haga doble clic en cualquier fila para hacer zoom y resaltar esa celda en el mapa.",
        "query_btn": "Reconsultar",
        "open_btn": "Abrir producto",
        "download_btn": "Descargar marcados",
        "clear_btn": "Limpiar",
        "sec3": "3. Caché Local, Descarga y Productos de Terreno",
        "cache_label": "Carpeta caché:",
        "change_cache": "Cambiar",
        "refresh_local": "Actualizar estado local",
        "import_req": "Importar DEM requeridos",
        "import_chk": "Importar DEM marcados",
        "clean_part": "Limpiar incompletos",
        "build_vrt": "Unir múltiples celdas en mosaico VRT continuo",
        "hillshade": "Generar sombreado multidireccional (modo Multiplicar)",
        "clip_check": "Recortar:",
        "clip_buf_label": "Buf:",
        "clip_tip": "Recortar el DEM/VRT con máscara poligonal exacta (NoData exterior) o caja delimitadora + buffer.",
        "clip_modes": [
            ("Máscara Polígono", CLIP_MODE_MASK),
            ("Caja (BBox)", CLIP_MODE_BBOX),
        ],
        "reproject_check": "Usar SRC del proyecto",
        "reproject_tip": "Reproyectar el DEM al SRC actual del proyecto QGIS (ej. State Plane) con remuestreo bilineal.",
        "elev_unit_label": "Elev:",
        "elev_unit_tip": "Mantener metros nativos de USGS o convertir los valores de elevación del ráster a pies (ft).",
        "elev_units": [
            ("Metros (m)", ELEV_UNIT_METERS),
            ("Pies (ft)", ELEV_UNIT_FEET),
        ],
        "contour_check": "Curvas de nivel:",
        "contour_tip": "Generar curvas de nivel en pies (ft) o metros (m) mediante GDAL.",
        "slope_check": "Pendiente (°)",
        "slope_tip": "Generar capa ráster de pendiente en grados.",
        "manual_hint": (
            "Consejo: Doble clic en una fila para ubicarla. Importar aplica VRT, recorte, sombreado y curvas."
        ),
        "local_hint": "Colores: Verde = local listo; Naranja = requerido sin descargar; Azul = vecino.",
        "progress_idle": "Sin descargas activas.",
        "add_after": "Auto-importar al finalizar (aplica VRT / Recorte / Terreno)",
        "cancel_dl": "Cancelar descargas",
        "sec4": "4. Detalles de Celda y Versiones Históricas",
        "ver_label": "Versión a descargar:",
        "ver_tip": "Seleccione un año/proyecto LiDAR específico para la celda seleccionada.",
        "modes": [
            ("Auto (Preferir 1m → Respaldo 10m / 30m)", MODE_AUTO),
            ("USGS 1m DEM (Cuadrícula UTM 10km, xNNyNNN)", MODE_USGS_1M),
            ("USGS 10m DEM (1/3 arc-sec, 1°×1°, Todo EE. UU.)", MODE_USGS_10M),
            ("USGS 30m DEM (1 arc-sec, 1°×1°, Todo EE. UU.)", MODE_USGS_30M),
        ],
    },
    "fr": {
        "basemap_btn": "Couches",
        "basemap_tip": "Ajouter des fonds de carte US (Esri, USGS Relief/Topo) ou les zones inondables FEMA NFHL.",
        "layer_esri_sat": "Esri World Imagery (Satellite)",
        "layer_usgs_relief": "USGS 3DEP Relief Ombré",
        "layer_usgs_topo": "USGS National Map Topo",
        "layer_fema_nfhl": "FEMA NFHL Zones Inondables + BFE",
        "best_size": "Taille",
        "best_size_tip": "Restaurer la largeur du panneau et la hauteur de liste recommandées.",
        "float_win": "Flotter",
        "dock_win": "Ancrer",
        "float_tip": "Basculer en fenêtre flottante pour un espace de travail plus grand.",
        "support_btn": "☕ Soutenir",
        "support_tip": "Soutenir le développement sur Ko-fi : https://ko-fi.com/susnzhe",
        "intro": (
            "Outil national USGS 3DEP (1m UTM 10km + 10m/30m 1°×1°). "
            "Localisez par adresse, coordonnées, clic, emprise ou parcelle ; importez avec VRT, découpe, courbes (ft/m), ombrage et pente."
        ),
        "sec1": "1. Détection de Zone et Résolution",
        "source_label": "Résolution :",
        "locate_label": "Adresse / Lat,Lon :",
        "locate_placeholder": "ex. Scottsdale, AZ  ou  33.4484, -112.0740  ou  85255",
        "locate_btn": "Localiser",
        "pick_btn": "① Point",
        "extent_btn": "② Emprise",
        "layer_btn": "③ Parcelle/Couche",
        "layer_tip": "Détecter les dalles DEM couvrant la couche de parcelle ou vectorielle active.",
        "radius_label": "Anneaux voisins :",
        "radius_tip": "1 anneau = afficher un anneau de référence autour des dalles requises.",
        "query_check": "Requête auto des versions USGS",
        "status_wait": "En attente de sélection de zone.",
        "sec2": "2. Dalles DEM / État de la Carte",
        "height_label": "Hauteur :",
        "height_tip": "Ajuster la hauteur de la liste des dalles.",
        "max_list": "Maximiser",
        "restore_list": "Restaurer",
        "zoom_btn": "Zoom grille",
        "sel_req_btn": "Requis",
        "sel_miss_btn": "Manquants",
        "sel_all_btn": "Tout",
        "sel_none_btn": "Aucun",
        "headers": ["Téléch.", "Dalle", "Direction", "Type", "Versions", "Sélectionné / Recommandé", "État"],
        "table_tip": "Double-cliquez sur une ligne pour zoomer et surligner la dalle sur la carte.",
        "query_btn": "Relancer USGS",
        "open_btn": "Ouvrir produit",
        "download_btn": "Télécharger cochés",
        "clear_btn": "Effacer",
        "sec3": "3. Cache Local, Téléchargement et Produits Terrain",
        "cache_label": "Dossier cache :",
        "change_cache": "Changer",
        "refresh_local": "Actualiser état local",
        "import_req": "Importer DEM requis",
        "import_chk": "Importer DEM cochés",
        "clean_part": "Nettoyer fichiers incomplets",
        "build_vrt": "Fusionner plusieurs dalles en mosaïque VRT continue",
        "hillshade": "Générer un ombrage multidirectionnel (mode Produit)",
        "clip_check": "Découper :",
        "clip_buf_label": "Tamp. :",
        "clip_tip": "Découper le MNT/VRT par masque polygonal exact (NoData externe) ou emprise + tampon.",
        "clip_modes": [
            ("Masque Polygone", CLIP_MODE_MASK),
            ("Emprise (BBox)", CLIP_MODE_BBOX),
        ],
        "reproject_check": "Aligner SCR projet",
        "reproject_tip": "Reprojeter le MNT vers le SCR actuel du projet QGIS (ex. State Plane) par interpolation bilinéaire.",
        "elev_unit_label": "Alti :",
        "elev_unit_tip": "Conserver les mètres USGS natifs ou convertir les altitudes du raster en pieds US (ft).",
        "elev_units": [
            ("Mètres (m)", ELEV_UNIT_METERS),
            ("Pieds (ft)", ELEV_UNIT_FEET),
        ],
        "contour_check": "Courbes :",
        "contour_tip": "Générer des courbes de niveau en pieds (ft) ou mètres (m) via GDAL.",
        "slope_check": "Pente (°)",
        "slope_tip": "Générer un raster de pente en degrés.",
        "manual_hint": (
            "Astuce : Double-cliquez sur une dalle pour la centrer. Importer applique VRT, découpe, ombrage et courbes."
        ),
        "local_hint": "Couleurs : Vert = prêt en local ; Orange = requis manquant ; Bleu = voisin.",
        "progress_idle": "Aucun téléchargement actif.",
        "add_after": "Importer auto après téléchargement (VRT / Découpe / Terrain)",
        "cancel_dl": "Annuler téléchargements",
        "sec4": "4. Détails de la Dalle et Versions Historiques",
        "ver_label": "Version à télécharger :",
        "ver_tip": "Sélectionner une année ou un projet LiDAR spécifique pour la dalle choisie.",
        "modes": [
            ("Auto (Préférer 1m → Repli 10m / 30m)", MODE_AUTO),
            ("USGS 1m DEM (Grille UTM 10km, xNNyNNN)", MODE_USGS_1M),
            ("USGS 10m DEM (1/3 arc-sec, 1°×1°, États-Unis)", MODE_USGS_10M),
            ("USGS 30m DEM (1 arc-sec, 1°×1°, États-Unis)", MODE_USGS_30M),
        ],
    },
}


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
        self.lang_combo.setFixedWidth(98)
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
