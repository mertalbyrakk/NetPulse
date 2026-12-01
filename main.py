"""
NetPulse - Ağ ve Sistem Takip Uygulaması

Bu uygulama bilgisayarın işlemci, RAM ve disk kullanımını,
internet hızını, ping süresini ve paket kaybını canlı olarak gösterir.

Kullanılan kütüphaneler: PySide6, psutil, pyqtgraph, subprocess
"""

import math
import os
import platform
import re
import socket
import subprocess
import sys
from collections import deque

import psutil
import pyqtgraph as pg
from PySide6.QtCore import Qt, QThread, QTimer, Signal, QRectF
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

# ---------------------------------------------------------------------------
# Genel ayarlar
# ---------------------------------------------------------------------------
DEFAULT_HOST = "8.8.8.8"     # Varsayılan ping adresi
HISTORY_SIZE = 60            # Grafiklerde gösterilecek nokta sayısı (60 saniye)
PING_HISTORY_SIZE = 20       # Paket kaybı hesabında kullanılan son ping sayısı
PING_GAUGE_MAX = 200         # Ping göstergesinin tamamen dolduğu değer (ms)

# Renk paleti (style.qss dosyasıyla uyumlu)
COLOR_BLUE = "#2f7bff"
COLOR_TURQUOISE = "#22d3ee"
COLOR_CARD = "#111114"
COLOR_TEXT_MUTED = "#8b8b95"
COLOR_GREEN = "#34d399"
COLOR_ORANGE = "#fb923c"
COLOR_RED = "#f87171"

# Kart ikonları: Windows 10/11 ile gelen "Segoe Fluent Icons" fontundaki simgeler.
# Başka işletim sistemlerinde bu font olmadığı için basit karakterler kullanılır.
if platform.system() == "Windows":
    ICONS = {"cpu": "", "ram": "", "disk": "",
             "ping": "", "speed": "", "history": ""}
else:
    ICONS = {"cpu": "▣", "ram": "ϟ", "disk": "⛁",
             "ping": "◎", "speed": "⇅", "history": "∿"}


# ---------------------------------------------------------------------------
# Arka plan işlemi: Ping ölçümü
# ---------------------------------------------------------------------------
class PingWorker(QThread):
    """
    Ping komutu birkaç yüz milisaniye sürebilir. Bunu ana pencerede
    çalıştırırsak arayüz donar. Bu yüzden ping işlemini ayrı bir
    iş parçacığında (thread) yapıyoruz ve sonucu sinyal ile gönderiyoruz.
    """

    # Sinyal: (ping süresi ms veya -1, internet bağlı mı?)
    result_ready = Signal(float, bool)

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.running = True

    def run(self):
        while self.running:
            ping_ms = ping_host(self.host)
            internet_ok = check_internet()
            # None değerini sinyalle gönderemediğimiz için -1 kullanıyoruz
            self.result_ready.emit(ping_ms if ping_ms is not None else -1.0, internet_ok)
            # Bir sonraki ölçüme kadar 1 saniye bekle (küçük parçalarla,
            # böylece pencere kapanınca thread hızlıca durabilir)
            for _ in range(10):
                if not self.running:
                    break
                self.msleep(100)

    def stop(self):
        self.running = False


def ping_host(host):
    """
    Sistemin kendi 'ping' komutunu subprocess ile çalıştırır.
    Başarılı olursa ms cinsinden süreyi, başarısız olursa None döndürür.
    """
    if platform.system() == "Windows":
        command = ["ping", "-n", "1", "-w", "1000", host]
        # Windows'ta her ping'de siyah konsol penceresi açılmasın
        flags = subprocess.CREATE_NO_WINDOW
    else:
        command = ["ping", "-c", "1", "-W", "1", host]
        flags = 0

    try:
        output = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=3,
            creationflags=flags,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None

    text = output.stdout
    # "TTL" yazısı yoksa cevap gelmemiştir (ör. "Hedef ana bilgisayara ulaşılamıyor")
    if output.returncode != 0 or "ttl" not in text.lower():
        return None

    # Çıktıdaki "time=12ms", "süre=12ms" veya "time<1ms" kısmını bul.
    # Windows dili Türkçe de olsa İngilizce de olsa "ms" ifadesi aynıdır.
    match = re.search(r"[=<]\s*([\d.,]+)\s*ms", text)
    if match:
        return float(match.group(1).replace(",", "."))
    return None


