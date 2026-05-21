from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QIcon,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from boundary_cleaner.qt_images import pil_to_qimage


AI_MODELS = ("silueta", "u2net", "isnet-general-use", "isnet-anime")
PREVIEW_MAX_DIMENSION = 1800
SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class ImageCanvas(QWidget):
    colorPicked = Signal(object)
    panDragged = Signal(int, int)
    zoomChangedByWheel = Signal(int)

    def __init__(self, placeholder: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image = None
        self._zoom = 1.0
        self._background = "checker"
        self._pick_mode = False
        self._panning = False
        self._pan_last = QPointF()
        self._placeholder = placeholder
        self._padding = 12
        self._checker_brush = self._build_checker_brush()
        self.setMinimumSize(QSize(360, 260))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_image(self, image) -> None:
        self._image = image
        self._set_idle_cursor()
        self._update_size()
        self.update()

    def set_zoom(self, percent: int) -> None:
        self._zoom = max(0.25, min(4.0, percent / 100.0))
        self._update_size()
        self.update()

    def set_background(self, background: str) -> None:
        self._background = background
        self.update()

    def set_pick_mode(self, enabled: bool) -> None:
        self._pick_mode = enabled
        self._set_idle_cursor()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor("#f7f8fa"))

        if self._image is None or self._image.isNull():
            painter.setPen(QColor("#6b7280"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._placeholder)
            return

        target = self._target_rect()
        self._paint_preview_background(painter, target)
        painter.drawImage(target, self._image)

        painter.setPen(QPen(QColor("#c9ced6"), 1))
        painter.drawRect(target.adjusted(0, 0, -1, -1))
        if self._pick_mode:
            painter.setPen(QPen(QColor("#2563eb"), 2))
            painter.drawRect(target.adjusted(1, 1, -2, -2))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._image is None or self._image.isNull():
            return
        if self._pick_mode:
            image_point = self._map_to_image(event.position())
            if image_point is None:
                return
            x, y = image_point
            color = QColor(self._image.pixel(x, y))
            self.set_pick_mode(False)
            self.colorPicked.emit((color.red(), color.green(), color.blue()))
            return

        if event.button() == Qt.MouseButton.LeftButton and self._target_rect().contains(event.position().toPoint()):
            self._panning = True
            self._pan_last = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self._panning:
            return
        delta = event.position() - self._pan_last
        self._pan_last = event.position()
        self.panDragged.emit(int(round(delta.x())), int(round(delta.y())))
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._panning and event.button() == Qt.MouseButton.LeftButton:
            self._panning = False
            self._set_idle_cursor()
            event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
            and self._image is not None
            and not self._image.isNull()
        ):
            delta = event.angleDelta().y() or event.pixelDelta().y()
            if delta == 0:
                event.accept()
                return
            step = 10 if delta > 0 else -10
            next_zoom = max(25, min(400, int(round(self._zoom * 100)) + step))
            self.zoomChangedByWheel.emit(next_zoom)
            event.accept()
            return
        super().wheelEvent(event)

    def _set_idle_cursor(self) -> None:
        if self._pick_mode:
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif self._image is not None and not self._image.isNull():
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def _target_rect(self) -> QRect:
        if self._image is None or self._image.isNull():
            return QRect()
        width = max(1, int(self._image.width() * self._zoom))
        height = max(1, int(self._image.height() * self._zoom))
        return QRect(self._padding, self._padding, width, height)

    def _map_to_image(self, point: QPointF) -> tuple[int, int] | None:
        target = self._target_rect()
        if not target.contains(point.toPoint()):
            return None
        x = int((point.x() - target.x()) / self._zoom)
        y = int((point.y() - target.y()) / self._zoom)
        if self._image is None:
            return None
        x = max(0, min(self._image.width() - 1, x))
        y = max(0, min(self._image.height() - 1, y))
        return x, y

    def _paint_preview_background(self, painter: QPainter, rect: QRect) -> None:
        if self._background == "white":
            painter.fillRect(rect, QColor("#ffffff"))
        elif self._background == "black":
            painter.fillRect(rect, QColor("#111111"))
        elif self._background == "green":
            painter.fillRect(rect, QColor("#18a058"))
        else:
            painter.fillRect(rect, self._checker_brush)

    def _build_checker_brush(self) -> QBrush:
        tile = QPixmap(28, 28)
        tile.fill(QColor("#ffffff"))
        painter = QPainter(tile)
        painter.fillRect(14, 0, 14, 14, QColor("#d9dee7"))
        painter.fillRect(0, 14, 14, 14, QColor("#d9dee7"))
        painter.end()
        return QBrush(tile)

    def _update_size(self) -> None:
        if self._image is None or self._image.isNull():
            self.setMinimumSize(QSize(360, 260))
            return
        width = int(self._image.width() * self._zoom) + self._padding * 2
        height = int(self._image.height() * self._zoom) + self._padding * 2
        self.setMinimumSize(QSize(max(360, width), max(260, height)))
        self.resize(self.minimumSize())


