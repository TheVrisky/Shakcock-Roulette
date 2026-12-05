# پرامپت تحویل پروژه — Shakcock Roulette — شروع فاز ۱۱

> این فایل را کامل در ابتدای یک نشست جدید به هوش مصنوعی بده. سند خودکفاست و به تاریخچه‌ی چت قبلی وابسته نیست.  
> هدف: درک وضعیت پروژه پس از فاز ۱۰ و پیاده‌سازی کامل فاز ۱۱ (صدا، موسیقی و انیمیشن‌های پیشرفته) بدون شکستن رفتار فازهای ۱ تا ۱۰.

---

## ۱) نقش تو و محدوده‌ی کار

تو مهندس ارشد این پروژه هستی و پروژه را از پایان فاز ۱۰ تحویل می‌گیری.

- فازهای ۱ تا ۱۰ کامل شده‌اند.
- وظیفه‌ی تو فقط **فاز ۱۱: موسیقی، صدا و انیمیشن‌های پیشرفته** است.
- فاز جدیدی بعد از ۱۱ در این سند تعریف نشده؛ از افزودن قابلیت‌های خارج از roadmap خودداری کن.
- معماری موجود را بازنویسی نکن؛ تغییرات را کوچک، لایه‌ای و سازگار با الگوهای فعلی نگه دار.
- بازی باید کاملاً آفلاین بماند: هیچ فایل صوتی/تصویری دانلودی، CDN، فونت خارجی یا سرویس اینترنتی اضافه نکن.
- اگر تصمیمی واقعاً مبهم بود سؤال بپرس؛ در غیر این صورت پیش‌فرض‌های همین سند را پیاده کن.
- در پایان تست‌ها، build check، node check و compileall را اجرا کن.

---

## ۲) مسیر پروژه و دستورهای اجرا

مسیر workspace:

```text
C:\Users\LaptopKhob.ir\Desktop\New folder
```

مسیر پروژه:

```text
C:\Users\LaptopKhob.ir\Desktop\New folder\Shakcock-Roulette-main
```

نکات محیط:

- ویندوز، ولی کد باید سازگار با Linux بماند.
- پروژه مخزن Git ندارد؛ تغییرات uncommitted هستند. قبل از حذف/بازنویسی هر فایل، آن را بخوان.
- Python 3.9+؛ PyWebView؛ HTML/CSS/JS خالص.
- بازی کاملاً آفلاین و فقط LAN است.
- رابط کاربری فارسی و راست‌به‌چپ است. متن‌های جدید فارسی و طبیعی باشند.
- برای تست از venv استفاده کن؛ Python سیستم ممکن است pytest نداشته باشد.

دستورها (ویندوز):

```powershell
cd "C:\Users\LaptopKhob.ir\Desktop\New folder\Shakcock-Roulette-main"
& ".venv\Scripts\python.exe" -m pytest -q
& ".venv\Scripts\python.exe" build.py --check
Get-ChildItem frontend\js\*.js | ForEach-Object { node --check $_.FullName }
& ".venv\Scripts\python.exe" -m compileall -q main.py config.py build.py bridge core network storage tests
& ".venv\Scripts\python.exe" main.py
```

Linux:

```bash
cd ~/Shakcock-Roulette-main
source .venv/bin/activate
python -m pytest -q
python build.py --check
for f in frontend/js/*.js; do node --check "$f"; done
python main.py
```

وضعیت فعلی و مبنا:

- پس از فاز ۸: نسخه `0.3.0` و **192 passed, 1 warning**.
- پس از فاز ۹ باید نسخه `0.4.0` و پس از فاز ۱۰ نسخه `0.5.0` باشد.
- قبل از شروع، تعداد دقیق تست‌ها را با pytest بگیر و در گزارش پایان همان مبنا را حفظ کن.
- warning فقط `PytestCollectionWarning` برای `TestRoomError` در `bridge/tst_room.py` است.
- `build.py --check` باید exit code صفر بدهد.
- همه‌ی فایل‌های JS باید `node --check` را پاس کنند.
- `compileall` باید بدون خطا باشد.
- اجرای دستی پنجره‌ی واقعی PyWebView و تست شنیداری در این محیط ثبت نشده است؛ smokeهای HTML و تست‌های خودکار انجام شده‌اند.