def check_internet():
    """
    İnternet bağlantısını kontrol eder: Cloudflare DNS sunucusuna
    (1.1.1.1:53) kısa bir bağlantı açmayı dener.
    """
    try:
        with socket.create_connection(("1.1.1.1", 53), timeout=2):
            return True
    except OSError:
        return False


def is_valid_host(text):
    """Girilen adresin basitçe geçerli olup olmadığını kontrol eder."""
    if not text or text.startswith("-") or len(text) > 253:
        return False
    # Sadece harf, rakam, nokta, tire ve iki nokta (IPv6) kabul edilir
    return re.fullmatch(r"[A-Za-z0-9.:-]+", text) is not None


def get_cpu_name():
    """İşlemcinin adını bulur (Windows'ta kayıt defterinden okunur)."""
    if platform.system() == "Windows":
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                 r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            return name.strip()
        except OSError:
            pass
    return platform.processor() or "Bilinmeyen işlemci"


# ---------------------------------------------------------------------------
# Yay şeklindeki çizgili gösterge (kartların sağ tarafında)
# ---------------------------------------------------------------------------
class ArcGauge(QWidget):
    """
    Yarım daireye dizilmiş kısa çizgilerden oluşan gösterge.
    Değer arttıkça soldan sağa doğru daha çok çizgi maviye boyanır.
    """

    TICK_COUNT = 34

    def __init__(self, unit, caption):
        super().__init__()
        self.value_text = "--"   # Ortada yazan sayı
        self.percent = 0         # Kaç çizginin boyanacağı (0-100)
        self.unit = unit         # Sayının yanındaki küçük birim (%, ms)
        self.caption = caption   # Sayının altındaki açıklama
        self.setMinimumSize(260, 170)

    def set_value(self, value_text, percent):
        self.value_text = value_text
        self.percent = max(0, min(100, percent))
        self.update()  # Widget'ı yeniden çizdir (paintEvent çağrılır)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        width = self.width()
        height = self.height()

        # Alt kısımdaki mavi ışık efekti
        glow = QRadialGradient(width / 2, height + 20, width * 0.45)
        glow.setColorAt(0, QColor(30, 80, 255, 140))
        glow.setColorAt(1, QColor(30, 80, 255, 0))
        painter.fillRect(self.rect(), glow)

        # Yayın merkezi ve yarıçapı
        center_x = width / 2
        center_y = height * 0.62
        radius = min(width * 0.42, height * 0.58)

        # Çizgileri 200 dereceden -20 dereceye kadar sırayla çiz
        filled = round(self.percent / 100 * self.TICK_COUNT)
        for i in range(self.TICK_COUNT):
            angle = math.radians(200 - i * 220 / (self.TICK_COUNT - 1))
            # Her çizginin dış ve iç uç noktası
            x1 = center_x + radius * math.cos(angle)
            y1 = center_y - radius * math.sin(angle)
            x2 = center_x + (radius - 24) * math.cos(angle)
            y2 = center_y - (radius - 24) * math.sin(angle)

            if i < filled:
                # Dolu çizgiler: koyu maviden açık maviye doğru
                color = QColor(COLOR_BLUE).lighter(100 + i * 2)
            else:
                color = QColor("#3a3a42")
            pen = QPen(color, 3)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))

        # Ortadaki büyük sayı
        value_font = QFont("Segoe UI", 30, QFont.Bold)
        painter.setFont(value_font)
        painter.setPen(QColor("#f4f4f6"))
        text_width = QFontMetrics(value_font).horizontalAdvance(self.value_text)
        text_rect = QRectF(center_x - text_width / 2, center_y - 42, text_width, 50)
        painter.drawText(text_rect, Qt.AlignCenter, self.value_text)

        # Sayının sağ üstündeki küçük birim
        painter.setFont(QFont("Segoe UI", 10))
        painter.drawText(QRectF(text_rect.right() + 2, center_y - 38, 40, 20),
                         Qt.AlignLeft, self.unit)

        # Sayının altındaki açıklama
        painter.setPen(QColor("#b4b4bd"))
        painter.setFont(QFont("Segoe UI", 10))
        painter.drawText(QRectF(0, center_y + 8, width, 20), Qt.AlignHCenter, self.caption)
        painter.end()