class PreviewPanel(QWidget):
    def __init__(self, title: str, placeholder: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        label = QLabel(title)
        label.setObjectName("sectionTitle")
        self.canvas = ImageCanvas(placeholder)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.canvas)
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.canvas.panDragged.connect(self.pan_by)

        layout.addWidget(label)
        layout.addWidget(self.scroll, 1)

    def set_image(self, image) -> None:
        self.canvas.set_image(image)

    def set_zoom(self, percent: int) -> None:
        self.canvas.set_zoom(percent)

    def set_background(self, background: str) -> None:
        self.canvas.set_background(background)

    def pan_by(self, dx: int, dy: int) -> None:
        self.scroll.horizontalScrollBar().setValue(self.scroll.horizontalScrollBar().value() - dx)
        self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().value() - dy)


class LabeledSlider(QWidget):
    valueChanged = Signal(int)

    def __init__(
        self,
        label: str,
        minimum: int,
        maximum: int,
        value: int,
        suffix: str = "",
        tooltip: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._suffix = suffix
        self.label = QLabel(label)
        self.value_label = QLabel()
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.slider.valueChanged.connect(self._on_value_changed)
        if tooltip:
            for widget in (self, self.label, self.value_label, self.slider):
                widget.setToolTip(tooltip)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.label)
        top.addWidget(self.value_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(top)
        layout.addWidget(self.slider)
        self._on_value_changed(value)

    def value(self) -> int:
        return self.slider.value()

    def setValue(self, value: int) -> None:  # noqa: N802
        self.slider.setValue(value)

    def _on_value_changed(self, value: int) -> None:
        self.value_label.setText(f"{value}{self._suffix}")
        self.valueChanged.emit(value)


class AiMaskWorker(QThread):
    progress = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, image, model_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image = image.copy()
        self._model_name = model_name

    def run(self) -> None:
        try:
            from boundary_cleaner.ai import configure_model_home, infer_ai_mask

            configure_model_home()
            self.progress.emit(f"{self._model_name} 모델 준비 중...")
            mask = infer_ai_mask(self._image, self._model_name)
            self.succeeded.emit(mask)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(_redact_error(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Boundary Cleaner")
        app_instance = QApplication.instance()
        app_icon = app_instance.windowIcon() if app_instance is not None else QIcon()
        if app_icon.isNull():
            icon_path = _resource_path("assets/app_icon.ico")
            if icon_path.exists():
                app_icon = QIcon(str(icon_path))
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self.resize(1280, 820)
        self.setAcceptDrops(True)

        self.current_path: Path | None = None
        self.current_image = None
        self.preview_image = None
        self.preview_scale = 1.0
        self.current_hash: str | None = None
        self.base_mask = None
        self.preview_base_mask = None
        self.result_image = None
        self.selected_color = (255, 255, 255)
        self.mask_cache: dict[tuple[str, str], object] = {}
        self.color_distance_cache: dict[tuple[str, tuple[int, int, int], str], object] = {}
        self.worker: AiMaskWorker | None = None

        self.setting_timer = QTimer(self)
        self.setting_timer.setSingleShot(True)
        self.setting_timer.setInterval(110)
        self.setting_timer.timeout.connect(self.apply_current_settings)

        self._build_ui()
        self._connect_signals()
        self.update_control_state()
        self.statusBar().showMessage("준비됨")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if self._first_supported_drop_path(event) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        path = self._first_supported_drop_path(event)
        if path is not None:
            event.acceptProposedAction()
            self.load_image(path)

    def open_image(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "이미지 열기",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
        )
        if filename:
            self.load_image(Path(filename))

    def load_image(self, path: Path) -> None:
        try:
            from PIL import Image
            from boundary_cleaner.processing import image_hash, resized_image_for_preview, sample_corner_color

            image = Image.open(path).convert("RGBA")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "열기 실패", f"이미지를 열 수 없습니다.\n{_redact_error(exc)}")
            return

        self.current_path = path
        self.current_image = image
        self.preview_image, self.preview_scale = resized_image_for_preview(image, PREVIEW_MAX_DIMENSION)
        self.current_hash = image_hash(image)
        self.base_mask = None
        self.preview_base_mask = None
        self.result_image = None
        self.color_distance_cache.clear()
        self.selected_color = sample_corner_color(image)
        self.original_panel.set_image(pil_to_qimage(self.preview_image))
        self.result_panel.set_image(None)
        self.update_color_swatch()
        self.save_button.setEnabled(False)
        self.statusBar().showMessage(f"열림: {path.name}")

        if self.is_color_mode():
            self.process_color_mode()
        else:
            self.statusBar().showMessage(f"열림: {path.name} · 배경 제거를 실행하세요")

    def process_current(self) -> None:
        if self.current_image is None:
            self.statusBar().showMessage("먼저 이미지를 열어주세요")
            return
        if self.is_color_mode():
            self.process_color_mode()
        else:
            self.process_ai_mode()

    def save_result(self) -> None:
        if self.current_image is None or self.result_image is None:
            self.statusBar().showMessage("저장할 결과가 없습니다")
            return
        from boundary_cleaner.processing import save_rgba_png, suggest_output_path

        default_path = suggest_output_path(self.current_path) if self.current_path else Path("transparent.png")
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "PNG 저장",
            str(default_path),
            "PNG Image (*.png)",
        )
        if not filename:
            return
        try:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            self.statusBar().showMessage("원본 해상도로 렌더링 중...")
            QApplication.processEvents()
            full_result = self.render_full_result()
            saved = save_rgba_png(full_result, filename)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "저장 실패", f"PNG를 저장할 수 없습니다.\n{_redact_error(exc)}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.statusBar().showMessage(f"저장 완료: {saved.name}")

    def choose_color(self) -> None:
        color = QColorDialog.getColor(QColor(*self.selected_color), self, "배경 색 선택")
        if color.isValid():
            self.selected_color = (color.red(), color.green(), color.blue())
            self.color_distance_cache.clear()
            self.update_color_swatch()
            self.mode_combo.setCurrentIndex(1)
            self.schedule_settings_apply()

    def enable_color_picker(self) -> None:
        if self.current_image is None:
            self.statusBar().showMessage("먼저 이미지를 열어주세요")
            return
        self.mode_combo.setCurrentIndex(1)
        self.original_panel.canvas.set_pick_mode(True)
        self.statusBar().showMessage("원본 이미지에서 배경 색을 클릭하세요")

    def on_color_picked(self, rgb: object) -> None:
        self.selected_color = tuple(int(v) for v in rgb)  # type: ignore[arg-type]
        self.color_distance_cache.clear()
        self.update_color_swatch()
        self.schedule_settings_apply()
        self.statusBar().showMessage(f"선택 색상: RGB {self.selected_color[0]}, {self.selected_color[1]}, {self.selected_color[2]}")

    def on_mode_changed(self) -> None:
        self.base_mask = None
        self.preview_base_mask = None
        self.result_image = None
        self.result_panel.set_image(None)
        self.save_button.setEnabled(False)
        self.update_control_state()
        if self.current_image is not None and self.is_color_mode():
            self.process_color_mode()
        elif self.current_image is not None:
            self.statusBar().showMessage("AI 모드 · 배경 제거를 실행하세요")

    def on_model_changed(self) -> None:
        self.base_mask = None
        self.preview_base_mask = None
        self.result_image = None
        self.result_panel.set_image(None)
        self.save_button.setEnabled(False)
        if self.current_image is not None and not self.is_color_mode():
            key = self.current_cache_key()
            if key in self.mask_cache:
                self.base_mask = self.mask_cache[key]
                self.preview_base_mask = self.mask_for_preview(self.base_mask)
                self.apply_current_settings()
                self.statusBar().showMessage("캐시된 AI 마스크 적용")
            else:
                self.statusBar().showMessage("모델 변경됨 · 배경 제거를 다시 실행하세요")

    def schedule_settings_apply(self, *_args) -> None:
        if self.current_image is not None:
            self.setting_timer.start()

    def apply_current_settings(self) -> None:
        if self.current_image is None:
            return
        if self.is_color_mode():
            self.process_color_mode()
            return
        if self.base_mask is not None:
            self.apply_mask_preview()

    def process_color_mode(self) -> None:
        if self.preview_image is None or self.current_hash is None:
            return
        from boundary_cleaner.processing import color_mask_from_distance

        distance = self.preview_color_distance()
        self.preview_base_mask = color_mask_from_distance(distance, self.color_settings())
        self.base_mask = None
        self.apply_mask_preview(spill_background=self.selected_color)
        self.statusBar().showMessage("단색 배경 제거 미리보기 완료")

    def process_ai_mode(self) -> None:
        if self.current_image is None or self.current_hash is None:
            return
        key = self.current_cache_key()
        if key in self.mask_cache:
            self.base_mask = self.mask_cache[key]
            self.preview_base_mask = self.mask_for_preview(self.base_mask)
            self.apply_mask_preview()
            self.statusBar().showMessage("캐시된 AI 마스크 적용")
            return
        if self.worker is not None and self.worker.isRunning():
            self.statusBar().showMessage("AI 처리 중입니다")
            return

        model = self.model_combo.currentText()
        self.set_busy(True)
        self.worker = AiMaskWorker(self.current_image, model, self)
        self.worker.progress.connect(self.statusBar().showMessage)
        self.worker.succeeded.connect(self.on_ai_succeeded)
        self.worker.failed.connect(self.on_ai_failed)
        self.worker.finished.connect(lambda: self.set_busy(False))
        self.worker.start()

    def on_ai_succeeded(self, mask: object) -> None:
        if self.current_hash is None:
            return
        import numpy as np

        typed_mask = np.asarray(mask, dtype=np.uint8)
        self.mask_cache[self.current_cache_key()] = typed_mask
        self.base_mask = typed_mask
        self.preview_base_mask = self.mask_for_preview(typed_mask)
        self.apply_mask_preview()
        self.statusBar().showMessage("AI 배경 제거 미리보기 완료")

    def on_ai_failed(self, message: str) -> None:
        self.base_mask = None
        self.result_image = None
        self.result_panel.set_image(None)
        self.save_button.setEnabled(False)
        QMessageBox.warning(
            self,
            "AI 처리 실패",
            f"AI 모델 실행에 실패했습니다.\n{message}\n\n단색 배경 제거 모드는 계속 사용할 수 있습니다.",
        )
        self.statusBar().showMessage("AI 처리 실패")

    def apply_mask_preview(self, spill_background: tuple[int, int, int] | None = None) -> None:
        if self.preview_image is None:
            return
        from boundary_cleaner.processing import apply_mask_to_image

        preview_mask = self.preview_base_mask
        if preview_mask is None and self.base_mask is not None:
            preview_mask = self.mask_for_preview(self.base_mask)
            self.preview_base_mask = preview_mask
        if preview_mask is None:
            return
        self.result_image = apply_mask_to_image(
            self.preview_image,
            preview_mask,
            self.edge_settings(),
            spill_background=spill_background,
        )
        self.result_panel.set_image(pil_to_qimage(self.result_image))
        self.save_button.setEnabled(True)

    def render_full_result(self) -> Image.Image:
        if self.current_image is None:
            raise RuntimeError("No image is loaded.")
        from boundary_cleaner.processing import apply_mask_to_image, compute_color_mask

        if self.is_color_mode():
            full_mask = compute_color_mask(self.current_image, self.selected_color, self.color_settings())
            spill_background = self.selected_color
        else:
            if self.base_mask is None:
                raise RuntimeError("No AI mask is available.")
            full_mask = self.base_mask
            spill_background = None
        return apply_mask_to_image(
            self.current_image,
            full_mask,
            self.edge_settings(),
            spill_background=spill_background,
        )

    def preview_color_distance(self) -> np.ndarray:
        if self.preview_image is None or self.current_hash is None:
            raise RuntimeError("No preview image is loaded.")
        from boundary_cleaner.processing import compute_color_distance

        key = (self.current_hash, self.selected_color, "preview")
        if key not in self.color_distance_cache:
            self.color_distance_cache[key] = compute_color_distance(self.preview_image, self.selected_color)
        return self.color_distance_cache[key]

    def mask_for_preview(self, mask):
        if self.preview_image is None:
            return mask.copy()
        from boundary_cleaner.processing import resize_mask

        return resize_mask(mask, self.preview_image.size)

    def current_cache_key(self) -> tuple[str, str]:
        return (self.current_hash or "", self.model_combo.currentText())

    def is_color_mode(self) -> bool:
        return self.mode_combo.currentIndex() == 1

    def color_settings(self) -> ColorRemovalSettings:
        from boundary_cleaner.processing import ColorRemovalSettings

        return ColorRemovalSettings(
            tolerance=self.tolerance_slider.value(),
            softness=self.softness_slider.value(),
        )

    def edge_settings(self) -> EdgeSettings:
        from boundary_cleaner.processing import EdgeSettings

        return EdgeSettings(
            threshold=self.threshold_slider.value(),
            feather=self.feather_slider.value(),
            expand_contract=self.expand_slider.value(),
            cleanup=self.cleanup_slider.value(),
            spill_reduction=self.spill_slider.value(),
        )

    def update_color_swatch(self) -> None:
        r, g, b = self.selected_color
        self.color_button.setText(f"RGB {r}, {g}, {b}")
        self.color_button.setStyleSheet(
            f"QPushButton {{ background-color: rgb({r}, {g}, {b}); color: {_contrast_text(r, g, b)}; }}"
        )

    def update_control_state(self) -> None:
        color_mode = self.is_color_mode()
        self.model_combo.setEnabled(not color_mode)
        self.color_button.setEnabled(color_mode)
        self.pick_button.setEnabled(color_mode)
        self.tolerance_slider.setEnabled(color_mode)
        self.softness_slider.setEnabled(color_mode)

    def set_busy(self, busy: bool) -> None:
        self.process_button.setEnabled(not busy)
        self.open_button.setEnabled(not busy)
        self.mode_combo.setEnabled(not busy)
        self.model_combo.setEnabled(not busy and not self.is_color_mode())
        self.save_button.setEnabled((not busy) and self.result_image is not None)
        if not busy:
            self.update_control_state()

    def update_background(self) -> None:
        mapping = {
            "체커보드": "checker",
            "흰색": "white",
            "검정": "black",
            "초록": "green",
        }
        background = mapping.get(self.background_combo.currentText(), "checker")
        self.original_panel.set_background(background)
        self.result_panel.set_background(background)

    def update_zoom(self, value: int) -> None:
        self.original_panel.set_zoom(value)
        self.result_panel.set_zoom(value)

    def _build_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)
        self.setCentralWidget(central)

        self.original_panel = PreviewPanel("원본", "이미지를 열거나 드래그하세요")
        self.result_panel = PreviewPanel("결과", "처리 결과가 표시됩니다")
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.original_panel)
        splitter.addWidget(self.result_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

        controls = QWidget()
        controls.setObjectName("controls")
        controls.setFixedWidth(330)
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(12)
        root.addWidget(controls)

        self.open_button = QPushButton("열기")
        self.process_button = QPushButton("배경 제거")
        self.save_button = QPushButton("PNG 저장")
        self.save_button.setEnabled(False)
        button_row = QHBoxLayout()
        button_row.addWidget(self.open_button)
        button_row.addWidget(self.process_button)
        button_row.addWidget(self.save_button)
        controls_layout.addLayout(button_row)

        mode_box = QGroupBox("처리")
        mode_layout = QGridLayout(mode_box)
        mode_layout.setColumnStretch(1, 1)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["AI 배경 제거", "단색 배경 제거"])
        self.model_combo = QComboBox()
        self.model_combo.addItems(list(AI_MODELS))
        mode_layout.addWidget(QLabel("모드"), 0, 0)
        mode_layout.addWidget(self.mode_combo, 0, 1)
        mode_layout.addWidget(QLabel("AI 모델"), 1, 0)
        mode_layout.addWidget(self.model_combo, 1, 1)
        controls_layout.addWidget(mode_box)

        color_box = QGroupBox("단색 배경")
        color_layout = QVBoxLayout(color_box)
        self.color_button = QPushButton()
        self.pick_button = QPushButton("스포이드")
        color_row = QHBoxLayout()
        color_row.addWidget(self.color_button, 1)
        color_row.addWidget(self.pick_button)
        color_layout.addLayout(color_row)
        self.tolerance_slider = LabeledSlider("Tolerance", 0, 140, 18)
        self.softness_slider = LabeledSlider("Softness", 0, 140, 25)
        color_layout.addWidget(self.tolerance_slider)
        color_layout.addWidget(self.softness_slider)
        controls_layout.addWidget(color_box)

        edge_box = QGroupBox("경계 보정")
        edge_box.setToolTip("각 항목에 마우스를 올리면 경계 보정 효과를 볼 수 있습니다.")
        edge_layout = QVBoxLayout(edge_box)
        self.threshold_slider = LabeledSlider(
            "Threshold",
            0,
            254,
            8,
            tooltip="약하게 남은 반투명 배경을 잘라냅니다. 값이 높을수록 흐린 잔여 배경이 더 투명해지지만, 얇은 피사체 가장자리도 같이 사라질 수 있습니다.",
        )
        self.feather_slider = LabeledSlider(
            "Feather",
            0,
            30,
            2,
            " px",
            tooltip="마스크 경계를 부드럽게 흐립니다. 거친 계단 현상을 줄이는 데 좋지만, 너무 높이면 피사체 윤곽이 흐릿해집니다.",
        )
        self.expand_slider = LabeledSlider(
            "Expand",
            -20,
            20,
            0,
            " px",
            tooltip="마스크를 키우거나 줄입니다. 양수는 피사체 영역을 바깥으로 넓히고, 음수는 배경 테두리를 줄이기 위해 안쪽으로 깎습니다.",
        )
        self.cleanup_slider = LabeledSlider(
            "Cleanup",
            0,
            8,
            1,
            tooltip="작은 구멍, 점 노이즈, 울퉁불퉁한 마스크를 정리합니다. 높이면 매끈해지지만 작은 디테일이 줄어들 수 있습니다.",
        )
        self.spill_slider = LabeledSlider(
            "Spill",
            0,
            100,
            25,
            "%",
            tooltip="배경색이 피사체 가장자리에 묻은 색 번짐을 줄입니다. 흰 배경의 흰 테두리나 초록 배경의 색 번짐을 줄일 때 사용합니다.",
        )
        for slider in (
            self.threshold_slider,
            self.feather_slider,
            self.expand_slider,
            self.cleanup_slider,
            self.spill_slider,
        ):
            edge_layout.addWidget(slider)
        controls_layout.addWidget(edge_box)

        view_box = QGroupBox("보기")
        view_layout = QGridLayout(view_box)
        self.background_combo = QComboBox()
        self.background_combo.addItems(["체커보드", "흰색", "검정", "초록"])
        self.zoom_slider = LabeledSlider("Zoom", 25, 400, 100, "%")
        view_layout.addWidget(QLabel("배경"), 0, 0)
        view_layout.addWidget(self.background_combo, 0, 1)
        view_layout.addWidget(self.zoom_slider, 1, 0, 1, 2)
        controls_layout.addWidget(view_box)
        controls_layout.addStretch(1)

        self.setStatusBar(QStatusBar())
        self.update_color_swatch()
        self.update_background()

    def _connect_signals(self) -> None:
        self.open_button.clicked.connect(self.open_image)
        self.process_button.clicked.connect(self.process_current)
        self.save_button.clicked.connect(self.save_result)
        self.color_button.clicked.connect(self.choose_color)
        self.pick_button.clicked.connect(self.enable_color_picker)
        self.original_panel.canvas.colorPicked.connect(self.on_color_picked)
        self.original_panel.canvas.zoomChangedByWheel.connect(self.set_zoom_from_wheel)
        self.result_panel.canvas.zoomChangedByWheel.connect(self.set_zoom_from_wheel)
        self.mode_combo.currentIndexChanged.connect(self.on_mode_changed)
        self.model_combo.currentIndexChanged.connect(self.on_model_changed)
        self.background_combo.currentTextChanged.connect(self.update_background)
        self.zoom_slider.valueChanged.connect(self.update_zoom)
        for slider in (
            self.tolerance_slider,
            self.softness_slider,
            self.threshold_slider,
            self.feather_slider,
            self.expand_slider,
            self.cleanup_slider,
            self.spill_slider,
        ):
            slider.valueChanged.connect(self.schedule_settings_apply)

    def set_zoom_from_wheel(self, value: int) -> None:
        self.zoom_slider.setValue(value)
        self.statusBar().showMessage(f"Zoom {value}%")

    def _first_supported_drop_path(self, event: QDragEnterEvent | QDropEvent) -> Path | None:
        mime = event.mimeData()
        if not mime.hasUrls():
            return None
        for url in mime.urls():
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                return path
        return None