---

## ۳) محصول و قواعد کلی

Shakcock Roulette یک بازی نوبتی ۲ تا ۸ نفره با شلیک به بازیکنان دیگر است.

- میزبان authoritative است؛ کلاینت‌ها هرگز وضعیت را مستقیم تغییر نمی‌دهند.
- ترکیب خشاب و ترتیب فشنگ‌ها هرگز در state عمومی منتشر نمی‌شود.
- نتیجه‌ی ذره‌بین فقط در `result.private` برای بازیکن استفاده‌کننده می‌رود؛ نه در broadcast عمومی.
- هر اکشن از engine اعتبارسنجی می‌شود و خطاها به‌صورت `{ok: False, code, error}` برمی‌گردند.
- نتیجه‌ی موفق: `{ok: True, state: <public_state>, result?: <action_result>}`.
- تمام اکشن‌های بازی از JS با `window.pywebview.api.<method>(...)` صدا زده می‌شوند.
- local / host / client / test-room / spectator باید تا حد امکان یک قرارداد و یک UI داشته باشند.

نقش‌های فعلی:

- `local`: hotseat؛ `GameController` + `MatchManager`.
- `host`: `GameServer`؛ میزبان seat 1 است.
- `client`: `GameClient`؛ فقط seat خودش.
- `test`: `TestRoom`؛ انسان seat 1 و بقیه ربات‌ها.
- `spectator`: فقط مشاهده؛ بدون seat و بدون اکشن.

---

## ۴) نقشه‌ی معماری و فایل‌های مهم

```text
main.py                         نقطه ورود PyWebView و ساخت ShakcockApi
config.py                       APP_VERSION، مسیرها، DEFAULT_SETTINGS، validate_settings
build.py / shakcock.spec        ساخت PyInstaller و --check
bridge/
  api.py                        ShakcockApi؛ routing نقش‌ها
  game_controller.py            پوشش MatchManager؛ snapshot عمومی؛ تاریخچه/آمار
  tst_room.py                   اتاق تست؛ ربات‌ها
core/
  match_manager.py              قلب engine: نوبت، شلیک، آسیب، آیتم، فروشگاه، برنده
  player.py                     قلب‌ها، وضعیت، انبار، افکت‌ها، جان، آمار
  ammunition.py                 Magazine و ShellType
  turn_manager.py               ترتیب نوبت، starter، advance، remove/drop
  game_state.py                 GamePhase و to_public_state
  items.py                      کاتالوگ شش آیتم
  avatars.py                    کاتالوگ آواتار
  achievements.py               دستاوردها
  event_manager.py              رویدادهای فارسی
network/
  protocol.py                   JSON خط‌به‌خط، MessageBuffer، kindها
  server.py                     TCP authoritative host؛ spectator/password/reconnect
  client.py                     اتصال کلاینت؛ latest_state؛ reconnect
  lobby.py                      بازیکنان/تماشاگران لابی
  discovery.py                  UDP discovery
storage/
  settings.py / history.py / blacklist.py / profiles.py
frontend/
  index.html                    صفحه‌ها، inventory، shop، settings، help
  css/main.css, components.css, game.css, items.css
  js/app.js                     منو، تنظیمات، تاریخچه، بلک‌لیست، پروفایل
  js/game.js                    میز، seatها، timer، bot loop، item/shop actions
  js/items.js                   کاتالوگ/fallback، انبار، private، فروشگاه
  js/network.js                 UI شبکه، poller، seat/role، reconnect
  js/sfx.js                     افکت‌های صوتی WebAudio
  js/music.js                   موسیقی WebAudio (فاز ۱۱، فایل جدید)
  js/ui.js                      ناوبری/toast
tests/
  test_stage10_network.py       فاز ۱۰
  test_stage11_audio_anim.py    فاز ۱۱ (فایل جدید)
  ... تست‌های قبلی
```

نکته‌های مهم:

- نام فایل اتاق تست `bridge/tst_room.py` است، نه `test_room.py`.
- `window.Game`, `window.Items`, `window.Network`, `window.SFX`, `window.Music`, `window.UI` باید صریحاً روی window گذاشته شوند؛ چون top-level `const` در JS به‌طور خودکار property ویندوز نمی‌شود.
- `GamePhase` شامل `LOBBY`, `PLAYING`, `MATCH_ENDED`, `SHOP` است.
- public state شامل `phase`, `players`, `turn_seat`, `target_seat`, `starter_seat`, `winner_seat`, `magazine`, `turn_seconds`, `max_inventory`, `shop`, `events` است.
- `tests/test_stage3_game_ui.py` به‌صورت بازگشتی بررسی می‌کند که مقدار `"LIVE"`/`"BLANK"` در state عمومی نباشد (به‌جز زیر `"status"`).
- `tests/test_stage6_packaging.py` بررسی می‌کند همه‌ی assetهای محلی index.html وجود دارند، هر bridge method که JS صدا می‌زند روی `ShakcockApi` وجود دارد، و `build.py --check` صفر برمی‌گردد.
- `body.no-animations` از قبل در `frontend/css/main.css` همه‌ی animationها را غیرفعال می‌کند؛ این قرارداد را حفظ کن.
- `SFX` از قبل یک WebAudio synthesizer آفلاین با unlock روی pointerdown/keydown است؛ آن را دور نزن، گسترش بده.
- `settings` فعلی `sfx_enabled`, `sfx_volume`, `scanlines_enabled`, `animations_enabled` دارد؛ فاز ۱۱ موسیقی را اضافه می‌کند.

---

## ۵) دستاوردهای فازهای قبل که نباید خراب شوند

- آیتم‌ها، انبار و فروشگاه فاز ۷.
- private magnifier فقط در `result.private`.
- `starting_lives=0` رفتار فاز ۷؛ revive فوری و پاک‌شدن افکت‌های چاقو/لوپ.
- ربات‌ها هر نوبت حداکثر یک آیتم و بعد شلیک.
- پروفایل/آمار/دستاورد فاز ۹ و `data/profiles.json`.
- رمز اتاق، تماشاگر، leaderboard و reconnect فاز ۱۰.
- `GameController._recorded` فقط یک رکورد تاریخچه/آمار برای هر مسابقه.
- تست packaging و bridge contract بعد از افزودن هر فایل/متد جدید به‌روز شوند.

---

## ۶) فاز ۱۱ — مشخصات کامل

### ۶.۱ تنظیمات جدید

در `config.py` به `DEFAULT_SETTINGS` اضافه کن:

```python
"music_enabled": True,   # موسیقی پس‌زمینه
"music_volume": 35,      # 0..100
```

اعتبارسنجی در `validate_settings`:

- `music_volume`: عدد صحیح ۰ تا ۱۰۰؛ پیش‌فرض ۳۵.
- `music_enabled`: bool؛ پیش‌فرض True.
- کلیدهای جدید در `settings.json` قدیمی خودکار از defaults پر شوند؛ migration جدا لازم نیست.
- `sfx_enabled`/`sfx_volume`/`animations_enabled` را دست نزن.

در `frontend/index.html` در بخش «صدا» اضافه کن:

- `#set-music` با `name="music_enabled"` و برچسب «موسیقی پس‌زمینه».
- `#set-music-volume` با `name="music_volume"`، `min="0" max="100" step="5"`، برچسب «صدای موسیقی (٪)»، hint `#music-volume-hint`.

در `frontend/js/app.js`:

- `fillSettingsForm` این دو را پر کند.
- `collectSettingsForm` این دو را با `parseInt`/`checked` بفرستد.
- `applySoundSettings` علاوه بر `SFX`، `Music` را هم تنظیم کند:

```js
if (window.Music) {
  Music.setEnabled(settings.music_enabled);
  Music.setVolume(settings.music_volume);
}
```

- slider موسیقی می‌تواند preview زنده داشته باشد؛ از پخش هم‌زمان/دوباره‌کاری جلوگیری کن.
- اگر `window.Music` موجود نبود، crash نکن.

### ۶.۲ ماژول موسیقی

