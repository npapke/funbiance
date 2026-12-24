import sys
import traceback
from .ambiance import Ambiance
from .config_values import ConfigValues
from .config_window import ConfigWindow
from PySide6 import QtCore, QtWidgets, QtGui
import logging


class SpamFilter(logging.Filter):
    def filter(self, record):
        # Filter out the color setting spam from the hue library
        if "Setting color" in record.getMessage() and (
            record.name == "root" or record.name.startswith("hue_entertainment_pykit")
        ):
            return False
        return True


def main():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout),  # Console output
            logging.FileHandler("funbiance.log")  # File output
        ]
    ) 
    
    # Add spam filter to handlers so it also applies to propagated child loggers
    for handler in logging.getLogger().handlers:
        handler.addFilter(SpamFilter())
    logger = logging.getLogger(__name__)
    logger.info('========================================================================================')
    logger.info('Starting funbiance')
    
    app = QtWidgets.QApplication(['Funbiance'])

    def handle_exception(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        traceback.print_exception(exc_type, exc_value, exc_tb)
        logger.error("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))
        app.exit(1)

    sys.excepthook = handle_exception

    config_values = ConfigValues()
    config_window = ConfigWindow(config_values)
    config_window.show()
    ambiance = Ambiance(config_values)
    config_window.start_requested.connect(ambiance.on_start)

    def perform_stop():
        # Let any pending UI repaint (e.g. disabled Stop button) happen first.
        app.processEvents()
        ambiance.on_stop()
        app.exit(0)

    def stop_application():
        # Defer blocking cleanup so the UI can repaint before it blocks.
        QtCore.QTimer.singleShot(0, perform_stop)

    config_window.stop_requested.connect(stop_application)
    app.aboutToQuit.connect(ambiance.on_stop)
    
    exit_code = app.exec()
    logger.info("Event loop exited with code %s", exit_code)
    sys.stdout.flush()
    sys.exit(exit_code)

if __name__ == "__main__":
    main()