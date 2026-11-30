# Shakcock Roulette

بازی چندنفره تحت شبکه محلی (LAN) با محوریت شانس، انتخاب هدف و دوئل نوبتی.
۲ تا ۸ بازیکن، کاملاً آفلاین، اجرا روی Windows و Linux.

## پیش‌نیازها

- Python 3.9+
- نصب وابستگی‌ها:

```bash
pip install -r requirements.txt
```

## اجرا

```bash
python main.py
```

## اجرای تست‌ها

```bash
python -m pytest tests/ -v
```

## وضعیت توسعه (مرحله‌ای)

| مرحله | محتوا | وضعیت |
|-------|-------|-------|
| ۱ | پایه پروژه: PyWebView، منوی اصلی، Bridge، تنظیمات محلی | ✔ انجام شد |
| ۲ | موتور بازی: بازیکن، خشاب، نوبت، مسابقه | ✔ انجام شد |
| ۳ | رابط کاربری بازی: میز، جایگاه‌ها، تابلوی اعلانات | ✔ انجام شد |
| ۴ | شبکه LAN: سرور، کلاینت، Discovery، لابی | در انتظار |
| ۵ | امکانات تکمیلی: تایمر، تاریخچه، بلک‌لیست، صدا | در انتظار |
| ۶ | تست نهایی و بسته‌بندی (EXE / Linux) | در انتظار |

## نکات PyWebView روی Linux

PyWebView به یک backend گرافیکی (GTK یا QT) نیاز دارد:

```bash
# Debian / Ubuntu
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

## ساختار پروژه

```text
shakcock-roulette/
├── main.py            # نقطه ورود PyWebView
├── config.py          # تنظیمات پیش‌فرض و اعتبارسنجی
├── bridge/api.py      # پل ارتباط JavaScript با Python
├── bridge/game_controller.py  # کنترلر بازی: اتصال UI به موتور (مرحله ۳)
├── storage/           # ذخیره‌سازی محلی (تنظیمات، تاریخچه، بلک‌لیست)
├── core/              # موتور بازی (مرحله ۲)
├── network/           # شبکه LAN (مرحله ۴)
├── frontend/          # HTML / CSS / JS خالص
└── tests/             # تست‌های pytest
```

هیچ بخشی از بازی به اینترنت، حساب کاربری یا سرویس ابری وابسته نیست.