فایل جدید `frontend/js/music.js` بساز. الزامات:

- کاملاً WebAudio و synthesized؛ هیچ فایل mp3/ogg/wav یا asset باینری اضافه نکن.
- `window.Music` را صریحاً expose کن.
- API پیشنهادی:

```js
const Music = (function () {
  function setEnabled(value) {}
  function setVolume(percent) {}
  function play(scene) {}     // menu | lobby | game | shop | victory
  function stop() {}
  function currentScene() {}
  function unlock() {}
  function init() {}
  return { setEnabled, setVolume, play, stop, currentScene, unlock, init };
})();
window.Music = Music;
```

- یک `AudioContext` بساز یا از context موجود `SFX` استفاده کن؛ اگر مستقل ساختی، همان الگوی unlock فاز ۵ را داشته باش: `pointerdown`/`keydown` اول، `resume()` روی هر play، و عدم پخش تا `state === "running"`.
- اگر context در حالت suspended است، scene را ذخیره کن و بعد از unlock شروع کن؛ نباید خطای console بدهد.
- موسیقی باید کم‌حجم و سبک باشد: یک arpeggio/loop ساده با oscillator و gain envelope؛ از nodeهای بی‌نهایت/intervalهای رهاشده جلوگیری کن.
- `play(scene)` باید scene فعلی را عوض کند و قبلی را متوقف/محو کند؛ `stop()` همه‌ی nodeها را متوقف کند.
- `setEnabled(false)` فوراً صدا را قطع کند؛ `setEnabled(true)` فقط بعد از gesture/init پخش کند.
- `setVolume(0..100)` روی gain اصلی اثر بگذارد؛ ۰ یعنی سکوت کامل.
- `init()` تنظیمات را از `get_settings` بخواند (مثل `SFX.init`).
- وقتی صفحه مخفی شد (`document.visibilitychange`) موسیقی را متوقف/کم کن و در بازگشت ادامه بده؛ این کار CPU را کم می‌کند.
- هیچ متن/URL خارجی داخل موسیقی لازم نیست.

پیشنهاد sceneها:

| Scene | کجا |
|---|---|
| `menu` | منوی اصلی، تنظیمات، تاریخچه، پروفایل، leaderboard |
| `lobby` | ساخت/پیوستن به سرور و لابی |
| `game` | مسابقه‌ی در جریان (local/test/host/client/spectator) |
| `shop` | فروشگاه بین دست‌ها |
| `victory` | پایان مسابقه/برنده |

- `Game.render` بر اساس `state.phase` scene را عوض کند: `PLAYING` → game، `SHOP` → shop، `MATCH_ENDED` → victory.
- `app.js`/`network.js` هنگام ورود به لابی/منو scene مناسب را بدهند.
- اگر `Music` موجود نبود، همه‌ی فراخوانی‌ها guard شوند.

### ۶.۳ گسترش SFX

`frontend/js/sfx.js` را گسترش بده، اما API فعلی (`play`, `setEnabled`, `setVolume`, `getVolume`, `init`, `unlock`) را حفظ کن.

صداهای جدید پیشنهادی:

| نام | کاربرد |
|---|---|
| `revive` | بازگشت بازیکن با جان |
| `heal` | سیگار/درمان |
| `shop` | باز شدن فروشگاه |
| `pick` | انتخاب آیتم از فروشگاه |
| `achievement` | باز شدن دستاورد |
| `reconnect` | اتصال مجدد موفق |
| `spectator` | ورود تماشاگر |
| `warning` | کم‌شدن زمان نوبت |
| `page` | جابه‌جایی صفحه (اختیاری) |

- همه با oscillator/gain ساخته شوند؛ هیچ فایل صوتی اضافه نکن.
- صداهای جدید نباید بیش از حد بلند/آزاردهنده باشند؛ gainها را نسبت به صداهای فعلی متعادل کن.
- `SFX.play` باید برای نام ناشناخته بی‌صدا و امن باشد.
- صداهای کلیدی را در نقاط درست وصل کن:
  - revive: نتیجه‌ی `PLAYER_REVIVED`/`target_revived`.
  - heal: استفاده از `CIGARETTES` یا درمان قرص.
  - shop/pick: باز شدن فروشگاه و انتخاب.
  - achievement: اگر UI دستاورد جدید را نشان می‌دهد.
  - reconnect/spectator: در `network.js`.
  - warning: وقتی تایمر نوبت کم می‌شود (اگر تایمر UI دارد).