# ---------------------------------------------------------------------------
# Yardımcı fonksiyonlar (arayüz parçaları oluşturmak için)
# ---------------------------------------------------------------------------
def make_card():
    """Kart görünümünde bir çerçeve döndürür."""
    card = QFrame()
    card.setObjectName("card")
    return card


def make_label(text, object_name):
    label = QLabel(text)
    label.setObjectName(object_name)
    return label


def make_icon(symbol):
    """Kartların sol üstündeki yuvarlatılmış kare ikon kutusu."""
    icon = QLabel(symbol)
    icon.setObjectName("iconBox")
    icon.setAlignment(Qt.AlignCenter)
    icon.setFixedSize(42, 42)
    return icon


def make_plot():
    """Koyu temaya uygun bir pyqtgraph grafiği oluşturur."""
    plot = pg.PlotWidget()
    plot.setBackground(COLOR_CARD)
    plot.showGrid(x=False, y=True, alpha=0.12)
    plot.setMouseEnabled(x=False, y=False)
    plot.hideButtons()
    plot.setMenuEnabled(False)
    plot.getAxis("bottom").setStyle(showValues=False)
    # Eksende "x0.001" gibi otomatik birim ön eklerini kapat
    plot.getAxis("left").enableAutoSIPrefix(False)
    # Değerlerimiz hiçbir zaman eksi olmaz, bu yüzden eksen 0'ın altına inmesin
    plot.setLimits(yMin=0)
    for axis_name in ("left", "bottom"):
        axis = plot.getAxis(axis_name)
        axis.setPen(pg.mkPen("#26262c"))
        axis.setTextPen(pg.mkPen(COLOR_TEXT_MUTED))
    plot.setMinimumHeight(180)
    return plot


def add_line(plot, color):
    """Grafiğe altı yarı saydam dolgulu bir çizgi ekler."""
    fill = QColor(color)
    fill.setAlpha(45)
    return plot.plot(pen=pg.mkPen(color, width=2), fillLevel=0, brush=fill)


def to_mbps(bytes_per_sec):
    """Bayt/saniye değerini Mbps (megabit/saniye) değerine çevirir."""
    return bytes_per_sec * 8 / 1_000_000


def format_gb(byte_count):
    return f"{byte_count / (1024 ** 3):.1f} GB"


