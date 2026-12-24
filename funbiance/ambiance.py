from PySide6.QtCore import QObject, Slot, Qt
from PySide6.QtWidgets import QApplication
import logging

from .ambiance_hue import AmbianceHue
from .ambiance_window import AmbianceWindow
from .capture_pipeline import CapturePipeline

logger = logging.getLogger(__name__)

class Ambiance(QObject):
    
    def __init__(self, configuration_values):
        self._config = configuration_values
        self.capture = None
        self.hue = None
        self.windows = []
        
    @Slot()
    def on_start(self):
        if self.capture is None:
            self.capture = CapturePipeline(self._config)
            self.capture.pipeline_active.connect(self.on_capture_active)
            self.capture.run()

            
    @Slot()
    def on_capture_active(self):
        app = QApplication.instance()
        for screen in app.screens():
            if screen != app.primaryScreen():
                logger.info(f"Avail Geometry: {screen.availableGeometry()}")
                w = AmbianceWindow(screen)
                self.capture.frame_sample.connect(w.on_next_pixmap, Qt.ConnectionType.QueuedConnection)
                self.capture.color_sample.connect(w.set_color, Qt.ConnectionType.QueuedConnection)
                self.windows.append(w)
                
        self.hue = AmbianceHue(self._config)
        self.capture.color_sample.connect(self.hue.set_color, Qt.ConnectionType.QueuedConnection)
                
    @Slot()
    def on_stop(self):
        for w in self.windows:
            w.close()
            del w
        self.windows = []
        
        if self.capture is not None:
            self.capture.terminate()
            del self.capture
            self.capture = None

        if self.hue is not None:
            self.hue.stop()
            del self.hue
            self.hue = None