def _contrast_text(r: int, g: int, b: int) -> str:
    luminance = (0.299 * r + 0.587 * g + 0.114 * b)
    return "#111111" if luminance > 150 else "#ffffff"


def _redact_error(exc: Exception) -> str:
    message = f"{type(exc).__name__}: {exc}"
    home = os.environ.get("USERPROFILE")
    user_prefix = "C:" + "\\" + "Users" + "\\"
    if home:
        message = message.replace(home, user_prefix + "[USER]")
    pattern = re.escape(user_prefix) + r"[^\\\s]+"
    message = re.sub(pattern, user_prefix + "[USER]", message)
    return message[:500]


def _apply_style(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(
        """
        QMainWindow, QWidget {
            background: #f4f6f8;
            color: #17202a;
            font-size: 10pt;
        }
        #controls {
            background: #f4f6f8;
        }
        QGroupBox {
            background: #ffffff;
            border: 1px solid #d8dde6;
            border-radius: 6px;
            margin-top: 14px;
            padding: 12px 10px 10px 10px;
            font-weight: 600;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 4px;
        }
        QPushButton {
            background: #ffffff;
            border: 1px solid #c7ced9;
            border-radius: 5px;
            padding: 7px 10px;
        }
        QPushButton:hover {
            border-color: #7b8da8;
            background: #f8fafc;
        }
        QPushButton:disabled {
            color: #98a1ad;
            background: #eceff3;
        }
        QComboBox {
            background: #ffffff;
            border: 1px solid #c7ced9;
            border-radius: 5px;
            padding: 5px 8px;
        }
        QScrollArea {
            background: #edf1f5;
            border: 1px solid #d8dde6;
            border-radius: 6px;
        }
        QLabel#sectionTitle {
            font-weight: 700;
            font-size: 11pt;
        }
        QSlider::groove:horizontal {
            height: 6px;
            border-radius: 3px;
            background: #d8dde6;
        }
        QSlider::handle:horizontal {
            background: #2563eb;
            border: 1px solid #1d4ed8;
            width: 16px;
            margin: -5px 0;
            border-radius: 8px;
        }
        QStatusBar {
            background: #ffffff;
            border-top: 1px solid #d8dde6;
        }
        """
    )


def _resource_path(relative_path: str) -> Path:
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root) / relative_path
    return Path(__file__).resolve().parents[2] / relative_path


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BoundaryCleaner.App")
    except Exception:
        pass


def main() -> int:
    if "--self-test" in sys.argv:
        return _self_test()

    _set_windows_app_id()
    app = QApplication(sys.argv)
    icon_path = _resource_path("assets/app_icon.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    _apply_style(app)
    window = MainWindow()
    window.show()

    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            window.load_image(path)

    return app.exec()


def _self_test() -> int:
    try:
        import traceback

        import numpy as np
        import onnxruntime  # noqa: F401
        from PIL import Image

        from boundary_cleaner.processing import ColorRemovalSettings, compute_color_mask, resize_mask

        image = Image.new("RGB", (8, 8), "white")
        mask = compute_color_mask(image, (255, 255, 255), ColorRemovalSettings())
        resized = resize_mask(mask, (4, 4))
        if resized.shape != (4, 4) or not np.all(resized == 0):
            return 1
    except Exception:
        log_path = Path(sys.executable).with_name("self-test-error.log")
        log_path.write_text(traceback.format_exc(), encoding="utf-8")
        return 1
    return 0