# ---------------------------------------------------------------------------
# Ana pencere
# ---------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NetPulse - Ağ ve Sistem Takibi")
        self.resize(1280, 900)

        # Grafik verileri (deque: dolunca en eski değeri otomatik siler)
        self.download_history = deque([0.0] * HISTORY_SIZE, maxlen=HISTORY_SIZE)
        self.upload_history = deque([0.0] * HISTORY_SIZE, maxlen=HISTORY_SIZE)
        self.ping_history = deque([0.0] * HISTORY_SIZE, maxlen=HISTORY_SIZE)

        # Paket kaybı için son 20 ping sonucu (True = başarılı)
        self.ping_results = deque(maxlen=PING_HISTORY_SIZE)

        # Hız hesabı için bir önceki ağ sayaçları
        self.last_net = psutil.net_io_counters()

        # Disk bilgisi için sistem sürücüsü (Windows'ta genelde C:\)
        if platform.system() == "Windows":
            self.disk_path = os.environ.get("SystemDrive", "C:") + "\\"
        else:
            self.disk_path = "/"

        self.build_ui()

        # İlk cpu_percent çağrısı 0 döner, bu yüzden bir kez önceden çağırıyoruz
        psutil.cpu_percent(interval=None)

        # Sistem ve ağ hızı değerlerini her saniye güncelleyen zamanlayıcı
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_system_stats)
        self.timer.start(1000)

        # Ping ölçümünü arka planda başlat
        self.ping_worker = PingWorker(DEFAULT_HOST)
        self.ping_worker.result_ready.connect(self.update_ping)
        self.ping_worker.start()

        self.update_system_stats()

    # ------------------------------------------------------------------
    # Arayüzün oluşturulması
    # ------------------------------------------------------------------
    def build_ui(self):
        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)

        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(48, 24, 48, 32)
        main_layout.setSpacing(16)

        # --- Üst kısım: başlık ve ping adresi ayarı ---
        main_layout.addWidget(make_label("NetPulse", "brand"))

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_box.addWidget(make_label("Ağ ve Sistem Durumu", "pageTitle"))
        title_box.addWidget(make_label("Bilgisayarın ve internet bağlantın şu an nasıl?", "muted"))
        header.addLayout(title_box)
        header.addStretch()

        self.status_label = make_label("●  Kontrol ediliyor", "statusPill")
        header.addWidget(self.status_label, 0, Qt.AlignVCenter)
        header.addSpacing(10)

        self.host_input = QLineEdit(DEFAULT_HOST)
        self.host_input.setPlaceholderText("Ping adresi (ör. 8.8.8.8)")
        self.host_input.setFixedWidth(210)
        self.host_input.returnPressed.connect(self.change_host)
        header.addWidget(self.host_input)

        apply_button = QPushButton("Uygula  ›")
        apply_button.setCursor(Qt.PointingHandCursor)
        apply_button.clicked.connect(self.change_host)
        header.addWidget(apply_button)
        main_layout.addLayout(header)
        main_layout.addSpacing(8)

        # --- Orta kısım: solda bağlantı kalitesi, sağda 4 gösterge kartı ---
        grid = QGridLayout()
        grid.setSpacing(14)
        grid.addWidget(self.build_quality_card(), 0, 0, 2, 1)

        self.cpu_gauge, self.cpu_sub = self.build_gauge_card(grid, 0, 1, ICONS["cpu"], "İşlemci", "%", "Kullanım")
        self.ram_gauge, self.ram_sub = self.build_gauge_card(grid, 0, 2, ICONS["ram"], "RAM", "%", "Kullanım")
        self.disk_gauge, self.disk_sub = self.build_gauge_card(grid, 1, 1, ICONS["disk"], "Disk", "%", "Doluluk")
        self.ping_gauge, self.ping_sub = self.build_gauge_card(grid, 1, 2, ICONS["ping"], "Ping", "ms", "Gecikme")

        # Kartların altındaki sabit bilgiler
        # logical=False -> fiziksel çekirdek, logical=True -> mantıksal çekirdek (thread)
        physical = psutil.cpu_count(logical=False) or "?"
        logical = psutil.cpu_count(logical=True) or "?"
        self.cpu_sub.setText(f"{get_cpu_name()}\n"
                             f"Fiziksel çekirdek: {physical}\n"
                             f"Mantıksal çekirdek: {logical}")
        self.ping_sub.setText(f"Hedef: {DEFAULT_HOST}")

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        main_layout.addLayout(grid)
        main_layout.addSpacing(8)

        # --- Alt kısım: canlı ağ grafikleri ---
        chart_row = QHBoxLayout()
        chart_row.setSpacing(14)

        # İndirme / yükleme hızı grafiği
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        header = QHBoxLayout()
        header.addWidget(make_icon(ICONS["speed"]))
        header.addSpacing(6)
        header.addLayout(self.title_block("Ağ Hızı", "İndirme ve yükleme (Mbps)"))
        header.addStretch()
        self.download_value = make_label("0.00", "valueBlue")
        self.upload_value = make_label("0.00", "valueTurquoise")
        header.addLayout(self.value_block("↓ İndirme", self.download_value))
        header.addSpacing(18)
        header.addLayout(self.value_block("↑ Yükleme", self.upload_value))
        layout.addLayout(header)
        self.speed_plot = make_plot()
        self.download_line = add_line(self.speed_plot, COLOR_BLUE)
        self.upload_line = add_line(self.speed_plot, COLOR_TURQUOISE)
        layout.addWidget(self.speed_plot)
        chart_row.addWidget(card, 1)

        # Ping grafiği
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        header = QHBoxLayout()
        header.addWidget(make_icon(ICONS["history"]))
        header.addSpacing(6)
        header.addLayout(self.title_block("Ping Geçmişi", "Son 60 saniye (ms)"))
        header.addStretch()
        self.ping_value = make_label("--", "valueTurquoise")
        header.addLayout(self.value_block("Anlık", self.ping_value))
        layout.addLayout(header)
        self.ping_plot = make_plot()
        self.ping_line = add_line(self.ping_plot, COLOR_TURQUOISE)
        layout.addWidget(self.ping_plot)
        chart_row.addWidget(card, 1)

        main_layout.addLayout(chart_row, 1)

    def build_quality_card(self):
        """
        Soldaki dikey kart: son 20 ping'e göre bağlantı kalitesini
        (100 - paket kaybı) dikey bir çubukla gösterir.
        """
        card = make_card()
        card.setFixedWidth(150)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 18, 16, 18)
        layout.setSpacing(10)

        title = make_label("Bağlantı Kalitesi", "smallTitle")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        layout.addWidget(title)

        self.quality_pill = make_label("● Ölçülüyor", "qualityPill")
        self.quality_pill.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.quality_pill, 0, Qt.AlignCenter)

        bar_row = QHBoxLayout()
        self.quality_bar = QProgressBar()
        self.quality_bar.setOrientation(Qt.Vertical)
        self.quality_bar.setRange(0, 100)
        self.quality_bar.setValue(0)
        self.quality_bar.setTextVisible(False)
        self.quality_bar.setFixedWidth(22)
        bar_row.addStretch()
        bar_row.addWidget(self.quality_bar)
        bar_row.addSpacing(10)
        self.quality_value = make_label("--", "qualityValue")
        bar_row.addWidget(self.quality_value, 0, Qt.AlignTop)
        bar_row.addStretch()
        layout.addLayout(bar_row, 1)

        self.loss_label = make_label("Paket kaybı\n%0", "muted")
        self.loss_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.loss_label)
        return card

    def build_gauge_card(self, grid, row, column, icon, title, unit, caption):
        """İkon, başlık, alt bilgi ve sağda yay göstergesi olan bir kart ekler."""
        card = make_card()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(20, 18, 8, 0)

        left = QVBoxLayout()
        left.addWidget(make_icon(icon))
        left.addStretch()
        left.addWidget(make_label(title, "cardTitle"))
        subtitle = make_label("", "muted")
        subtitle.setWordWrap(True)
        left.addWidget(subtitle)
        left.addSpacing(18)
        layout.addLayout(left, 2)

        gauge = ArcGauge(unit, caption)
        layout.addWidget(gauge, 3)
        grid.addWidget(card, row, column)
        return gauge, subtitle

    def title_block(self, title, subtitle):
        box = QVBoxLayout()
        box.setSpacing(0)
        box.addWidget(make_label(title, "cardTitleSmall"))
        box.addWidget(make_label(subtitle, "muted"))
        return box

    def value_block(self, caption, value_label):
        box = QVBoxLayout()
        box.setSpacing(0)
        cap = make_label(caption, "muted")
        cap.setAlignment(Qt.AlignRight)
        value_label.setAlignment(Qt.AlignRight)
        box.addWidget(cap)
        box.addWidget(value_label)
        return box

    # ------------------------------------------------------------------
    # Verilerin güncellenmesi
    # ------------------------------------------------------------------
    def update_system_stats(self):
        """Her saniye çalışır: CPU, RAM, disk ve ağ hızını günceller."""
        try:
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory()
            disk = psutil.disk_usage(self.disk_path)

            # Ağ hızı: toplam gönderilen/alınan bayt farkı = 1 saniyedeki trafik
            net = psutil.net_io_counters()
            download = max(net.bytes_recv - self.last_net.bytes_recv, 0)
            upload = max(net.bytes_sent - self.last_net.bytes_sent, 0)
            self.last_net = net
        except Exception as error:
            print("Sistem bilgisi okunamadı:", error)
            return

        # Göstergeleri güncelle
        self.cpu_gauge.set_value(f"{cpu:.0f}", cpu)
        self.ram_gauge.set_value(f"{ram.percent:.0f}", ram.percent)
        self.ram_sub.setText(f"{format_gb(ram.used)} / {format_gb(ram.total)}")
        self.disk_gauge.set_value(f"{disk.percent:.0f}", disk.percent)
        self.disk_sub.setText(f"{self.disk_path}\n{format_gb(disk.used)} / {format_gb(disk.total)}")

        # Ağ hızı yazıları ve grafiği
        self.download_value.setText(f"{to_mbps(download):.2f}")
        self.upload_value.setText(f"{to_mbps(upload):.2f}")
        self.download_history.append(to_mbps(download))
        self.upload_history.append(to_mbps(upload))
        self.download_line.setData(list(self.download_history))
        self.upload_line.setData(list(self.upload_history))

    def update_ping(self, ping_ms, internet_ok):
        """Ping thread'inden sonuç geldiğinde çalışır."""
        success = ping_ms >= 0
        self.ping_results.append(success)

        if success:
            self.ping_gauge.set_value(f"{ping_ms:.0f}", ping_ms / PING_GAUGE_MAX * 100)
            self.ping_value.setText(f"{ping_ms:.0f} ms")
            self.ping_history.append(ping_ms)
        else:
            self.ping_gauge.set_value("--", 0)
            self.ping_value.setText("Yanıt yok")
            self.ping_history.append(0)
        self.ping_line.setData(list(self.ping_history))

        # Paket kaybı = başarısız ping sayısı / toplam ping sayısı * 100
        failed = self.ping_results.count(False)
        loss = failed / len(self.ping_results) * 100
        quality = 100 - loss
        self.loss_label.setText(f"Paket kaybı\n%{loss:.0f}")
        self.quality_bar.setValue(int(quality))
        self.quality_value.setText(f"%{quality:.0f}")

        # Kaliteye göre durum yazısı ve rengi
        if loss == 0:
            text, color = "● İyi", COLOR_GREEN
        elif loss <= 10:
            text, color = "● Orta", COLOR_ORANGE
        else:
            text, color = "● Zayıf", COLOR_RED
        self.quality_pill.setText(text)
        self.quality_pill.setStyleSheet(f"color: {color};")

        # İnternet durumu etiketi
        if internet_ok:
            self.status_label.setText("●  İnternet Bağlı")
            self.status_label.setStyleSheet(f"color: {COLOR_GREEN};")
        else:
            self.status_label.setText("●  Bağlantı Yok")
            self.status_label.setStyleSheet(f"color: {COLOR_RED};")

    def change_host(self):
        """Kullanıcının girdiği yeni ping adresini uygular."""
        host = self.host_input.text().strip()
        if not is_valid_host(host):
            QMessageBox.warning(self, "Geçersiz adres",
                                "Lütfen geçerli bir IP adresi veya alan adı girin.\nÖrn: 8.8.8.8 veya google.com")
            return

        self.ping_worker.host = host
        # Yeni adres için paket kaybı ve ping geçmişini sıfırla
        self.ping_results.clear()
        self.ping_history.extend([0.0] * HISTORY_SIZE)
        self.ping_line.setData(list(self.ping_history))
        self.ping_gauge.set_value("--", 0)
        self.ping_value.setText("--")
        self.ping_sub.setText(f"Hedef: {host}")

    def closeEvent(self, event):
        """Pencere kapanırken arka plandaki thread'i düzgünce durdur."""
        self.timer.stop()
        self.ping_worker.stop()
        self.ping_worker.wait(3000)
        event.accept()


def load_style(app):
    """style.qss dosyasını okuyup uygulamaya uygular."""
    style_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "style.qss")
    try:
        with open(style_path, "r", encoding="utf-8") as file:
            app.setStyleSheet(file.read())
    except OSError:
        print("Uyarı: style.qss bulunamadı, varsayılan tema kullanılacak.")


if __name__ == "__main__":
    pg.setConfigOptions(antialias=True)
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    load_style(app)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())