- از پخش هم‌زمان صداهای تکراری در یک render جلوگیری کن؛ مثل الگوی `lastPhase` در `Game.render`.

### ۶.۴ انیمیشن‌های پیشرفته

هدف: حس زنده‌تر و خواناتر، بدون وابستگی به asset و بدون افت عملکرد.

#### اصول

- فقط `transform`/`opacity` را animate کن؛ از تغییر layout در keyframeهای طولانی پرهیز کن.
- `body.no-animations` باید همه‌ی animationها/transitionهای جدید را غیرفعال کند (قرارداد موجود).
- `@media (prefers-reduced-motion: reduce)` را اضافه کن و animationها را کم/خاموش کن.
- هیچ asset تصویری جدیدی لازم نیست؛ از SVG/CSS موجود استفاده کن.
- انیمیشن‌ها باید کوتاه باشند (معمولاً ۱۵۰–۶۰۰ms) و بازی را قفل نکنند.

#### موارد پیشنهادی

- **ورود صفحه**: `page-in` موجود را حفظ/بهبود بده.
- **میز و seatها**:
  - pulse نوبت موجود را حفظ کن.
  - `seat-hit`/`seat-shake` برای شلیک.
  - `seat-heal` (فلاش سبز/قلب) برای درمان/revive.
  - `seat-death` (محو/خاکستری) برای حذف.
  - `seat-avatar` ظاهر آرام.
- **قلب‌ها**: کم‌شدن قلب با یک flash کوتاه؛ درمان با پالس.
- **تفنگ**: recoil/flash موجود را حفظ کن؛ شلیک واقعی و مشقی را متمایز نگه دار.
- **آیتم‌ها**:
  - `item-used` روی اسلات انبار.
  - `private-in` موجود برای ذره‌بین.
  - `shop-card-in` برای ورود کارت‌های فروشگاه.
- **فروشگاه**: باز/بسته شدن نرم؛ کارت انتخاب‌شده highlight.
- **پایان مسابقه**: winner box با pop/fade؛ عنوان برنده.
- **دستاورد**: toast/کارت کوتاه با آیکون.
- **reconnect/spectator**: overlay با fade؛ نشان تماشاگر.
- **تایمر**: در ثانیه‌های کم، رنگ/پالس هشدار (بدون صداهای تکراری).
- **leaderboard**: ردیف‌ها با stagger کوتاه (اختیاری).

#### پیاده‌سازی JS

- در `game.js` از helper موجود `flashSeat(seat, cls, ms)` استفاده/گسترش بده.
- کلاس‌های موقت را با `setTimeout` پاک کن؛ تایمرهای رهاشده نساز.
- در `render` از transitionهای تکراری جلوگیری کن؛ مثلاً فقط وقتی phase عوض شد صدا/انیمیشن پایان را اجرا کن.
- در `app.js`/`ui.js` برای ناوبری صفحه یک کلاس کوتاه اضافه کن؛ `UI.showPage` را نشکن.
- در `items.js` برای استفاده/انتخاب، کلاس موقت بده و بعد از رندر پاک کن.

#### CSS

- keyframeها را در `main.css`/`components.css`/`game.css`/`items.css` مناسب اضافه کن.
- کلاس‌های `.seat-heal`, `.seat-hit`, `.seat-death`, `.item-used`, `.shop-card-in`, `.winner-pop`, `.achievement-in`, `.reconnect-in`, `.spectator-badge` و مشابه را تعریف کن.
- `@media (prefers-reduced-motion: reduce)` را در انتهای CSS اضافه کن.
- مطمئن شو `body.no-animations` هنوز همه را خنثی می‌کند.

### ۶.۵ اتصال به UI و صفحه‌ها

