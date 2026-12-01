# NetPulse 📡

NetPulse, Python ile geliştirilmiş basit bir **ağ ve sistem takip uygulamasıdır**.
Bilgisayarın işlemci, RAM ve disk kullanımını; internet hızını, ping süresini ve
paket kaybını tek bir ekranda canlı olarak gösterir.

Bu proje bir Bilişim Sistemleri Mühendisliği öğrencisi tarafından öğrenme amacıyla hazırlanmıştır.

![NetPulse ekran görüntüsü](ekran_goruntusu.png)

## Özellikler

- Anlık işlemci (CPU) kullanımı
- RAM kullanımı
- Disk kullanımı (sistem sürücüsü)
- İndirme ve yükleme hızı (Mbps)
- Ping ölçümü (ms)
- Son 20 ping ölçümüne göre paket kaybı yüzdesi ve bağlantı kalitesi çubuğu
- İnternet bağlantı durumu
- Canlı güncellenen grafikler (ağ hızı ve ping geçmişi)
- Ping atılacak IP adresini veya alan adını değiştirebilme
- Koyu tema, mavi ve turkuaz renkler, yay şeklinde göstergeler, tamamen Türkçe arayüz

## Kullanılan Teknolojiler

| Teknoloji | Ne için kullanıldı? |
|-----------|---------------------|
| Python | Programlama dili |
| PySide6 | Masaüstü arayüzü (Qt) ve QSS ile tema |
| psutil | İşlemci, RAM, disk ve ağ trafiği bilgileri |
| PyQtGraph | Canlı grafikler |
| subprocess | Sistemin `ping` komutunu çalıştırmak |

## Proje Yapısı

```
NetPulse/
├── main.py           # Uygulamanın tüm kodları
├── style.qss         # Arayüz teması (renkler, kartlar, butonlar)
├── requirements.txt  # Gerekli kütüphaneler
├── ekran_goruntusu.png
└── README.md
```


## Çalıştırma

```bash
python main.py
```

Ping adresini değiştirmek için üst kısımdaki kutuya yeni bir IP adresi
(ör. `1.1.1.1`) veya alan adı (ör. `google.com`) yazıp **Uygula** butonuna basın.

## Nasıl Çalışır?

- **Sistem bilgileri:** `QTimer` her saniye `psutil` ile işlemci, RAM ve disk değerlerini okur.
- **Ağ hızı:** Ağ kartından alınan/gönderilen toplam bayt sayısı her saniye okunur.
  İki ölçüm arasındaki fark, o saniyedeki indirme/yükleme miktarını verir.
- **Ping:** `subprocess` ile sistemin `ping` komutu çalıştırılır ve çıktıdaki süre okunur.
  Bu işlem arayüzü dondurmaması için ayrı bir thread'de (`QThread`) yapılır.
- **Paket kaybı:** Son 20 ping sonucundan kaç tanesinin başarısız olduğu yüzde olarak hesaplanır.
  Bağlantı kalitesi = 100 - paket kaybı.
- **Göstergeler:** `ArcGauge` widget'ı `QPainter` ile yarım daireye dizilmiş çizgiler çizer;
  değer arttıkça daha fazla çizgi maviye boyanır.
- **İnternet durumu:** `1.1.1.1` adresine kısa bir bağlantı açılmaya çalışılır; başarılı olursa internet var demektir.

## Notlar

- Uygulama Windows üzerinde test edilmiştir; `ping` komutu Linux ve macOS için de ayarlanmıştır.
- Tüm değerler gerçek sistem ve ağ verilerinden ölçülür, sahte veri kullanılmaz.