- منوی اصلی: موسیقی منو در اولین gesture شروع شود؛ اگر کاربر صدا را خاموش کرده، هیچ صدایی پخش نشود.
- لابی: scene `lobby`؛ صدای ورود/خروج بازیکن/تماشاگر (اختیاری).
- بازی: scene `game`؛ صداهای شلیک/آیتم/revive/مرگ.
- فروشگاه: scene `shop`؛ صدای باز شدن/انتخاب.
- پایان: scene `victory`؛ صدا/انیمیشن برنده.
- پروفایل/leaderboard/تنظیمات: scene `menu`.
- reconnect: صدای `reconnect` فقط بعد از موفقیت.
- spectator: نشان/صدای ورود (اختیاری) و بدون کنترل.

### ۶.۶ Help و README

- صفحه‌ی راهنما: بخش کوتاه «صدا و موسیقی» و «انیمیشن‌ها»؛ توضیح اینکه همه آفلاین و synthesized هستند و با تنظیمات قابل خاموش‌کردن‌اند.
- `README.md`:
  - ردیف فاز ۱۱ در جدول وضعیت.
  - توضیح `music_enabled` و `music_volume`.
  - توضیح اینکه موسیقی/صدا با WebAudio ساخته می‌شوند و فایل صوتی خارجی وجود ندارد.
  - badge و تعداد تست‌ها را بعد از اتمام به‌روز کن.
- `APP_VERSION` را به `0.6.0` برسان.
- اگر `music.js` اضافه شد:
  - `frontend/index.html` باید `<script src="js/music.js"></script>` قبل از `app.js` داشته باشد.
  - `build.py` `REQUIRED_ASSETS` و `tests/test_stage6_packaging.py` باید `frontend/js/music.js` را بشناسند.
  - اگر `music.js` از `get_settings` استفاده می‌کند، `_bridge_methods_used_by_frontend` باید آن را scan کند یا مطمئن شو متد روی `ShakcockApi` وجود دارد.
  - `node --check` باید برای آن پاس شود.

---

## ۷) تست‌های فاز ۱۱

فایل جدید `tests/test_stage11_audio_anim.py` بساز. حداقل موارد:

### تنظیمات

1. `DEFAULT_SETTINGS` شامل `music_enabled=True` و `music_volume=35` است.
2. `validate_settings` مقادیر معتبر `music_volume` را می‌پذیرد.
3. مقدار نامعتبر/خارج از بازه به default برمی‌گردد و error می‌دهد.
4. کلیدهای قدیمی settings.json بدون music، با default پر می‌شوند.
5. `music_enabled` به bool تبدیل می‌شود.

### فرانت‌اند static

6. `index.html` فیلدهای `#set-music`/`#set-music-volume` و `js/music.js` را دارد.
7. `app.js` این فیلدها را fill/collect می‌کند و `Music` را apply می‌کند.
8. `music.js` وجود دارد و `window.Music = Music` در آن است.
9. `music.js` هیچ URL خارجی/فایل صوتی ارجاع نمی‌دهد.
10. `SFX` هنوز `window.SFX = SFX` دارد و API آن حفظ شده است.
11. صداهای جدید (حداقل `revive`, `shop`, `achievement`, `reconnect`) در `sfx.js` وجود دارند.
12. `Game.render`/`network.js` sceneهای `menu/lobby/game/shop/victory` را صدا می‌زنند.
13. CSS کلاس‌های انیمیشن جدید را دارد.
14. `body.no-animations` هنوز animationها را خنثی می‌کند.
15. `@media (prefers-reduced-motion: reduce)` وجود دارد.
16. هیچ asset صوتی/تصویری جدید در `index.html` یا CSS به‌صورت URL خارجی نیست.

### Bridge/packaging

17. هر متد bridge جدید که JS صدا می‌زند روی `ShakcockApi` وجود دارد.
18. `build.py --check` صفر است.
19. همه‌ی JSها `node --check` را پاس می‌کنند.
20. `compileall` بدون خطاست.

### Regression

21. همه‌ی تست‌های فازهای ۱ تا ۱۰ پاس می‌شوند.
22. state عمومی همچنان `LIVE`/`BLANK` لو ندهد.
23. private magnifier، shop، lives، profiles، spectator/password/reconnect دست‌نخورده باشند.
24. `index.html` همه‌ی assetهای محلیاش موجود باشند.

نکته: تست واقعی پخش صدا در pytest دشوار است؛ روی قرارداد static و صحت JS تمرکز کن. اگر خواستی، یک smoke موقت HTML با mock `AudioContext` بساز و بعد حذف کن؛ آن را به تست دائمی وابسته به مرورگر تبدیل نکن.

---

## ۸) ترتیب پیشنهادی پیاده‌سازی

1. `config.py`: `music_enabled`/`music_volume` و validation.
2. `frontend/js/music.js`: ماژول WebAudio، unlock، scene، volume، visibility.
3. `frontend/js/sfx.js`: صداهای جدید و حفظ API.
4. `frontend/index.html`: اسکریپت music، فیلدهای تنظیمات، help.
5. `frontend/js/app.js`: fill/collect/apply موسیقی.
6. `frontend/js/game.js`, `network.js`, `items.js`, `ui.js`: sceneها، صداها، کلاس‌های انیمیشن.
7. CSS: keyframeها، کلاس‌ها، `prefers-reduced-motion`.
8. `build.py`/`shakcock.spec`/`tests/test_stage6_packaging.py` در صورت نیاز.
9. `tests/test_stage11_audio_anim.py`.
10. README/help و `APP_VERSION = "0.6.0"`.
11. اجرای کامل تست‌ها و build/JS/compile.
12. گزارش نهایی کوتاه: فایل‌های تغییرکرده، رفتار جدید، تعداد تست‌ها، محدودیت‌ها.

---

## ۹) محدودیت‌ها و تصمیم‌های آگاهانه

- موسیقی و صدا کاملاً synthesized و آفلاین‌اند؛ فایل صوتی واقعی اضافه نمی‌شود.
- کیفیت صدا به WebView2/سیستم و بلندگو بستگی دارد؛ تست شنیداری دستی در این محیط انجام نشده است.
- autoplay policy مرورگر/WebView2 نیاز به gesture اولیه دارد؛ موسیقی تا اولین کلیک/کلید ممکن است شروع نشود. این رفتار درست است.
- موسیقی نباید بازی را قفل یا CPU را در حد محسوس بالا ببرد؛ loop سبک و visibility-aware نگه دار.
- انیمیشن‌ها تزئینی‌اند؛ نباید منطق بازی/نوبت/تایمر را تغییر دهند.
- `body.no-animations` و `prefers-reduced-motion` باید همیشه احترام گذاشته شوند.
- PyWebView native window هنوز به‌صورت دستی smoke نشده؛ smoke HTML و تست‌های خودکار کافی است.

---

## ۱۰) قواعد سخت‌گیرانه‌ی پایان کار

- هیچ تست موجودی را حذف یا ضعیف نکن؛ فقط تست جدید اضافه کن.
- هیچ رفتار فاز ۷ تا ۱۰ را بدون تست جایگزین تغییر نده.
- `LIVE`/`BLANK` هرگز در public state نباشد.
- host-authoritative بمان؛ کلاینت/تماشاگر نباید مستقیم state بسازند.
- تمام متن‌های کاربری جدید فارسی و طبیعی باشند.
- اگر تغییری باعث شکست تست شد، اول علت را بفهم؛ تست را برای پنهان‌کردن شکست تغییر نده.
- خروجی نهایی باید شامل دستورهای تست اجراشده و نتیجه‌ی دقیق آن‌ها باشد.

---

## ۱۱) جمله‌ی شروع برای AI بعدی

> این سند را کامل خواندم. پروژه Shakcock Roulette در پایان فاز ۱۰ تحویل داده شده است. من بدون بازنویسی معماری، فاز ۱۱ (موسیقی/صدا/انیمیشن‌های پیشرفته) را طبق مشخصات این سند و کاملاً آفلاین پیاده می‌کنم، رفتار فازهای ۱ تا ۱۰ را حفظ می‌کنم، تست‌های جدید را اضافه می‌کنم و در پایان همه‌ی تست‌ها، build check، node check و compileall را اجرا و گزارش می‌کنم.
